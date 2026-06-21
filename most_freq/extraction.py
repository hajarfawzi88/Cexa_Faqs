import requests

def fetch_user_messages():
    r = requests.get(
        "https://cexa.northeurope.cloudapp.azure.com/5006/whatsapp_messages",
        params={"start_date": "2026-01-01", "end_date": "2026-12-31"}
    )
    msgs = r.json()
    return [
        m["message_text"] for m in msgs
        if not m["messages_sender"].startswith("agent_")
        and len(m["message_text"].strip()) > 10
    ]
print(fetch_user_messages())