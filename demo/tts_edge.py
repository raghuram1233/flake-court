"""Generate one narration WAV per scene with a natural neural voice (edge-tts).

Usage: python tts_edge.py <offline|ollama> <out_dir> <ffmpeg> [voice] [rate]
Writes <out_dir>/<scene>.wav and clips.json in the same format as tts.ps1.
Needs `pip install edge-tts` and an internet connection (no account or key).
"""

import asyncio
import json
import subprocess
import sys
import wave
from pathlib import Path

import edge_tts

mode, out_dir, ffmpeg = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
voice = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else "en-US-AndrewNeural"
rate = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] else "+0%"
out_dir.mkdir(parents=True, exist_ok=True)
scenes = json.loads((Path(__file__).parent / "narration.json").read_text(encoding="utf-8"))["scenes"]


async def main():
    clips = []
    for s in scenes:
        entry = s.get(mode, s)
        say = entry.get("neural", entry["text"])  # neural voices read the subtitle text as written
        mp3, wav = out_dir / f"{s['id']}.mp3", out_dir / f"{s['id']}.wav"
        await edge_tts.Communicate(say, voice, rate=rate).save(str(mp3))
        subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(mp3), "-ar", "48000", "-ac", "1", str(wav)], check=True)
        with wave.open(str(wav)) as w:
            ms = int(w.getnframes() * 1000 / w.getframerate())
        clips.append({"id": s["id"], "text": entry["text"], "wav": str(wav), "ms": ms})
        print(f"{s['id']}: {ms} ms")
    (out_dir / "clips.json").write_text(json.dumps(clips, indent=1), encoding="utf-8")


asyncio.run(main())
