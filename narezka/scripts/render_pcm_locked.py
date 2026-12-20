#!/usr/bin/env python3
"""Zero-drift PCM-locked direct render from source video + EDL JSON (macOS / Linux / Windows)."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed


def pick_video_encoder(preferred="auto"):
    if preferred != "auto":
        return preferred
    if sys.platform == "darwin":
        r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
        if "h264_videotoolbox" in r.stdout:
            return "h264_videotoolbox"
    return "libx264"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edl", required=True, help="Path to edl.json")
    ap.add_argument("--out", required=True, help="Output MP4 path")
    ap.add_argument("--height", type=int, default=1080, help="Output height (720 or 1080); preserves aspect ratio")
    ap.add_argument("--bitrate", default="10000k", help="Target video bitrate for hardware encoder (e.g. 4500k / 10000k)")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--encoder", default="auto", choices=["auto", "h264_videotoolbox", "libx264"])
    args = ap.parse_args()

    t0 = time.time()
    with open(args.edl, "r", encoding="utf-8") as f:
        edl = json.load(f)

    src = edl["source"]
    clips = edl["clips"]
    fps = args.fps
    encoder = pick_video_encoder(args.encoder)

    pdir = os.path.join(os.path.dirname(os.path.abspath(args.out)), "_pieces_pcm_tmp")
    os.makedirs(pdir, exist_ok=True)
    total_dur = sum(c["end"] - c["start"] for c in clips)
    print(
        f"Rendering {len(clips)} PCM-locked clips from {os.path.basename(src)} "
        f"-> h={args.height}@{fps} [{encoder}] ({total_dur:.2f}s)...",
        flush=True,
    )

    def render_piece(idx, c):
        s = c["start"]
        nframes = max(1, int(round((c["end"] - s) * fps)))
        exact_dur = nframes / float(fps)
        out = os.path.join(pdir, f"p_{idx:04d}.mov")
        fo = max(0.0, exact_dur - 0.010)
        af = (
            f"aresample=48000:async=1:first_pts=0,"
            f"apad,atrim=0:{exact_dur:.6f},"
            f"afade=t=in:st=0:d=0.008,afade=t=out:st={fo:.4f}:d=0.010"
        )
        v_enc_args = (
            ["-c:v", "h264_videotoolbox", "-b:v", args.bitrate]
            if encoder == "h264_videotoolbox"
            else ["-c:v", "libx264", "-preset", "fast", "-crf", "18"]
        )
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{s:.6f}", "-i", src,
            "-frames:v", str(nframes),
            "-vf", f"scale=-2:{args.height}:flags=lanczos,fps={fps},format=yuv420p",
            "-af", af,
            *v_enc_args,
            "-pix_fmt", "yuv420p", "-r", str(fps), "-video_track_timescale", str(fps * 1000),
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
            out,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Piece {idx} failed: {res.stderr}")
        return idx, out

    results = {}
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(render_piece, i, c): i for i, c in enumerate(clips)}
        for fut in as_completed(futs):
            idx, p = fut.result()
            results[idx] = p
            done += 1
            if done % 25 == 0 or done == len(clips):
                print(f"  [{done}/{len(clips)}] rendered ({time.time()-t0:.1f}s)", flush=True)

    lst = os.path.join(pdir, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for i in range(len(clips)):
            safe_p = results[i].replace("'", "'\\''")
            f.write(f"file '{safe_p}'\n")

    print("Concatenating PCM-locked clips -> single AAC encode (0ms drift)...", flush=True)
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", lst,
        "-c:v", "copy",
        "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
        "-movflags", "+faststart", args.out,
    ], check=True)

    shutil.rmtree(pdir, ignore_errors=True)

    pr = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "stream=codec_type,duration",
        "-of", "default=noprint_wrappers=1", args.out,
    ], capture_output=True, text=True)
    print(pr.stdout.strip(), flush=True)

    r = subprocess.run(
        ["ffmpeg", "-vn", "-i", args.out, "-af", "silencedetect=noise=-40dB:d=0.85", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    sils = [l for l in r.stderr.splitlines() if "silence_duration" in l]
    sz = os.path.getsize(args.out) / (1024 * 1024)
    print(f"DONE! {args.out} ({sz:.1f} MB, {total_dur:.2f}s, {len(clips)} clips) in {time.time()-t0:.1f}s | silences>=0.85s: {len(sils)}", flush=True)


if __name__ == "__main__":
    main()
