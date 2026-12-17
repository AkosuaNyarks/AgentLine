-- Clinic voice agent v1 schema (SQLite)
-- Run `PRAGMA foreign_keys = ON;` on every connection, or foreign keys are ignored.

CREATE TABLE IF NOT EXISTS Doctors (
    doctor_id   INTEGER PRIMARY KEY,
    first_name  TEXT NOT NULL,
    last_name   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS Patients (
    patient_id     INTEGER PRIMARY KEY,
    first_name     TEXT NOT NULL,
    last_name      TEXT NOT NULL,
    date_of_birth  TEXT NOT NULL CHECK (date_of_birth IS date(date_of_birth))  -- 'YYYY-MM-DD'
);

CREATE TABLE IF NOT EXISTS Appointments (
    appointment_id  INTEGER PRIMARY KEY,
    doctor_id       INTEGER NOT NULL REFERENCES Doctors(doctor_id),
    patient_id      INTEGER NOT NULL REFERENCES Patients(patient_id),
    start_time      TEXT NOT NULL
        CHECK (start_time IS datetime(start_time))               -- 'YYYY-MM-DD HH:MM:SS'
        CHECK (strftime('%M', start_time) IN ('00', '30'))       -- half-hour grid
        CHECK (strftime('%S', start_time) = '00'),
    UNIQUE (doctor_id, start_time),   -- a doctor can't have two appointments at once
    UNIQUE (patient_id, start_time)   -- a patient can't have two appointments at once
);

CREATE TABLE IF NOT EXISTS Availability (
    availability_id  INTEGER PRIMARY KEY,
    doctor_id        INTEGER NOT NULL REFERENCES Doctors(doctor_id),
    day_of_week      INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),  -- 0 = Sunday, matches strftime('%w')
    start_time       TEXT NOT NULL CHECK (start_time IS time(start_time)),  -- 'HH:MM:SS'
    end_time         TEXT NOT NULL CHECK (end_time IS time(end_time))
    CHECK (end_time > start_time)
);