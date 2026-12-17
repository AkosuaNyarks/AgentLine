
import os
from dotenv import load_dotenv
load_dotenv()
PUBLIC_URL = os.environ["PUBLIC_URL"]

from flask import Flask, request,Response
from twilio.twiml.voice_response import VoiceResponse, Gather
from agent import handle_turn,GREETING


app = Flask (__name__)
calls ={}

def say_and_listen(text):
    response = VoiceResponse()
    gather= Gather(input="speech", action=f"{PUBLIC_URL}/gather", method="POST", speech_timeout="auto")
    gather.say(text)
    response.append(gather)
    response.redirect(f"{PUBLIC_URL}/gather", method="POST")
    return Response(str(response), mimetype="text/xml")


@app.route("/voice", methods =["POST"])
def voice():
    call_sid = request.form["CallSid"]
    calls[call_sid]=[{"role": "assistant", "content": GREETING}]
    return say_and_listen(GREETING)


@app.route("/gather", methods=["POST"])
def gather():
    call_sid = request.form["CallSid"]
    speech = request.form.get("SpeechResult")

    # TODO 1: if speech is empty or None, return say_and_listen with
    #         "Sorry, I didn't catch that. Could you say that again?"
    if not speech or not speech.strip():
        return say_and_listen("Sorry, I didn't catch that. Could you say that again?")


    if call_sid not in calls:
        calls[call_sid] = [{"role": "assistant", "content": GREETING}]
    conversation = calls[call_sid]

    # TODO 2: get Carl's reply by calling handle_turn with the conversation and the speech
    reply=handle_turn(conversation,speech)


    # TODO 3: return say_and_listen with the reply
    return say_and_listen(reply)



if __name__ =="__main__":
    app.run(port=5001,debug=True)

