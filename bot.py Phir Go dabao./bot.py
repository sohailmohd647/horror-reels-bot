import asyncio, json, math, os, random, subprocess, sys, time, glob
from pathlib import Path
import requests

VOICE = "hi-IN-MadhurNeural"   # female voice: hi-IN-SwaraNeural
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

PROMPT = """You write Hindi Instagram Reels about horror, scary mysteries, unexplained
incidents and creepy facts. Return JSON only, with these keys:
"title": short Hindi title,
"narration": 85-110 words of spoken Hindi in Devanagari. Strong hook first, then
suspense, then a question to the viewer. No emojis, headings or stage directions.
"caption": Hindi caption with 5 hashtags,
"queries": 8 short ENGLISH stock-video searches (e.g. "dark forest fog"),
"check": in Hindi, what is verified, what is only a legend, and what to fact-check.
Rules: never invent facts, dates or people. Call legends legends and fiction fiction.
No gore, no real crime victims. Do not repeat these topics: """

def script():
    history = Path("history.txt")
    used = history.read_text(encoding="utf-8")[-3000:] if history.exists() else ""
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json={"contents": [{"parts": [{"text": PROMPT + used}]}],
              "generationConfig": {"responseMimeType": "application/json"}},
        timeout=120)
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return json.loads("".join(p.get("text", "") for p in parts))

async def speak(text):
    import edge_tts
    words = []
    tts = edge_tts.Communicate(text, VOICE, rate="-5%", pitch="-4Hz", boundary="WordBoundary")
    with open("voice.mp3", "wb") as f:
        async for c in tts.stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] == "WordBoundary":
                start = c["offset"] / 1e7
                words.append((start, start + c["duration"] / 1e7, c["text"]))
    return words

def length(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", path])
    return float(out)

def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)

def stamp(t):
    cs = int(round(t * 100))
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"

def subtitles(words):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Bold, Encoding
Style: S,Noto Sans Devanagari,82,&H00FFFFFF,&H00000000,1,6,2,2,80,80,520,1,1

[Events]
Format: Layer, Start, End, Style, Text
"""
    lines = []
    for i in range(0, len(words), 3):
        g = words[i:i+3]
        text = " ".join(w[2] for w in g)
        lines.append(f"Dialogue: 0,{stamp(g[0][0])},{stamp(g[-1][1])},S,{text}")
    Path("subs.ass").write_text(head + "\n".join(lines), encoding="utf-8")

def clips(queries, count):
    files, credits, seen = [], [], set()
    queries = queries + ["dark forest", "fog night", "abandoned house", "candle dark"]
    for q in queries * 2:
        if len(files) == count:
            break
        r = requests.get("https://pixabay.com/api/videos/", timeout=60, params={
            "key": os.environ["PIXABAY_API_KEY"], "q": q[:100],
            "safesearch": "true", "per_page": 20})
        r.raise_for_status()
        hits = [h for h in r.json()["hits"] if h["id"] not in seen]
        if not hits:
            continue
        hit = random.choice(hits)
        seen.add(hit["id"])
        name = f"raw{len(files)}.mp4"
        Path(name).write_bytes(requests.get(hit["videos"]["medium"]["url"], timeout=180).content)
        files.append(name)
        credits.append(hit["pageURL"])
    if not files:
        sys.exit("No footage found")
    return files, credits

def render(files, duration, count, out):
    seg = duration / count
    with open("list.txt", "w") as lst:
        for i in range(count):
            ffmpeg("-stream_loop", "-1", "-i", files[i % len(files)], "-t", f"{seg:.3f}",
                   "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,"
                          "crop=1080:1920,setsar=1,fps=30,eq=brightness=-0.08:saturation=0.7",
                   "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                   f"part{i}.mp4")
            lst.write(f"file 'part{i}.mp4'\n")
    inputs = ["-f", "concat", "-safe", "0", "-i", "list.txt", "-i", "voice.mp3"]
    music = glob.glob("music/*.mp3")
    audio = "[1:a]anull[a]"
    if music:
        inputs += ["-stream_loop", "-1", "-i", random.choice(music)]
        audio = "[2:a]volume=0.12[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    ffmpeg(*inputs, "-filter_complex", f"[0:v]ass=subs.ass[v];{audio}",
           "-map", "[v]", "-map", "[a]", "-t", f"{duration:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", out)

def make():
    for _ in range(3):
        data = script()
        words = asyncio.run(speak(data["narration"]))
        duration = length("voice.mp3") + 0.5
        if 30 <= duration <= 60 and words:
            break
    else:
        sys.exit("Could not get a 30-60 second script, run again")
    subtitles(words)
    count = math.ceil(duration / 5)
    files, credits = clips(data["queries"], count)
    Path("site").mkdir(exist_ok=True)
    video = f"{os.environ['GITHUB_RUN_ID']}.mp4"
    render(files, duration, count, f"site/{video}")
    caption = data["caption"] + "\n\nAI voiceover"
    Path("meta.json").write_text(json.dumps({"caption": caption}, ensure_ascii=False), encoding="utf-8")
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;")
    Path("site/index.html").write_text(
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<h3>{esc(data["title"])}</h3><video src="{video}" controls style="width:100%"></video>'
        f'<pre style="white-space:pre-wrap">{esc(caption)}\n\nCHECK: {esc(data["check"])}'
        f'\n\nFootage:\n{esc(chr(10).join(credits))}</pre>', encoding="utf-8")
    with open("history.txt", "a", encoding="utf-8") as f:
        f.write(data["title"] + "\n")

def publish():
    base = "https://graph.instagram.com"
    token = os.environ["IG_TOKEN"]
    user = os.environ["IG_USER_ID"]
    url = os.environ["VIDEO_URL"]
    if requests.head(url, timeout=60).status_code != 200:
        sys.exit("Video is gone (a newer run replaced it). Run again.")
    caption = json.loads(Path("meta.json").read_text(encoding="utf-8"))["caption"]
    def call(method, path, **params):
        r = requests.request(method, f"{base}/{path}",
                             params={**params, "access_token": token}, timeout=120)
        if not r.ok:
            sys.exit(f"Instagram error: {r.text}")
        return r.json()
    box = call("POST", f"{user}/media", media_type="REELS", video_url=url, caption=caption)["id"]
    for _ in range(60):
        status = call("GET", box, fields="status_code,status")
        if status["status_code"] == "FINISHED":
            break
        if status["status_code"] in ("ERROR", "EXPIRED"):
            sys.exit(str(status))
        time.sleep(10)
    else:
        sys.exit("Instagram processing timed out")
    print(call("POST", f"{user}/media_publish", creation_id=box))

if __name__ == "__main__":
    {"make": make, "publish": publish}[sys.argv[1]]()
