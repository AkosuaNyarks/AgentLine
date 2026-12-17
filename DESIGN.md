# Voice Agent v1 — Design Doc
 
## Overview
 
v1 is an inbound voice agent that answers calls for a dermatology clinic and books or reschedules appointments for existing patients.
 
Each turn of a call runs the same loop: the call arrives, the agent hears (speech-to-text), understands (the LLM reads the transcript), acts (LLM tool calling), and replies (text-to-speech). The loop repeats until the call ends.
 
**Core principle:** my code enforces the booking rules, not the LLM, because the LLM can be unreliable. The LLM handles understanding context and choosing which tool to call.
 
**In scope for v1**
 
- Existing patients: verify identity, book, reschedule, look up upcoming appointments
- Offering alternative slots when the requested one is taken
- Offering available doctors when the caller doesn't name one
 
**Out of scope for v1**
 
- New patient registration (the agent takes a message or transfers to staff)
- Medical advice of any kind
- Cancellations without rebooking
 
## Call flow
 
```
Greet → Identify caller (verify_patient) → Verified?
  no  → Take message or transfer → End call
  yes → Collect request (find_doctor, full date, time; for reschedule, find appointment first)
      → Check availability (check_availability) → Slot open?
          no  → Offer alternatives → caller picks a slot → Confirm
          yes → Confirm with caller (repeat full date)
      → Book or reschedule (tool re-checks the slot)
      → Anything else? yes → back to Collect request; no → End call
```
 
A call only reaches booking after the caller is verified and confirms the full date; after each request the agent loops back until the caller is done.
 
## Tools
 
The agent has six tools. The LLM decides when to call each one; my code runs it and returns only what the LLM needs. Once a patient or appointment is identified, tools pass IDs, never names.
 
### verify_patient
 
- **Purpose:** confirm the caller is an existing patient of the clinic
- **Inputs:** full name, date of birth
- **Returns:** patient ID
- **Errors:** couldn't verify patient. This is one generic error on purpose: saying which field was wrong would reveal whether a person is a patient here.
 
### find_doctor
 
- **Purpose:** turn the doctor name a caller says into a doctor_id the other tools can use; lists all doctors when the caller doesn't name one
- **Inputs:** last name (optional), first name (optional, used to break a tie). With no last name, returns every doctor.
- **Returns:** a list of matching doctors, each with doctor_id, first name and last name
- **Errors:** no doctor found with that name
- **Note:** two or more matches is not an error; the agent reads the names back and asks which doctor the caller means. Input is stripped of spaces and a leading "Dr.", and matched case-insensitively.
 
### check_availability
 
- **Purpose:** find out whether a doctor is free at a given time
- **Inputs:** doctor_id (from find_doctor), date, time
- **Returns:** whether the slot is open, plus a few nearby open slots if it isn't
- **Errors:** doctor doesn't exist; date is in the past; date is beyond the booking window (6 months, stored as a clinic setting); time is outside clinic hours
 
### book_appointment
 
- **Purpose:** add an appointment to the doctor's calendar
- **Inputs:** patient ID, doctor_id, date, time (the day of the week is derived from the date)
- **Returns:** appointment ID plus the confirmed date and time, never the full calendar
- **Errors:** slot was booked while the agent was confirming with the caller; patient already has an appointment at that time; time is outside clinic hours or the booking window
- **Rule:** re-checks availability itself before writing, rather than trusting the earlier check
 
### find_patient_appointments
 
- **Purpose:** find a patient's upcoming appointments when the caller doesn't know the details
- **Inputs:** patient ID (required); doctor_id and date range (optional filters)
- **Returns:** list of upcoming appointments, each with appointment ID, doctor, date, time
- **Errors:** no upcoming appointments found
- **Note:** only ever returns the verified patient's own appointments
 
### reschedule_appointment
 
- **Purpose:** change the date and/or time of an existing appointment
- **Inputs:** patient ID, appointment ID, new date, new time
- **Returns:** appointment ID plus the new date and time
- **Errors:** appointment doesn't exist; appointment doesn't belong to this patient; no availability at the new time; new time is outside clinic hours or the booking window
- **Rule:** all-or-nothing. If the new slot can't be booked, the original appointment stays unchanged (a database transaction).
 
## Edge cases
 
Each edge case is owned by one layer: a tool error (enforced in code), the call flow (handled by the agent), or the database.
 
| Edge case | Handled by | How |
| --- | --- | --- |
| Caller changes date or time before confirming | Call flow | Nothing is booked yet; the agent returns to checking availability |
| Caller changes date or time after booking | Tools | find_patient_appointments, then reschedule_appointment |
| Request outside clinic hours | Tools | check_availability and book_appointment return an error |
| Date in the past or beyond 6 months | Tools | check_availability and book_appointment return an error |
| Double-booking the same patient | Tools | book_appointment returns an error |
| Slot taken while the agent was confirming | Tools | book_appointment re-checks availability before writing |
| Changing someone else's appointment | Tools | Tools take the verified patient ID and only touch that patient's appointments |
| Reschedule fails halfway | Database | Transaction keeps the original appointment if the new booking fails |
| Caller can't be verified | Tools + call flow | One generic error; agent offers to take a message or transfer |
| Caller doesn't name a doctor | Call flow | find_doctor with no name returns all doctors; the agent reads them out and proceeds from the caller's choice |
| Ambiguous date ("Tuesday") | Call flow | Agent repeats back the full date before checking |
| Two matching appointments found | Call flow | Agent asks which one the caller means |
| Caller asks for medical advice | Call flow | Agent never gives medical advice; offers a message or transfer |
| New patient | Call flow | Out of scope for v1; agent takes a message or transfers |
 
## Data model
 
Four tables: doctors, patients, appointments, and availability. Open slots are not stored; check_availability calculates them as working hours minus booked appointments. The SQL lives in `schema.sql`.
 
### doctors
 
| Column | Key |
| --- | --- |
| doctor_id | PK |
| first_name |  |
| last_name |  |
 
### patients
 
| Column | Key |
| --- | --- |
| patient_id | PK |
| first_name |  |
| last_name |  |
| date_of_birth | text, 'YYYY-MM-DD' |
 
### appointments
 
The table that links doctors and patients (many-to-many): one row per visit.
 
| Column | Key |
| --- | --- |
| appointment_id | PK |
| doctor_id | FK to doctors |
| patient_id | FK to patients |
| start_time | datetime, 'YYYY-MM-DD HH:MM:SS' |
 
### availability
 
Working-hours rules, one row per doctor per working day ("works Tuesdays 9:00 to 17:00").
 
| Column | Key |
| --- | --- |
| availability_id | PK |
| doctor_id | FK to doctors |
| day_of_week | integer 0–6, where 0 = Sunday (matches SQLite's strftime('%w')) |
| start_time | time of day, 'HH:MM:SS' |
| end_time | time of day, 'HH:MM:SS' |
 
### Rules enforced by the database
 
- Unique (doctor_id, start_time) on appointments: a doctor can't have two appointments starting at once
- Unique (patient_id, start_time) on appointments: a patient can't have two appointments starting at once
- Appointments start only on the hour or half hour, so with fixed 30-minute slots, matching start times are the only way two appointments can collide
- Foreign keys are only enforced when each connection runs `PRAGMA foreign_keys = ON` (done in `get_connected()` in db.py)
 
### How check_availability decides a slot is open
 
A requested slot B is open only if both checks pass:
 
1. **The doctor is working:** an availability row exists for that doctor and day where B starts at or after its start_time and B ends at or before its end_time.
2. **No existing appointment A overlaps B:**
 
```
collision = (B.start < A.end) AND (A.start < B.end)
```
 
Back-to-back appointments are allowed (A ends 3:00, B starts 3:00 is not a collision). There is no buffer between appointments; breaks such as lunch are gaps between availability rows (Tuesday 9:00 to 12:00 and 13:00 to 17:00).
 
### Settings (config file for v1)
 
- Booking window: 6 months
- Appointment length: 30 minutes
 
These move to a settings table, keyed by clinic, if the system ever supports multiple clinics.

## Agent behavior
The system prompt lives in system_prompt.py. Key decisions:
- Agent: Ana at Skin First Dermatology Clinic; today's date is inserted at the start of each call
- Always verifies the caller before booking, rescheduling or looking up appointments
- Repeats relative dates back as full dates and gets a yes before any booking or change
- Refers new patients, medical questions and billing to the front desk
- Tells callers with urgent symptoms to call 911 instead of booking
- Never reveals why verification failed, never mentions other patients, never reads out IDs
- Speaks in short, phone-friendly sentences
 
## Open questions
 
- [ ] Should some visit types, such as new patients, get longer than 30 minutes?
- [ ] When verification fails, does the agent take a message or transfer to staff?
- [ ] How should new patients be handled in a later version?
- [ ] What happens if the caller gives a name and date of birth shared by two patients?
- [ ] Should cancellation become its own tool?
 