import os
import json
import asyncio
from openai import AsyncAzureOpenAI


client = AsyncAzureOpenAI( azure_endpoint="https://cexa-66.openai.azure.com/", api_key="C2yoChAG2d8mBGjUWSUqBuD0OGr7mYpapfe5Ge8rWlHMLQKQ4viGJQQJ99CBACYeBjFXJ3w3AAABACOGclL3", api_version="2023-05-15", )

async def generate_faq_for_cluster(cluster_messages: list[str]) -> dict:
    messages_text = "\n".join(f"- {message}" for message in cluster_messages)

    prompt = f"""
You are analyzing customer support messages in Arabic and English.

Here are {len(cluster_messages)} messages that ask about the same topic:

{messages_text}

Generate:
A clean FAQ question that summarizes what these users are asking.

Return valid JSON in this format:
{{
    "question": "...",
}}
"""

    response = await client.chat.completions.create(
        # Use the Azure deployment name here
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": "You generate FAQ questions and answers."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )

    content = response.choices[0].message.content

    if not content:
        raise ValueError("The model returned an empty response.")

    return json.loads(content)


async def main():
    result = await generate_faq_for_cluster(
        ["Hello, how are you?", "how are you doing?", "I am fine, thank you!", "What is the weather like?", "today is warm", "it is a beautiful day", "yesterday the weather was nice", "what is your name?"]
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())