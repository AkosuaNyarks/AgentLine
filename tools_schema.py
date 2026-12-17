TOOLS= [
{
    "type": "function",
    "name":"verify_patient",
    "description":"Verify that the caller is an existing patient. Call this before booking, "
                   "rescheduling or looking up appointments. Returns the patient_id if exactly "
                   "one patient matches, or null if verification fails. If it fails, don't tell "
                   "the caller which detail was wrong; ask them to repeat their name and date of "
                   "birth once, and if it fails again, offer to take a message.",
    "parameters": {

        "type":"object",
        "properties":{
            "first_name":{
                "type":"string",
                "description":"First name of patient as the caller says it",
            },
            "last_name":{
                "type":"string",
                "description":"Last name of patient as the caller says it",
            },
            "date_of_birth":{
                "type":"string",
                "description":"Patient's date of birth in YYYY-MM-DD format, e.g. 1999-04-02. Convert spoken dates to this format.",
            },
        },
        "required":["first_name","last_name","date_of_birth"],
        "additionalProperties":False
        },
    "strict":True
    },

    {

    "type": "function",
    "name":"find_doctor",
    "description":"Look up a doctor by name to get their doctor_id, which other tools need. "
    "Pass null for both names to list all doctors at the clinic, for example when the caller hasn't chosen one. "
    "Returns a list of matching doctors. If the list is empty, tell the caller no doctor by that name works here.  "
    "If it has one doctor, use that doctor_id. "
    "If it has more than one, read the full names and ask which one the caller means.  "
    "Only pass first_name to break a tie; otherwise pass null for it.",

    "parameters": {

        "type":"object",
        "properties":{
            "first_name":{
                "type":["string","null"],
                "description":"First name of doctor as the caller says it without the Dr. or Doctor Prefix",
            },
            "last_name":{
                "type":["string","null"],
                "description":"Last name of doctor as the caller says it without the Dr. or Doctor Prefix",
            }
        },
       "required": ["first_name", "last_name"],
        "additionalProperties": False
        },
        "strict": True
    },

    {
    "type": "function",
    "name":"check_availability",
    "description":"Check whether a doctor is free at a given date and time. Call this before asking the caller "
                  "to confirm a booking or a reschedule. "
                  "Returns available true or false. If false, it includes a reason and sometimes a list of "
                  "alternatives, which are open times on the same day; offer those to the caller. "
                  "If alternatives is empty or missing, ask the caller for a different date or time.",
    "parameters": {

        "type":"object",
        "properties":{
            "doctor_id":{
                "type":"integer",
                "description":"The doctor's ID, from find_doctor or find_patient_appointments. Never guess it.",
            },
            "date":{
                "type":"string",
                "description":"Appointment date in YYYY-MM-DD format, e.g. 2027-01-02. If the caller is vague, e.g. 'Tuesday', repeat the full date back to them first.",
            },
            "time":{
                "type":"string",
                "description":"Start time in 24-hour HH:MM format, e.g. 14:30. Appointments start on the hour or half hour.",
            },
        },
        "required":["doctor_id","date","time"],
        "additionalProperties":False
        },
    "strict":True
    },

    {
    "type": "function",
    "name":"book_appointment",
    "description":"Book a new appointment for a verified patient. Only call this after verify_patient succeeds, "
                  "check_availability says the slot is open, and the caller has confirmed the doctor, full date and time. "
                  "To move an existing appointment, use reschedule_appointment instead. "
                  "Returns success true with the appointment_id, date and time; read the date and time back to the caller. "
                  "If success is false, nothing was booked: explain the reason and offer the alternatives if there are any.",
    "parameters": {

        "type":"object",
        "properties":{
            "patient_id":{
                "type":"integer",
                "description":"The patient's ID, from verify_patient. Never guess it or ask the caller for it.",
            },
            "doctor_id":{
                "type":"integer",
                "description":"The doctor's ID, from find_doctor or find_patient_appointments. Never guess it.",
            },
            "date":{
                "type":"string",
                "description":"Appointment date the caller confirmed, in YYYY-MM-DD format, e.g. 2026-04-02.",
            },
            "time":{
                "type":"string",
                "description":"Start time the caller confirmed, in 24-hour HH:MM format, e.g. 14:30.",
            },
        },
        "required":["patient_id","doctor_id","date","time"],
        "additionalProperties":False
        },
    "strict":True
    },

    {
    "type": "function",
    "name":"find_patient_appointments",
    "description":"Look up a verified patient's upcoming appointments. Call this when the caller asks what they have "
                  "booked, or before rescheduling to get the appointment_id. "
                  "Pass null for any filter the caller didn't mention. "
                  "Returns success true with a list of appointments, each with appointment_id, doctor_id, doctor_name, "
                  "date and time. If there is more than one, ask which one the caller means. "
                  "If success is false, tell the caller no upcoming appointments were found.",
    "parameters": {

        "type":"object",
        "properties":{
            "patient_id":{
                "type":"integer",
                "description":"The patient's ID, from verify_patient. Never guess it or ask the caller for it.",
            },
            "doctor_id":{
                "type":["integer","null"],
                "description":"Only return appointments with this doctor, using the ID from find_doctor. Null for any doctor.",
            },
            "start_date":{
                "type":["string","null"],
                "description":"Only return appointments on or after this date, in YYYY-MM-DD format. Null for no start limit.",
            },
            "end_date":{
                "type":["string","null"],
                "description":"Only return appointments on or before this date, in YYYY-MM-DD format. Null for no end limit.",
            },
        },
        "required":["patient_id","doctor_id","start_date","end_date"],
        "additionalProperties":False
        },
    "strict":True
    },

    {
    "type": "function",
    "name":"reschedule_appointment",
    "description":"Move a verified patient's existing appointment to a new date and time with the same doctor. "
                  "Get the appointment_id from find_patient_appointments, check the new slot with check_availability, "
                  "and have the caller confirm the full new date and time before calling this. "
                  "Returns success true with the appointment_id and the new date and time; read them back to the caller, but not the ID. "
                  "If success is false, the original appointment is unchanged: say so, explain the reason and offer "
                  "the alternatives if there are any.",
    "parameters": {

        "type":"object",
        "properties":{
            "patient_id":{
                "type":"integer",
                "description":"The patient's ID, from verify_patient. Never guess it or ask the caller for it.",
            },
            "appointment_id":{
                "type":"integer",
                "description":"ID of the appointment to move, from find_patient_appointments. Never guess it or ask the caller for it.",
            },
            "new_date":{
                "type":"string",
                "description":"New date the caller confirmed, in YYYY-MM-DD format, e.g. 2026-04-02. If only the time is changing, pass the current date.",
            },
            "new_time":{
                "type":"string",
                "description":"New start time the caller confirmed, in 24-hour HH:MM format, e.g. 14:30. If only the date is changing, pass the current time.",
            },
        },
        "required":["patient_id","appointment_id","new_date","new_time"],
        "additionalProperties":False
        },
    "strict":True
    },

]
