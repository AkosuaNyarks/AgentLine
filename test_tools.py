"""Tests for tools.py, one group per edge case in DESIGN.md.

Run from the project folder:  python -m unittest test_tools -v
Each test gets a freshly seeded temporary database; clinic.db is never touched.
"""
import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import db
import tools
from config import BOOKING_WINDOW_MONTHS

# Seed data facts (see db.seed): doctor ids in insert order, patients 1-2 are the two Sam Lees,
# patients 3-18 fill Dr. Lindsay's next Tuesday, patients 19-22 have no appointments.
LINDSAY, REED, NAIR, TORRES = 1, 2, 3, 4
SAM_LEE_1999, SAM_LEE_1985 = 1, 2
FREE_PATIENT_A, FREE_PATIENT_B = 19, 20


def next_weekday(python_weekday: int) -> str:
    """Next date (strictly after today) with Python's weekday(), 0 = Monday."""
    today = dt.date.today()
    return (today + dt.timedelta(days=(python_weekday - today.weekday()) % 7 or 7)).isoformat()


NEXT_MONDAY = next_weekday(0)
NEXT_TUESDAY = next_weekday(1)
NEXT_SATURDAY = next_weekday(5)


class ToolsTestCase(unittest.TestCase):
    def setUp(self):
        fd, self.db_file = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.remove(self.db_file)  # init_db creates it fresh
        self.patcher = mock.patch.object(db, "DB_path", self.db_file)
        self.patcher.start()
        db.init_db()
        db.seed()

    def tearDown(self):
        self.patcher.stop()
        os.remove(self.db_file)

    def appointment_row(self, appointment_id):
        conn = db.get_connected()
        row = conn.execute(
            "SELECT patient_id, doctor_id, start_time FROM Appointments WHERE appointment_id = ?",
            (appointment_id,),
        ).fetchone()
        conn.close()
        return row

    def count_appointments(self):
        conn = db.get_connected()
        n = conn.execute("SELECT COUNT(*) FROM Appointments").fetchone()[0]
        conn.close()
        return n


class TestChangeBeforeConfirming(ToolsTestCase):
    def test_check_availability_never_writes(self):
        before = self.count_appointments()
        self.assertTrue(tools.check_availability(REED, NEXT_MONDAY, "10:00")["available"])
        tools.check_availability(REED, NEXT_MONDAY, "11:00")  # caller changed their mind
        self.assertEqual(self.count_appointments(), before)


class TestChangeAfterBooking(ToolsTestCase):
    def test_find_then_reschedule(self):
        booked = tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")
        self.assertTrue(booked["success"])

        found = tools.find_patient_appointments(FREE_PATIENT_A)
        self.assertEqual(len(found["appointments"]), 1)
        appt_id = found["appointments"][0]["appointment_id"]

        moved = tools.reschedule_appointment(FREE_PATIENT_A, appt_id, NEXT_MONDAY, "14:30")
        self.assertEqual(moved, {"success": True, "appointment_id": appt_id,
                                 "date": NEXT_MONDAY, "time": "14:30"})
        self.assertEqual(self.appointment_row(appt_id)[2], f"{NEXT_MONDAY} 14:30:00")

    def test_reschedule_to_neighbouring_slot_ignores_its_own_slot(self):
        appt_id = tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")["appointment_id"]
        self.assertTrue(tools.reschedule_appointment(FREE_PATIENT_A, appt_id, NEXT_MONDAY, "10:30")["success"])


class TestOutsideClinicHours(ToolsTestCase):
    def test_before_opening(self):
        result = tools.check_availability(REED, NEXT_MONDAY, "07:00")
        self.assertFalse(result["available"])
        self.assertEqual(result["reason"], "the doctor isn't working at that time")
        self.assertEqual(result["alternatives"], ["09:00", "09:30", "10:00"])

    def test_last_slot_must_end_by_closing(self):
        self.assertTrue(tools.check_availability(REED, NEXT_MONDAY, "16:30")["available"])
        self.assertFalse(tools.check_availability(REED, NEXT_MONDAY, "17:00")["available"])

    def test_weekend(self):
        result = tools.check_availability(REED, NEXT_SATURDAY, "10:00")
        self.assertFalse(result["available"])
        self.assertEqual(result["alternatives"], [])

    def test_lunch_break_offers_nearby_slots(self):
        result = tools.check_availability(NAIR, NEXT_MONDAY, "12:00")
        self.assertFalse(result["available"])
        self.assertEqual(len(result["alternatives"]), 3)
        self.assertNotIn("12:00", result["alternatives"])
        self.assertNotIn("12:30", result["alternatives"])

    def test_book_also_rejects(self):
        result = tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "07:00")
        self.assertFalse(result["success"])
        self.assertEqual(result["reason"], "the doctor isn't working at that time")

    def test_off_grid_time(self):
        result = tools.check_availability(REED, NEXT_MONDAY, "10:15")
        self.assertEqual(result["reason"], "appointments start on the hour or half hour")


class TestPastAndBookingWindow(ToolsTestCase):
    def test_past_date(self):
        yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
        self.assertEqual(tools.check_availability(REED, yesterday, "10:00")["reason"],
                         "that date and time is in the past")
        self.assertFalse(tools.book_appointment(FREE_PATIENT_A, REED, yesterday, "10:00")["success"])

    def test_beyond_window(self):
        limit = tools._add_months(dt.date.today(), BOOKING_WINDOW_MONTHS)
        too_far = (limit + dt.timedelta(days=1)).isoformat()
        reason = f"that date is more than {BOOKING_WINDOW_MONTHS} months ahead"
        self.assertEqual(tools.check_availability(REED, too_far, "10:00")["reason"], reason)
        self.assertEqual(tools.book_appointment(FREE_PATIENT_A, REED, too_far, "10:00")["reason"], reason)

    def test_last_day_of_window_is_allowed(self):
        limit = tools._add_months(dt.date.today(), BOOKING_WINDOW_MONTHS).isoformat()
        result = tools.check_availability(REED, limit, "10:00")
        # It may be a weekend, but it must not be rejected for the window.
        self.assertNotIn("months ahead", result.get("reason", ""))

    def test_add_months_clamps_day(self):
        self.assertEqual(tools._add_months(dt.date(2026, 8, 31), 6), dt.date(2027, 2, 28))


class TestPatientDoubleBooking(ToolsTestCase):
    def test_same_patient_same_time_other_doctor(self):
        self.assertTrue(tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")["success"])
        result = tools.book_appointment(FREE_PATIENT_A, NAIR, NEXT_MONDAY, "10:00")
        self.assertEqual(result, {"success": False,
                                  "reason": "patient already has an appointment at that time"})


class TestSlotTakenWhileConfirming(ToolsTestCase):
    def test_book_rechecks(self):
        self.assertTrue(tools.check_availability(REED, NEXT_MONDAY, "10:00")["available"])
        tools.book_appointment(FREE_PATIENT_B, REED, NEXT_MONDAY, "10:00")  # someone else got there first
        result = tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")
        self.assertFalse(result["success"])
        self.assertEqual(result["reason"], "that slot is already booked")
        self.assertIn("alternatives", result)

    def test_fully_booked_day_has_no_alternatives(self):
        result = tools.check_availability(LINDSAY, NEXT_TUESDAY, "10:00")
        self.assertEqual(result, {"available": False, "reason": "that slot is already booked",
                                  "alternatives": []})

    def test_database_unique_constraint_backs_up_the_code(self):
        conn = db.get_connected()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO Appointments (doctor_id, patient_id, start_time) VALUES (?, ?, ?)",
                         (LINDSAY, FREE_PATIENT_A, f"{NEXT_TUESDAY} 09:00:00"))
        conn.close()

    def test_unknown_doctor(self):
        self.assertEqual(tools.check_availability(999, NEXT_MONDAY, "10:00")["reason"],
                         "doctor doesn't exist")


class TestSomeoneElsesAppointment(ToolsTestCase):
    def test_reschedule_rejects_wrong_patient(self):
        appt_id = tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")["appointment_id"]
        before = self.appointment_row(appt_id)
        result = tools.reschedule_appointment(FREE_PATIENT_B, appt_id, NEXT_MONDAY, "11:00")
        self.assertEqual(result["reason"], "appointment doesn't belong to this patient")
        self.assertEqual(self.appointment_row(appt_id), before)

    def test_find_only_returns_own(self):
        tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")
        self.assertEqual(tools.find_patient_appointments(FREE_PATIENT_B),
                         {"success": False, "reason": "no upcoming appointments found"})

    def test_missing_appointment(self):
        self.assertEqual(tools.reschedule_appointment(FREE_PATIENT_A, 9999, NEXT_MONDAY, "10:00")["reason"],
                         "appointment doesn't exist")


class TestRescheduleFailsHalfway(ToolsTestCase):
    def setUp(self):
        super().setUp()
        self.appt_id = tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")["appointment_id"]
        tools.book_appointment(FREE_PATIENT_B, REED, NEXT_MONDAY, "11:00")
        self.before = self.appointment_row(self.appt_id)

    def test_target_taken_keeps_original(self):
        result = tools.reschedule_appointment(FREE_PATIENT_A, self.appt_id, NEXT_MONDAY, "11:00")
        self.assertFalse(result["success"])
        self.assertEqual(self.appointment_row(self.appt_id), self.before)

    def test_database_error_rolls_back(self):
        # Pretend the code's check missed the conflict, so the UPDATE hits the UNIQUE constraint.
        with mock.patch.object(tools, "_check_slot", return_value={"available": True}):
            result = tools.reschedule_appointment(FREE_PATIENT_A, self.appt_id, NEXT_MONDAY, "11:00")
        self.assertEqual(result, {"success": False, "reason": "that slot was just booked"})
        self.assertEqual(self.appointment_row(self.appt_id), self.before)


class TestCannotVerify(ToolsTestCase):
    def test_wrong_dob(self):
        self.assertIsNone(tools.verify_patient("Sam", "Lee", "2000-01-01"))

    def test_same_name_resolved_by_dob(self):
        self.assertEqual(tools.verify_patient("sam", "LEE", "1999-04-02"), SAM_LEE_1999)
        self.assertEqual(tools.verify_patient("Sam", "Lee", "1985-11-17"), SAM_LEE_1985)

    def test_unknown_person(self):  # e.g. a new patient
        self.assertIsNone(tools.verify_patient("Nobody", "Here", "1990-01-01"))


class TestNoDoctorNamed(ToolsTestCase):
    def test_lists_all_doctors(self):
        self.assertEqual(len(tools.find_doctor()), 4)

    def test_prefix_and_case(self):
        for spoken in ("Dr. Lindsay", "doctor lindsay", "DR LINDSAY"):
            self.assertEqual(tools.find_doctor(spoken), [(LINDSAY, "Ana", "Lindsay")])


class TestAmbiguousDate(ToolsTestCase):
    def test_weekday_name_is_rejected(self):
        result = tools.check_availability(REED, "Tuesday", "10:00")
        self.assertFalse(result["available"])
        self.assertIn("invalid date or time format", result["reason"])


class TestTwoMatchingAppointments(ToolsTestCase):
    def test_find_returns_both_in_order(self):
        tools.book_appointment(FREE_PATIENT_A, NAIR, NEXT_MONDAY, "14:00")
        tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")
        appts = tools.find_patient_appointments(FREE_PATIENT_A)["appointments"]
        self.assertEqual([a["time"] for a in appts], ["10:00", "14:00"])
        self.assertEqual(appts[0]["doctor_name"], "Dr. Marcus Reed")

    def test_doctor_filter(self):
        tools.book_appointment(FREE_PATIENT_A, NAIR, NEXT_MONDAY, "14:00")
        tools.book_appointment(FREE_PATIENT_A, REED, NEXT_MONDAY, "10:00")
        appts = tools.find_patient_appointments(FREE_PATIENT_A, doctor_id=NAIR)["appointments"]
        self.assertEqual(len(appts), 1)


if __name__ == "__main__":
    unittest.main()
