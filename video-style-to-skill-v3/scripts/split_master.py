#!/usr/bin/env python3
"""Split a long master talking-head video into frame-accurate HyperFrames parts with dense keyframes (-g 15)."""
import argparse
import os
import subprocess


def main():
    parser = argparse.ArgumentParser(description="Split master video into modular HyperFrames parts (dense keyframes, 0 sparse warnings).")
    parser.add_argument("--input", required=True, help="Path to master video (MP4/MOV).")
    parser.add_argument("--out-dir", required=True, help="Directory to write part_a.mp4, part_b.mp4, ...")
    parser.add_argument("--cuts", required=True, help="Comma-separated timestamps in seconds, e.g. 0,180.00,360.00")
    parser.add_argument("--width", type=int, default=1280, help="Output width (default: 1280; use 2560 for 1440p).")
    parser.add_argument("--height", type=int, default=720, help="Output height (default: 720; use 1440 for 1440p).")
    parser.add_argument("--fps", type=int, default=30, help="Output fps (default: 30).")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    pts = [float(x.strip()) for x in args.cuts.split(",") if x.strip()]
    if len(pts) < 2:
        raise SystemExit("Provide at least 2 timestamps in --cuts (start,end).")

    for i in range(len(pts) - 1):
        start, end = pts[i], pts[i + 1]
        dur = end - start
        letter = chr(ord("a") + i)
        out_path = os.path.join(args.out_dir, f"part_{letter}.mp4")
        print(f"Cutting part_{letter}.mp4: {start:.2f}s -> {end:.2f}s (dur {dur:.2f}s, -g 15)")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{start:.6f}", "-i", args.input, "-t", f"{dur:.6f}",
            "-vf", f"scale={args.width}:{args.height}:force_original_aspect_ratio=increase,crop={args.width}:{args.height},fps={args.fps}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "15", "-keyint_min", "15", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
            out_path
        ], check=True)
    print("Done splitting master into parts.")


if __name__ == "__main__":
    main()
