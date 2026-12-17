import json
from dotenv import load_dotenv
import tools as clinic_tools

from config import MODEL
from openai import OpenAI
from tools_schema import TOOLS as TOOL_SCHEMAS
from system_prompt import build_system_prompt

GREETING ="Thank you for calling Skin First Dermatology Clinic, this is Carl. How can I help you today?"

TOOL_FUNCTIONS ={
    "verify_patient": clinic_tools.verify_patient,
    "find_doctor":clinic_tools.find_doctor,
    "check_availability":clinic_tools.check_availability,
    "book_appointment":clinic_tools.book_appointment,
    "find_patient_appointments":clinic_tools.find_patient_appointments,
    "reschedule_appointment":clinic_tools.reschedule_appointment
}

load_dotenv()
client = OpenAI()


def handle_turn(conversations,caller_text):
    conversations.append(
        {"role":"user", "content":caller_text}
    )

    while True:
        response = client.responses.create(
            model=MODEL,
            reasoning={"effort": "none"},
            instructions=build_system_prompt(),
            tools=TOOL_SCHEMAS,
            input=conversations
        )
        conversations +=response.output

        called_a_tool=False
        for item in response.output:
            if item.type == "function_call":
                called_a_tool=True
                args=json.loads(item.arguments)
                func=TOOL_FUNCTIONS[item.name]
                result =func(** args)

                conversations.append({
                    "type":"function_call_output",
                    "call_id":item.call_id,
                    "output":json.dumps(result)
                })
        if not called_a_tool:
            return response.output_text




def main():
    conversations = [{"role" : "assistant", "content": GREETING}]
    print("CARL: " ,GREETING)

    while True:
        caller_text = input("YOU: ")
        if caller_text.lower() in ("bye","quit","exit"):
            break
        reply=handle_turn(conversations,caller_text)
        print("CARL: ", reply)

if  __name__== "__main__":
    main()