"""Narration audio with edge-tts (free Microsoft Edge read-aloud voices, no API key).

For every segment of video/voiceover.json: one mp3 (<out>/voice/<id>.mp3), the word
boundary events edge-tts reports (<out>/voice/<id>.words.json) and the measured duration
(ffprobe). Writes <out>/voice/voice_timing.json.

  python video/make_voice.py [--out D:\\makefun\\relate2026\\video] [--voice en-US-AndrewNeural]
                             [--rate +0%] [--only id,id]
"""
import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = Path(r"D:\makefun\relate2026\video")


def ffprobe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True,
                         check=True)
    return round(float(out.stdout.strip()), 3)


async def synth(text, voice, rate, mp3, words_path):
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    words = []
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"text": chunk["text"], "start": chunk["offset"] / 1e7,
                              "end": (chunk["offset"] + chunk["duration"]) / 1e7})
    Path(words_path).write_text(json.dumps(words, indent=1, ensure_ascii=False), encoding="utf-8")
    return words


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--script", default=str(HERE / "voiceover.json"))
    ap.add_argument("--voice")
    ap.add_argument("--rate")
    ap.add_argument("--only")
    a = ap.parse_args()
    vo = json.loads(Path(a.script).read_text(encoding="utf-8"))
    voice = a.voice or vo.get("voice", "en-US-AndrewNeural")
    rate = a.rate or vo.get("rate", "+0%")
    vdir = Path(a.out) / "voice"
    vdir.mkdir(parents=True, exist_ok=True)
    timing_path = vdir / "voice_timing.json"
    keep = set(a.only.split(",")) if a.only else None
    segs = []
    for s in vo["segments"]:
        mp3, wj = vdir / f"{s['id']}.mp3", vdir / f"{s['id']}.words.json"
        speak = s.get("speak", s["text"])
        if keep is None or s["id"] in keep:
            words = asyncio.run(synth(speak, voice, rate, mp3, wj))
            print(f"{s['id']:7s} {len(words):3d} word boundaries  ", end="")
        else:
            words = json.loads(wj.read_text(encoding="utf-8"))
        dur = ffprobe_duration(mp3)
        print(f"{s['id']:7s} {dur:6.2f} s")
        segs.append({"id": s["id"], "text": s["text"], "speak": speak, "mp3": str(mp3),
                     "words": str(wj), "duration": dur,
                     "speech_end": round(words[-1]["end"], 3) if words else dur})
    total = round(sum(x["duration"] for x in segs), 2)
    timing_path.write_text(json.dumps({"voice": voice, "rate": rate, "total_seconds": total,
                                       "segments": segs}, indent=1, ensure_ascii=False),
                           encoding="utf-8")
    print(f"total narration {total:.2f} s, voice {voice}, rate {rate} -> {timing_path}")


if __name__ == "__main__":
    main()
