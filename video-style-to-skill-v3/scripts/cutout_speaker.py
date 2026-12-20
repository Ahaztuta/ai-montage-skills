#!/usr/bin/env python3
"""Extract a talking-head segment and rotoscope/cut out the speaker into VP9+Alpha WebM (v3 with ResourceGuard)."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def check_disk_gb(path: str, min_gb: float = 2.0) -> None:
    target = Path(path).resolve()
    while not target.exists() and target.parent != target:
        target = target.parent
    free_gb = shutil.disk_usage(target).free / (1024 ** 3)
    if free_gb < min_gb:
        raise SystemExit(f"[ResourceGuard] Low disk space: {free_gb:.1f} GB free (< {min_gb:.1f} GB required).")


def run_cmd(cmd: list, desc: str) -> subprocess.CompletedProcess:
    print(f"[cutout_speaker] {desc}: {' '.join(cmd)}")
    return subprocess.run(cmd, check=True)


def verify_alpha(webm_path: str):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,pix_fmt,width,height,r_frame_rate,duration:stream_tags=alpha_mode",
        "-of", "json", webm_path,
    ]
    res = subprocess.run(cmd, check=True, capture_output=True, text=True)
    streams = json.loads(res.stdout or "{}").get("streams", [])
    if not streams:
        return False, {"error": "No video stream found"}
    st = streams[0]
    pix_fmt = str(st.get("pix_fmt", "")).lower()
    alpha_mode = str((st.get("tags") or {}).get("alpha_mode", "")).strip()
    has_alpha = ("yuva" in pix_fmt) or ("rgba" in pix_fmt) or (alpha_mode == "1")
    return has_alpha, {
        "codec": st.get("codec_name"), "pix_fmt": pix_fmt, "alpha_mode": alpha_mode or None,
        "width": st.get("width"), "height": st.get("height"),
        "r_frame_rate": st.get("r_frame_rate"), "duration": st.get("duration"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Cut out speaker into transparent VP9+Alpha WebM for HyperFrames.")
    parser.add_argument("--input", required=True, help="Path to source/master video (MP4/MOV).")
    parser.add_argument("--start", type=float, required=True, help="Segment start timestamp in seconds.")
    parser.add_argument("--duration", type=float, required=True, help="Segment duration in seconds.")
    parser.add_argument("--out", required=True, help="Output transparent WebM path.")
    parser.add_argument("--quality", default="best", choices=["fast", "balanced", "best"])
    parser.add_argument("--height", type=int, default=720, choices=[720, 1080, 1440])
    parser.add_argument("--fps", type=int, default=0, help="Target FPS (0 keeps source FPS).")
    parser.add_argument("--background-output", default=None, help="Optional clean background plate path.")
    args = parser.parse_args()

    if not os.path.isfile(args.input):
        raise SystemExit(f"Error: input file not found: {args.input}")
    if args.duration <= 0:
        raise SystemExit("Error: --duration must be > 0")
    check_disk_gb(args.out, min_gb=2.0)

    for tool in ("ffmpeg", "ffprobe", "npx"):
        if shutil.which(tool) is None:
            raise SystemExit(f"Error: required tool '{tool}' not found in PATH.")

    out_abs = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_abs) or ".", exist_ok=True)
    bg_abs = os.path.abspath(args.background_output) if args.background_output else None
    if bg_abs:
        os.makedirs(os.path.dirname(bg_abs) or ".", exist_ok=True)

    width = int(round(args.height * 16 / 9))
    vf_parts = [f"scale={width}:{args.height}:force_original_aspect_ratio=increase", f"crop={width}:{args.height}"]
    if args.fps > 0:
        vf_parts.append(f"fps={args.fps}")
    tmp_dir = tempfile.mkdtemp(prefix="v3_cutout_")
    tmp_clip = os.path.join(tmp_dir, "segment.mp4")

    try:
        run_cmd([
            "ffmpeg", "-y", "-v", "error", "-ss", f"{args.start:.6f}", "-i", args.input,
            "-t", f"{args.duration:.6f}", "-vf", ",".join(vf_parts),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "15", "-keyint_min", "15",
            "-pix_fmt", "yuv420p", "-an", tmp_clip,
        ], f"Extracting {args.duration:.2f}s @ {args.start:.2f}s ({width}x{args.height})")

        rm_cmd = ["npx", "-y", "hyperframes", "remove-background", tmp_clip, "-o", out_abs, "--quality", args.quality]
        if bg_abs:
            rm_cmd += ["--background-output", bg_abs]
        run_cmd(rm_cmd, f"Removing background (quality={args.quality})")

        has_alpha, meta = verify_alpha(out_abs)
        print(f"[cutout_speaker] ffprobe: {json.dumps(meta, ensure_ascii=False)}")
        if not has_alpha:
            raise SystemExit(f"ERROR: Output {out_abs} missing alpha channel.")
        print(f"[cutout_speaker] OK: {out_abs} ({os.path.getsize(out_abs)/(1024*1024):.2f} MB)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
