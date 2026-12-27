import os
import sys
import asyncio
import subprocess
from pathlib import Path
import edge_tts

STORY = (
    "Raat ke do baje phone par ek message aaya. "
    "Message mein likha tha, peeche mat dekhna. "
    "Maine socha koi mazaak kar raha hai. "
    "Tabhi mere kamre ka darwaza apne aap khul gaya. "
    "Phone par doosra message aaya: Maine kaha tha na, peeche mat dekhna."
)

async def make_voice():
    voice = edge_tts.Communicate(
        STORY, "hi-IN-MadhurNeural", rate="-5%"
    )
    await voice.save("voice.mp3")

def make_video():
    Path("site").mkdir(exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=25",
        "-i", "voice.mp3",
        "-vf", "drawtext=text='RAAT KE 2 BAJE':fontcolor=white:fontsize=65:x=(w-text_w)/2:y=h/3",
        "-c:v", "libx264", "-c:a", "aac",
        "-shortest", "site/reel.mp4"
    ], check=True)

if __name__ == "__main__":
    asyncio.run(make_voice())
    make_video()
    print("Reel ready!")
