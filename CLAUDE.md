# AgentLine
 
Inbound voice agent for a dermatology clinic: verifies existing patients and books or reschedules appointments. v1 uses Python and SQLite.
 
## Before making changes
 
- Read DESIGN.md and follow its tools, data model and rules.
- The schema is in schema.sql. Don't change it without asking me first.
- Booking rules are enforced in code and the database, never left to the LLM.
 
## Files
 
- schema.sql: table definitions
- db.py: get_connected() (turns on foreign keys), init_db(), seed()
- DESIGN.md: the full design
 
## Conventions
 
- Always use `?` placeholders for SQL values; never build SQL with f-strings.
- Get connections through get_connected() so foreign keys stay on.
- Dates are 'YYYY-MM-DD', datetimes 'YYYY-MM-DD HH:MM:SS', day_of_week 0–6 with 0 = Sunday.
 
## How I want to work
 
I'm learning. Explain what you change and why, keep changes small, and ask before large edits.

## Status
Done: tools.py,6 tools + passing tests, db.py seeding,tools_schema.py,system_prompt.py
In progess: