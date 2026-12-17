
import calendar
import datetime as dt  # imported as "dt" so it doesn't clash with the date/time parameter names
import sqlite3

from config import APPOINTMENT_LENGTH_MINUTES, BOOKING_WINDOW_MONTHS
from db import get_connected

SLOT_LENGTH = dt.timedelta(minutes=APPOINTMENT_LENGTH_MINUTES)
# Passed to SQLite's datetime() as a ? value, so the SQL text itself stays fixed.
SLOT_MODIFIER = f"+{APPOINTMENT_LENGTH_MINUTES} minutes"
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"

def verify_patient(first_name: str, last_name: str ,date_of_birth:str)-> int|None:
    first_name = first_name.strip()
    last_name = last_name.strip()
    date_of_birth = date_of_birth.strip()

    conn= get_connected()
    rows = conn.execute(
        "SELECT patient_id FROM patients WHERE first_name= ? COLLATE NOCASE AND last_name= ? COLLATE NOCASE AND date_of_birth=?",(first_name,last_name,date_of_birth)

    ).fetchall()
    conn.close()
    if len(rows)==1:
        return rows[0][0]
    else:
        return None


def find_doctor(last_name:str | None = None ,first_name: str |None = None)-> list:
    if first_name is not None:
        first_name=first_name.strip()
    if last_name is not None:
        last_name=last_name.strip()
        for prefix in ("dr. ", "dr ", "doctor ","dr."):
            if last_name.lower().startswith(prefix):
                last_name = last_name[len(prefix):].strip()
                break
    
    conn=get_connected()
    sql= "SELECT doctor_id,first_name,last_name FROM doctors WHERE 1=1"
    params=[]

    if last_name:
        sql+= " AND last_name= ? COLLATE NOCASE"
        params.append(last_name)
    if first_name:
        sql+= " AND first_name= ? COLLATE NOCASE"
        params.append(first_name)

    rows=conn.execute (sql,params).fetchall()
    conn.close()

    return rows




# ---------- private helpers (not exposed to the LLM) ----------

def _parse_slot(date: str, time: str) -> dt.datetime | None:
    """Turn 'YYYY-MM-DD' + 'HH:MM' (or 'HH:MM:SS') into a datetime, or None if malformed."""
    date, time = date.strip(), time.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return dt.datetime.strptime(f"{date} {time}", fmt)
        except ValueError:
            pass
    return None


def _add_months(d: dt.date, months: int) -> dt.date:
    """Add calendar months, clamping the day (Aug 31 + 6 months -> Feb 28)."""
    month_index = d.month - 1 + months
    year, month = d.year + month_index // 12, month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return dt.date(year, month, day)


def _day_of_week(d: dt.date) -> int:
    """Database convention: 0 = Sunday. Python's weekday() uses 0 = Monday."""
    return (d.weekday() + 1) % 7


def _doctor_is_working(conn, doctor_id: int, slot: dt.datetime) -> bool:
    row = conn.execute(
        "SELECT 1 FROM Availability WHERE doctor_id = ? AND day_of_week = ? "
        "AND start_time <= ? AND end_time >= ?",
        (doctor_id, _day_of_week(slot.date()),
         slot.strftime("%H:%M:%S"), (slot + SLOT_LENGTH).strftime("%H:%M:%S")),
    ).fetchone()
    return row is not None


def _has_overlap(conn, column: str, owner_id: int, slot: dt.datetime,
                 ignore_appointment_id: int | None = None) -> bool:
    """DESIGN.md collision rule: (B.start < A.end) AND (A.start < B.end).
    column is "doctor_id" or "patient_id"; it is picked from a fixed pair, never from user input."""
    sql = {
        "doctor_id": "SELECT 1 FROM Appointments WHERE doctor_id = ? "
                     "AND start_time < ? AND datetime(start_time, ?) > ? AND appointment_id IS NOT ?",
        "patient_id": "SELECT 1 FROM Appointments WHERE patient_id = ? "
                      "AND start_time < ? AND datetime(start_time, ?) > ? AND appointment_id IS NOT ?",
    }[column]
    b_start = slot.strftime(DATETIME_FORMAT)
    b_end = (slot + SLOT_LENGTH).strftime(DATETIME_FORMAT)
    row = conn.execute(sql, (owner_id, b_end, SLOT_MODIFIER, b_start, ignore_appointment_id)).fetchone()
    return row is not None


def _nearby_slots(conn, doctor_id: int, slot: dt.datetime,
                  ignore_appointment_id: int | None = None, limit: int = 3) -> list[str]:
    """Up to `limit` open slots on the same day, closest to the requested time, as 'HH:MM'."""
    shifts = conn.execute(
        "SELECT start_time, end_time FROM Availability WHERE doctor_id = ? AND day_of_week = ?",
        (doctor_id, _day_of_week(slot.date())),
    ).fetchall()
    now = dt.datetime.now()
    candidates = []
    for shift_start, shift_end in shifts:
        current = dt.datetime.combine(slot.date(), dt.time.fromisoformat(shift_start))
        end = dt.datetime.combine(slot.date(), dt.time.fromisoformat(shift_end))
        while current + SLOT_LENGTH <= end:
            if (current != slot and current > now
                    and not _has_overlap(conn, "doctor_id", doctor_id, current, ignore_appointment_id)):
                candidates.append(current)
            current += SLOT_LENGTH
    candidates.sort(key=lambda c: abs(c - slot))  # closest first...
    return [c.strftime("%H:%M") for c in sorted(candidates[:limit])]  # ...then shown in time order


def _check_slot(conn, doctor_id: int, date: str, time: str,
                ignore_appointment_id: int | None = None) -> dict:
    """All the availability rules, run on an open connection so callers can use it inside a transaction."""
    if conn.execute("SELECT 1 FROM Doctors WHERE doctor_id = ?", (doctor_id,)).fetchone() is None:
        return {"available": False, "reason": "doctor doesn't exist"}

    slot = _parse_slot(date, time)
    if slot is None:
        return {"available": False, "reason": "invalid date or time format (use YYYY-MM-DD and HH:MM)"}

    if slot <= dt.datetime.now():
        return {"available": False, "reason": "that date and time is in the past"}

    if slot.date() > _add_months(dt.date.today(), BOOKING_WINDOW_MONTHS):
        return {"available": False,
                "reason": f"that date is more than {BOOKING_WINDOW_MONTHS} months ahead"}

    if slot.minute not in (0, 30) or slot.second != 0:
        return {"available": False, "reason": "appointments start on the hour or half hour"}

    if not _doctor_is_working(conn, doctor_id, slot):
        return {"available": False, "reason": "the doctor isn't working at that time",
                "alternatives": _nearby_slots(conn, doctor_id, slot, ignore_appointment_id)}

    if _has_overlap(conn, "doctor_id", doctor_id, slot, ignore_appointment_id):
        return {"available": False, "reason": "that slot is already booked",
                "alternatives": _nearby_slots(conn, doctor_id, slot, ignore_appointment_id)}

    return {"available": True}


# ---------- tools the LLM can call ----------

def check_availability(doctor_id: int, date: str, time: str) -> dict:
    conn = get_connected()
    try:
        return _check_slot(conn, doctor_id, date, time)
    finally:
        conn.close()


def book_appointment(patient_id: int, doctor_id: int, date: str, time: str) -> dict:
    conn = get_connected()
    try:
        # Take the write lock now, so no one can book between our check and our insert.
        conn.execute("BEGIN IMMEDIATE")

        if conn.execute("SELECT 1 FROM Patients WHERE patient_id = ?", (patient_id,)).fetchone() is None:
            conn.rollback()
            return {"success": False, "reason": "patient doesn't exist"}

        # Re-check rather than trusting the earlier check_availability call.
        check = _check_slot(conn, doctor_id, date, time)
        if not check["available"]:
            conn.rollback()
            return {"success": False, **{k: v for k, v in check.items() if k != "available"}}

        slot = _parse_slot(date, time)
        if _has_overlap(conn, "patient_id", patient_id, slot):
            conn.rollback()
            return {"success": False, "reason": "patient already has an appointment at that time"}

        cursor = conn.execute(
            "INSERT INTO Appointments (doctor_id, patient_id, start_time) VALUES (?, ?, ?)",
            (doctor_id, patient_id, slot.strftime(DATETIME_FORMAT)),
        )
        conn.commit()
        return {"success": True, "appointment_id": cursor.lastrowid,
                "date": slot.strftime("%Y-%m-%d"), "time": slot.strftime("%H:%M")}
    except sqlite3.IntegrityError as e:
        # Last line of defence: the database's UNIQUE constraints.
        conn.rollback()
        if "patient_id" in str(e):
            return {"success": False, "reason": "patient already has an appointment at that time"}
        return {"success": False, "reason": "that slot was just booked"}
    finally:
        conn.close()


def find_patient_appointments(patient_id: int, doctor_id: int | None = None,
                              start_date: str | None = None, end_date: str | None = None) -> dict:
    sql = (
        "SELECT a.appointment_id, a.doctor_id, d.first_name, d.last_name, a.start_time "
        "FROM Appointments a JOIN Doctors d ON d.doctor_id = a.doctor_id "
        "WHERE a.patient_id = ? AND a.start_time >= ?"
    )
    params = [patient_id, dt.datetime.now().strftime(DATETIME_FORMAT)]
    if doctor_id is not None:
        sql += " AND a.doctor_id = ?"
        params.append(doctor_id)
    if start_date:
        sql += " AND date(a.start_time) >= ?"
        params.append(start_date.strip())
    if end_date:
        sql += " AND date(a.start_time) <= ?"
        params.append(end_date.strip())
    sql += " ORDER BY a.start_time"

    conn = get_connected()
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    if not rows:
        return {"success": False, "reason": "no upcoming appointments found"}
    appointments = []
    for appointment_id, doc_id, first, last, start_time in rows:
        start = dt.datetime.strptime(start_time, DATETIME_FORMAT)
        appointments.append({
            "appointment_id": appointment_id,
            "doctor_id": doc_id,
            "doctor_name": f"Dr. {first} {last}",
            "date": start.strftime("%Y-%m-%d"),
            "time": start.strftime("%H:%M"),
        })
    return {"success": True, "appointments": appointments}


def reschedule_appointment(patient_id: int, appointment_id: int, new_date: str, new_time: str) -> dict:
    conn = get_connected()
    try:
        conn.execute("BEGIN IMMEDIATE")  # everything below is one transaction

        row = conn.execute(
            "SELECT patient_id, doctor_id, start_time FROM Appointments WHERE appointment_id = ?",
            (appointment_id,),
        ).fetchone()
        if row is None:
            conn.rollback()
            return {"success": False, "reason": "appointment doesn't exist"}
        owner_id, doctor_id, old_start = row
        if owner_id != patient_id:
            conn.rollback()
            return {"success": False, "reason": "appointment doesn't belong to this patient"}
        if dt.datetime.strptime(old_start, DATETIME_FORMAT) <= dt.datetime.now():
            conn.rollback()
            return {"success": False, "reason": "that appointment has already passed"}

        # Same doctor, new time. Ignore this appointment's own slot while checking.
        check = _check_slot(conn, doctor_id, new_date, new_time, ignore_appointment_id=appointment_id)
        if not check["available"]:
            conn.rollback()
            return {"success": False, **{k: v for k, v in check.items() if k != "available"}}

        slot = _parse_slot(new_date, new_time)
        if _has_overlap(conn, "patient_id", patient_id, slot, ignore_appointment_id=appointment_id):
            conn.rollback()
            return {"success": False, "reason": "patient already has an appointment at that time"}

        conn.execute(
            "UPDATE Appointments SET start_time = ? WHERE appointment_id = ?",
            (slot.strftime(DATETIME_FORMAT), appointment_id),
        )
        conn.commit()
        return {"success": True, "appointment_id": appointment_id,
                "date": slot.strftime("%Y-%m-%d"), "time": slot.strftime("%H:%M")}
    except sqlite3.IntegrityError as e:
        conn.rollback()  # the original appointment is left exactly as it was
        if "patient_id" in str(e):
            return {"success": False, "reason": "patient already has an appointment at that time"}
        return {"success": False, "reason": "that slot was just booked"}
    finally:
        conn.close()


if __name__ == "__main__":
    reed = find_doctor("Dr. Reed")[0][0]
    print(check_availability(reed, "2099-01-01", "10:00"))   # beyond the booking window
    lindsay = find_doctor("Lindsay")[0][0]
    today = dt.date.today()
    next_tuesday = today + dt.timedelta(days=(1 - today.weekday()) % 7 or 7)
    print(check_availability(lindsay, next_tuesday.isoformat(), "10:00"))  # fully booked


