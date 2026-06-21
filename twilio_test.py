
import os
from twilio.rest import Client
# Find your Account SID and Auth Token at twilio.com/console
# and set the environment variables. See http://twil.io/secure
account_sid = os.getenv("account_sid")
auth_token = os.getenv("auth_token")
client = Client(account_sid, auth_token)
 
call = client.calls.create(
    to="+201033998089",
    from_="+19142561415",
    twiml="<Response><Say>Ahooooooy! Welcome to your automated call.</Say></Response>"

)
 
print(call.sid)