#!/usr/bin/env python3
"""Build 2-minute MP3 chunks directly from source WAV + EDL for ear-verification via read_file."""
import argparse
import json
import os
import subprocess
import wave
import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True, help="16kHz mono source WAV")
    ap.add_argument("--edl", required=True, help="EDL JSON with clips[{start, end}]")
    ap.add_argument("--out-dir", required=True, help="Directory for 2-min MP3 chunks")
    ap.add_argument("--chunk-sec", type=int, default=120)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    with open(args.edl, "r", encoding="utf-8") as f:
        clips = json.load(f)["clips"]

    with wave.open(args.wav, "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    # Assemble edited audio with 8ms edge fades
    fade_n = int(sr * 0.008)
    fade_in = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
    fade_out = np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    parts = []
    for c in clips:
        s_i = max(0, int(round(c["start"] * sr)))
        e_i = min(len(audio), int(round(c["end"] * sr)))
        seg = audio[s_i:e_i].copy()
        if len(seg) > 2 * fade_n:
            seg[:fade_n] *= fade_in
            seg[-fade_n:] *= fade_out
        parts.append(seg)

    full = np.concatenate(parts)
    total_sec = len(full) / sr
    step = args.chunk_sec * sr
    n_chunks = int(np.ceil(len(full) / step))

    for i in range(n_chunks):
        sub = full[i * step:(i + 1) * step]
        start_s = i * args.chunk_sec
        tmp_wav = os.path.join(args.out_dir, f"_tmp_{i}.wav")
        out_mp3 = os.path.join(args.out_dir, f"chunk_{i+1:02d}_{start_s:04d}s.mp3")
        with wave.open(tmp_wav, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(np.clip(sub * 32767, -32768, 32767).astype(np.int16).tobytes())
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", tmp_wav, "-ac", "1", "-ar", "22050", "-b:a", "64k", out_mp3],
            check=True,
        )
        os.remove(tmp_wav)
        print(f"  {out_mp3} ({len(sub)/sr:.1f}s)")

    print(f"DONE! {n_chunks} listen MP3 chunks (total {total_sec:.1f}s) in {args.out_dir}")


if __name__ == "__main__":
    main()
