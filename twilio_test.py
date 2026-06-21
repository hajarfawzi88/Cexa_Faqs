
import os
from twilio.rest import Client
# Find your Account SID and Auth Token at twilio.com/console
# and set the environment variables. See http://twil.io/secure
account_sid = "AC9f8d5bd94fd2121a67b797757b6b72b8"
auth_token = "037b919d64f6ff684f1d7f3cf78527c5"
client = Client(account_sid, auth_token)
 
call = client.calls.create(
    to="+201033998089",
    from_="+19142561415",
    twiml="<Response><Say>Ahooooooy! Welcome to your automated call.</Say></Response>"

)
 
print(call.sid)