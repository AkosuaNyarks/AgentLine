import os
import sqlite3
from datetime import date, datetime, time, timedelta

from faker import Faker

DB_path ="clinic.db"

def get_connected():
    conn=sqlite3.connect(DB_path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn=get_connected()
    with open("schema.sql") as f:
        conn.executescript(f.read())
    conn.close()



def seed():
    conn = get_connected()

    # Doctors: (first name, last name, working days, shifts).
    # Days use 0 = Sunday, so 1-5 is Monday-Friday.
    # Two shifts in a day leave a gap between them, which is the lunch break.
    weekdays = [1, 2, 3, 4, 5]
    doctors = [
        ("Ana", "Lindsay", [2], [("09:00:00", "17:00:00")]),
        ("Marcus", "Reed", weekdays, [("09:00:00", "17:00:00")]),
        ("Priya", "Nair", weekdays, [("09:00:00", "12:00:00"), ("13:00:00", "17:00:00")]),
        ("Elena", "Torres", weekdays, [("08:00:00", "16:00:00")]),
    ]
    doctor_ids = {}
    for first_name, last_name, days, shifts in doctors:
        cursor = conn.execute(
            "INSERT INTO Doctors (first_name, last_name) VALUES (?, ?)",
            (first_name, last_name),
        )
        doctor_ids[last_name] = cursor.lastrowid
        for day in days:
            for start_time, end_time in shifts:
                conn.execute(
                    "INSERT INTO Availability (doctor_id, day_of_week, start_time, end_time) VALUES (?, ?, ?, ?)",
                    (doctor_ids[last_name], day, start_time, end_time),
                )

    # Edge case: same name, different birthdates.
    for date_of_birth in ("1999-04-02", "1985-11-17"):
        conn.execute(
            "INSERT INTO Patients (first_name, last_name, date_of_birth) VALUES (?, ?, ?)",
            ("Sam", "Lee", date_of_birth),
        )

    # 20 fake patients. The seed makes Faker produce the same people every run.
    # Fixed birthdate limits matter too: fake.date_of_birth() depends on today's date.
    fake = Faker("en_US")
    fake.seed_instance(42)
    fake_patient_ids = []
    for _ in range(20):
        date_of_birth = fake.date_between_dates(date(1940, 1, 1), date(2007, 12, 31))
        cursor = conn.execute(
            "INSERT INTO Patients (first_name, last_name, date_of_birth) VALUES (?, ?, ?)",
            (fake.first_name(), fake.last_name(), date_of_birth.isoformat()),
        )
        fake_patient_ids.append(cursor.lastrowid)

    # Edge case: Dr. Lindsay is fully booked next Tuesday, 9:00 to 17:00.
    # Python's weekday() uses 0 = Monday, so Tuesday is 1 here (it is 2 in the database).
    # "or 7" means that if today is Tuesday, we use next week's.
    today = date.today()
    next_tuesday = today + timedelta(days=(1 - today.weekday()) % 7 or 7)
    first_slot = datetime.combine(next_tuesday, time(9, 0))
    for i in range(16):  # 8 hours = 16 half-hour slots, each with a different patient
        slot = first_slot + timedelta(minutes=30 * i)
        conn.execute(
            "INSERT INTO Appointments (doctor_id, patient_id, start_time) VALUES (?, ?, ?)",
            (doctor_ids["Lindsay"], fake_patient_ids[i], slot.strftime("%Y-%m-%d %H:%M:%S")),
        )

    conn.commit()
    conn.close()



if __name__ == "__main__":
    if os.path.exists(DB_path):
        os.remove(DB_path)

    init_db()
    seed()
    print("Database ready")
