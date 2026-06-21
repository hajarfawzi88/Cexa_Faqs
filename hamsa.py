import requests
import pyaudio
import struct
import time
url = "https://api.tryhamsa.com/v1/realtime/tts-stream"

payload = {
    "text": "يا هلا ومسهلا أو الله يحييك : تقال للترحيب بالضيوف وإشعارهم بحفاوة الاستقبال.",
    "speaker": "Khawla",
    
    "dialect": "ksa",

    "mulaw": False
}
headers = {
    "Authorization": "Token e673940a-9004-4852-9063-23eccbfe58f8",
    "Content-Type": "application/json"
}

# Collect all chunks
response = requests.post(url, json=payload, headers=headers, stream=True)
audio_data = b""
for chunk in response.iter_content(chunk_size=1024):
    if chunk:
        audio_data += chunk

# Build WAV header manually (16-bit PCM, 22050 Hz, mono — adjust if needed)
sample_rate = 16000  
num_channels = 1
bits_per_sample = 16
data_size = len(audio_data)

wav_header = struct.pack('<4sI4s4sIHHIIHH4sI',
    b'RIFF', 36 + data_size, b'WAVE',
    b'fmt ', 16, 1, num_channels, sample_rate,
    sample_rate * num_channels * bits_per_sample // 8,
    num_channels * bits_per_sample // 8,
    bits_per_sample, b'data', data_size
)

# Play with pyaudio
p = pyaudio.PyAudio()
stream = p.open(format=pyaudio.paInt16, channels=num_channels, rate=sample_rate, output=True)
stream.write(wav_header + audio_data)
stream.stop_stream()
stream.close()
p.terminate()