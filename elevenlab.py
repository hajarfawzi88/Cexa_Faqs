import os
import asyncio
from dotenv import load_dotenv

from livekit.agents.utils import http_context
from livekit.plugins import elevenlabs

load_dotenv()


async def main():
    async with http_context.open():
        tts = elevenlabs.TTS(
            api_key=os.getenv("ELEVEN_API_KEY"),
            voice_id="21m00Tcm4TlvDq8ikWAM",  # Rachel - female voice
            model="eleven_flash_v2_5",
            voice_settings=elevenlabs.VoiceSettings(
                stability=0.3,
                similarity_boost=0.8,
                style=0.0,
                use_speaker_boost=True,
                speed=1.0,
            ),
            language="ar",
        )

        text = "أهلاً بحضرتك، دي تجربة بسيطة للصوت من إليفن لابس."

        async with tts.synthesize(text) as stream:
            async for chunk in stream:
                print("Received audio chunk:", type(chunk))


asyncio.run(main())