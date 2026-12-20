#!/usr/bin/env python3
"""
v3 Cross-Platform True 4K Composite Engine (macOS / Windows / Linux):
Subcommands:
  1. cut-edl  : Cut an EDL JSON directly from a 4K master using exact cumulative frame accounting
                (-frames:v -> 0 ms drift across 200+ clips, zero downscaling to 720p!)
  2. overlay  : Composite transparent 2560x1440 RGBA WebM graphics onto native 3840x2160 speaker,
                with optional 4K foreground speaker cutout windows using mattes_out/ PNGs.
  3. finalize : Concatenate 4K chapter MP4s + copy clean 48 kHz audio into ONE continuous H.264 High CFR
                4K60 stream (auto-selects h264_videotoolbox -> h264_nvenc -> libx264; zero QuickTime freezes!).
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def ff_concat_escape(path) -> str:
    """Escape path safely for FFmpeg concat demuxer on macOS, Linux, and Windows."""
    return str(Path(path).resolve()).replace("\\", "/").replace("'", "'\\''")


def check_disk_gb(path: str, min_gb: float = 8.0) -> None:
    target = Path(path).resolve()
    while not target.exists() and target.parent != target:
        target = target.parent
    free_gb = shutil.disk_usage(target).free / (1024 ** 3)
    if free_gb < min_gb:
        raise SystemExit(f"[ResourceGuard] Only {free_gb:.1f} GB free (< {min_gb:.1f} GB required for 4K work).")


def detect_encoder(bitrate: str = "35M", intermediate: bool = False) -> tuple:
    """Return (hwaccel_in_flags, encoder_out_flags) tailored for macOS / NVIDIA / CPU."""
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout or ""
    if "h264_videotoolbox" in enc:
        if intermediate and "hevc_videotoolbox" in enc:
            return (["-hwaccel", "videotoolbox"], ["-c:v", "hevc_videotoolbox", "-q:v", "78", "-tag:v", "hvc1"])
        return (["-hwaccel", "videotoolbox"], [
            "-c:v", "h264_videotoolbox", "-b:v", bitrate, "-maxrate", "48M", "-bufsize", "70M",
            "-profile:v", "high", "-level:v", "5.2"
        ])
    if "h264_nvenc" in enc:
        return (["-hwaccel", "cuda"], [
            "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17",
            "-b:v", bitrate, "-maxrate", "48M", "-profile:v", "high"
        ])
    preset = "veryfast" if intermediate else "medium"
    return ([], ["-c:v", "libx264", "-preset", preset, "-crf", "16", "-profile:v", "high", "-level:v", "5.2"])


def cmd_cut_edl(args):
    check_disk_gb(args.output, min_gb=args.min_disk_gb)
    edl = json.load(open(args.edl, "r", encoding="utf-8"))
    clips = edl["clips"]
    fps = args.fps
    raw_durs = [float(c["end"]) - float(c["start"]) for c in clips]
    total_target_frames = args.target_frames if args.target_frames > 0 else int(round(sum(raw_durs) * fps))
    scale_f = (total_target_frames / float(fps)) / sum(raw_durs)

    jobs = []
    cum_t, cum_f = 0.0, 0
    for i, (c, d) in enumerate(zip(clips, raw_durs)):
        cum_t += d * scale_f
        nf = max(1, int(round(cum_t * fps)) - cum_f)
        cum_f += nf
        jobs.append((i, float(c["start"]), nf))

    hw_in, enc_out = detect_encoder(bitrate="35M", intermediate=True)
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    clips_dir = out_p.parent / f"_edl_clips_{out_p.stem}"
    clips_dir.mkdir(parents=True, exist_ok=True)

    print(f"[cut-edl] Cutting {len(clips)} clips -> exact {cum_f} frames ({cum_f/fps:.3f}s @ {fps}fps) using {enc_out[1]}...")
    t0 = time.time()

    def cut_one(job):
        idx, st, nf = job
        cp = clips_dir / f"c_{idx:04d}.mp4"
        pre = max(0.0, st - 1.5)
        fine = st - pre
        cmd = [
            "ffmpeg", "-y", "-v", "error", *hw_in,
            "-ss", f"{pre:.6f}", "-i", args.source,
            "-ss", f"{fine:.6f}", "-frames:v", str(nf), "-an",
            *enc_out, "-r", str(fps), "-video_track_timescale", str(fps * 1000), "-pix_fmt", "yuv420p",
            str(cp)
        ]
        subprocess.run(cmd, check=True)
        return idx, cp

    results = [None] * len(clips)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for idx, cp in ex.map(cut_one, jobs):
            results[idx] = cp

    concat_txt = clips_dir / "concat.txt"
    with open(concat_txt, "w", encoding="utf-8") as f:
        for p in results:
            f.write(f"file '{ff_concat_escape(p)}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-c", "copy", "-movflags", "+faststart", str(out_p)
    ], check=True)
    shutil.rmtree(clips_dir, ignore_errors=True)
    print(f"[cut-edl] DONE in {time.time()-t0:.1f}s -> {out_p} ({out_p.stat().st_size/1e6:.1f} MB)")


def parse_windows(s: str):
    wins = []
    for chunk in (s or "").split(","):
        chunk = chunk.strip()
        if ":" in chunk:
            a, b = chunk.split(":", 1)
            wins.append((float(a), float(b)))
    return wins


def cmd_overlay(args):
    check_disk_gb(args.output, min_gb=4.0)
    hw_in, enc_out = detect_encoder(bitrate="35M", intermediate=True)
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wins = parse_windows(args.matte_windows)

    base_out = out_p if not (args.mattes_dir and wins) else out_p.with_name(out_p.stem + "_base.mp4")
    cmd = [
        "ffmpeg", "-y", "-v", "error", *hw_in,
        "-ss", f"{args.start:.3f}", "-t", f"{args.duration + 0.3:.3f}", "-i", args.speaker_4k,
        "-c:v", "libvpx-vp9", "-i", args.alpha_webm,
        "-filter_complex", "[1:v]scale=3840:2160:flags=lanczos[ov];[0:v][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
        "-map", "[v]", *enc_out, "-r", str(args.fps), "-video_track_timescale", str(args.fps * 1000),
    ]
    if args.frames > 0:
        cmd += ["-frames:v", str(args.frames)]
    cmd += ["-an", str(base_out)]
    subprocess.run(cmd, check=True)

    if args.mattes_dir and wins:
        from PIL import Image, ImageFilter
        W, H, FPS = 3840, 2160, args.fps
        frame_bytes = W * H * 3
        mattes_dir = Path(args.mattes_dir)
        target_f = args.frames if args.frames > 0 else int(round(args.duration * FPS))

        p_raw = subprocess.Popen(["ffmpeg", "-v", "error", *hw_in, "-i", str(base_out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        p_spk = subprocess.Popen(["ffmpeg", "-v", "error", *hw_in, "-ss", f"{args.start:.3f}", "-i", args.speaker_4k, "-r", str(FPS), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        p_out = subprocess.Popen([
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            *enc_out, "-r", str(FPS), "-video_track_timescale", str(FPS * 1000), "-frames:v", str(target_f), "-pix_fmt", "yuv420p", "-an",
            str(out_p)
        ], stdin=subprocess.PIPE)

        idx, matted, cache = 0, 0, {}
        while idx < target_f:
            br = p_raw.stdout.read(frame_bytes)
            bs = p_spk.stdout.read(frame_bytes)
            if not br or len(br) < frame_bytes:
                break
            t = idx / FPS
            if any(a <= t <= b for a, b in wins) and bs and len(bs) == frame_bytes:
                m_idx = int(round((t - args.matte_offset) * 30.0)) + (1 if args.matte_offset > 0 else 0)
                mp = mattes_dir / f"f{m_idx:04d}.png"
                if mp.exists():
                    if m_idx not in cache:
                        m = Image.open(mp).convert("L").resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(2.0))
                        cache.clear()
                        cache[m_idx] = m
                    comp = Image.composite(Image.frombytes("RGB", (W, H), bs), Image.frombytes("RGB", (W, H), br), cache[m_idx])
                    p_out.stdin.write(comp.tobytes())
                    matted += 1
                else:
                    p_out.stdin.write(br)
            else:
                p_out.stdin.write(br)
            idx += 1
        p_raw.stdout.close(); p_spk.stdout.close(); p_out.stdin.close()
        p_raw.wait(); p_spk.wait(); p_out.wait()
        base_out.unlink(missing_ok=True)
        print(f"[overlay] DONE with 4K cutouts ({matted}/{idx} matted) -> {out_p}")
    else:
        print(f"[overlay] DONE -> {out_p} ({out_p.stat().st_size/1e6:.1f} MB)")


def cmd_finalize(args):
    check_disk_gb(args.output, min_gb=6.0)
    _, enc_out = detect_encoder(bitrate=args.bitrate, intermediate=False)
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    ctxt = out_p.with_suffix(".concat.txt")
    with open(ctxt, "w", encoding="utf-8") as f:
        for p in args.chapters:
            f.write(f"file '{ff_concat_escape(p)}'\n")

    print(f"[finalize] Writing single continuous H.264 High CFR 4K{args.fps} via {enc_out[1]} (zero QuickTime seam freezes)...")
    cmd = [
        "ffmpeg", "-y", "-v", "warning", "-fflags", "+genpts",
        "-f", "concat", "-safe", "0", "-i", str(ctxt),
        "-i", args.audio_source,
        "-map", "0:v:0", "-map", "1:a:0",
        *enc_out, "-r", str(args.fps), "-fps_mode", "cfr", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-shortest", "-movflags", "+faststart",
        str(out_p)
    ]
    subprocess.run(cmd, check=True)
    ctxt.unlink(missing_ok=True)
    print(f"[finalize] DONE -> {out_p} ({out_p.stat().st_size/1e9:.2f} GB)")


def main():
    ap = argparse.ArgumentParser(description="v3 Cross-Platform True 4K Composite Engine.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("cut-edl", help="Cut EDL directly from 4K master with exact -frames:v (0 ms drift).")
    p1.add_argument("--source", required=True, help="4K raw camera file (MOV/MP4).")
    p1.add_argument("--edl", required=True, help="Path to edl.json with 'clips': [{start, end}].")
    p1.add_argument("--output", required=True, help="Output native 4K MP4 path.")
    p1.add_argument("--fps", type=int, default=30)
    p1.add_argument("--target-frames", type=int, default=0, help="Exact total frame count matching audio (0=auto).")
    p1.add_argument("--workers", type=int, default=3)
    p1.add_argument("--min-disk-gb", type=float, default=8.0)
    p1.set_defaults(func=cmd_cut_edl)

    p2 = sub.add_parser("overlay", help="Composite transparent WebM alpha graphics onto native 4K speaker.")
    p2.add_argument("--speaker-4k", required=True, help="Native 4K rough-cut speaker MP4.")
    p2.add_argument("--alpha-webm", required=True, help="Transparent 2560x1440 WebM overlay rendered by HyperFrames.")
    p2.add_argument("--start", type=float, default=0.0, help="Start offset inside speaker-4k (seconds).")
    p2.add_argument("--duration", type=float, required=True, help="Chapter duration (seconds).")
    p2.add_argument("--fps", type=int, default=60)
    p2.add_argument("--frames", type=int, default=0, help="Exact target 60fps frame count (0=auto).")
    p2.add_argument("--mattes-dir", default="", help="Optional folder with f0000.png.. matte masks for 4K foreground cutouts.")
    p2.add_argument("--matte-windows", default="", help="Comma-separated 'start:end' cutout windows in chapter seconds.")
    p2.add_argument("--matte-offset", type=float, default=0.0, help="Optional start offset of 1-based matte numbering.")
    p2.add_argument("--output", required=True)
    p2.set_defaults(func=cmd_overlay)

    p3 = sub.add_parser("finalize", help="Concatenate 4K chapters + audio into ONE continuous H.264 High CFR master.")
    p3.add_argument("--chapters", nargs="+", required=True, help="Ordered list of 4K chapter MP4 files.")
    p3.add_argument("--audio-source", required=True, help="Master file containing final mixed 48 kHz AAC audio.")
    p3.add_argument("--fps", type=int, default=60)
    p3.add_argument("--bitrate", default="35M")
    p3.add_argument("--output", required=True)
    p3.set_defaults(func=cmd_finalize)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
