#!/usr/bin/env python3
"""
v3 Hybrid Reference Extractor:
- Accepts local --input MP4/MOV OR YouTube --url (auto-downloads first N seconds in 1080p via yt-dlp)
- Extracts 1-fps contact sheets (5x10), scene cuts, 90s ear-review MP3 chunks
- Automatically analyzes frame luminance & top-5 dominant HEX colors -> palette_report.json (LIGHT / DARK / MIXED)
- Supports custom --strip-fps (5, 10, 15, 30) for high-speed motion graphics & 60fps transition analysis
"""
import argparse
import json
import math
import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path


def run(cmd):
    subprocess.run(cmd, check=True)


def download_youtube_slice(url: str, out_mp4: str, duration: int) -> str:
    if shutil.which("yt-dlp") is None:
        raise SystemExit("Error: --url requires 'yt-dlp' in PATH (install via: pip install yt-dlp or brew install yt-dlp).")
    mm, ss = divmod(duration, 60)
    section = f"*00:00-{mm:02d}:{ss:02d}"
    print(f"Downloading reference slice ({section}) from YouTube via yt-dlp...")
    run([
        "yt-dlp",
        "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
        "--download-sections", section,
        "--force-keyframes-at-cuts",
        "--merge-output-format", "mp4",
        "-o", out_mp4,
        url,
    ])
    return out_mp4


def analyze_palette(sheets_dir: str, out_json: str) -> None:
    try:
        from PIL import Image
    except ImportError:
        print("  [WARN] Pillow not installed; skipping palette_report.json.")
        return

    imgs = sorted(Path(sheets_dir).glob("sheet_*.jpg"))
    if not imgs:
        return

    lum_samples = []
    buckets = Counter()
    for p in imgs:
        im = Image.open(p).convert("RGB").resize((200, 112), Image.BILINEAR)
        px = list(im.getdata())
        for r, g, b in px:
            # Skip yellow/black timestamp boxes near pure black/yellow extremes lightly
            lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
            lum_samples.append(lum)
            # Quantize to 16-step palette buckets for clean dominant HEX clustering
            qr, qg, qb = (r // 16) * 16 + 8, (g // 16) * 16 + 8, (b // 16) * 16 + 8
            buckets[(min(255, qr), min(255, qg), min(255, qb))] += 1

    avg_lum = sum(lum_samples) / max(1, len(lum_samples))
    light_ratio = sum(1 for x in lum_samples if x >= 155) / max(1, len(lum_samples))
    dark_ratio = sum(1 for x in lum_samples if x <= 75) / max(1, len(lum_samples))

    if avg_lum >= 145 or light_ratio >= 0.48:
        tone = "LIGHT"
        warning = "Референс СВЕТЛЫЙ — запрещено переводить слайды и карточки в чёрный/тёмный фон без согласования!"
    elif avg_lum <= 95 or dark_ratio >= 0.52:
        tone = "DARK"
        warning = "Референс ТЁМНЫЙ — переводи белые скриншоты в dark-mode, избегай слепящих белых фонов."
    else:
        tone = "MIXED"
        warning = "Референс СМЕШАННЫЙ (живая комната + графика) — проверь яркость графических слайдов по полноразмерным keyframes."

    top_hex = [
        {"hex": f"#{r:02X}{g:02X}{b:02X}", "share_pct": round(cnt * 100.0 / len(lum_samples), 1)}
        for (r, g, b), cnt in buckets.most_common(6)
    ]
    report = {
        "tone": tone,
        "avg_luminance_0_255": round(avg_lum, 1),
        "light_pixels_pct": round(light_ratio * 100.0, 1),
        "dark_pixels_pct": round(dark_ratio * 100.0, 1),
        "top_colors": top_hex,
        "guidance": warning,
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"    Palette report: tone={tone} avg_lum={avg_lum:.1f} top={[c['hex'] for c in top_hex[:4]]} -> {out_json}")


def build_tiled_sheets_pillow(video_path: str, start: float, dur: float, fps: int, cols: int, rows: int, out_pattern: str, time_mode: str = "mmss") -> None:
    """Fallback sheet builder using Pillow (works even on minimal Windows FFmpeg builds without fontconfig/drawtext)."""
    import io
    from PIL import Image, ImageDraw
    tw, th = 320, 180
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", video_path,
        "-vf", f"fps={fps},scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
    ])
    fb = tw * th * 3
    n = len(raw) // fb
    per_page = cols * rows
    pages = max(1, math.ceil(n / per_page))
    for p_idx in range(pages):
        sh = Image.new("RGB", (cols * tw, rows * th), (12, 12, 16))
        dr = ImageDraw.Draw(sh)
        for k in range(per_page):
            idx = p_idx * per_page + k
            if idx >= n:
                break
            im = Image.frombytes("RGB", (tw, th), raw[idx * fb:(idx + 1) * fb])
            r, c = divmod(k, cols)
            x, y = c * tw, r * th
            sh.paste(im, (x, y))
            t_cur = start + (idx / float(fps))
            lbl = f"{int(t_cur)//60:02d}:{int(t_cur)%60:02d}" if time_mode == "mmss" else f"{t_cur:.2f}s"
            dr.rectangle([x + 4, y + 4, x + 76, y + 24], fill=(0, 0, 0))
            dr.text((x + 8, y + 8), lbl, fill=(255, 230, 80))
        out_p = out_pattern % (p_idx + 1) if "%02d" in out_pattern else out_pattern
        sh.save(out_p, quality=88)


def main():
    ap = argparse.ArgumentParser(description="v3 Hybrid frame-by-frame, palette & audio extractor for video style reverse-engineering.")
    ap.add_argument("--input", default="", help="Path to local reference video (MP4/MOV).")
    ap.add_argument("--url", default="", help="Optional YouTube URL (downloads first --duration seconds via yt-dlp).")
    ap.add_argument("--out-dir", required=True, help="Output directory for sheets, palette, audio, keyframes, strips.")
    ap.add_argument("--duration", type=int, default=300, help="Seconds from start to analyze (default: 300 = 5 min).")
    ap.add_argument("--keyframes", default="", help="Optional comma-separated timestamps in seconds, e.g. '4.5,21.0,59.3'.")
    ap.add_argument("--strips", default="", help="Optional comma-separated 'start:dur' pairs for motion strips, e.g. '16.5:2.0,108.0:2.0'.")
    ap.add_argument("--strip-fps", type=int, default=5, choices=[5, 10, 15, 30], help="FPS for --strips (default: 5; use 15 or 30 for rapid cuts).")
    args = ap.parse_args()

    if not args.input and not args.url:
        raise SystemExit("Provide either --input <video.mp4> or --url <youtube_url>.")

    os.makedirs(args.out_dir, exist_ok=True)
    video_path = args.input
    if args.url and not video_path:
        video_path = os.path.join(args.out_dir, "reference_source.mp4")
        if not os.path.exists(video_path):
            download_youtube_slice(args.url, video_path, args.duration)

    do_base = not args.keyframes and not args.strips

    if do_base:
        sheets_dir = os.path.join(args.out_dir, "sheets")
        audio_dir = os.path.join(args.out_dir, "audio")
        os.makedirs(sheets_dir, exist_ok=True)
        os.makedirs(audio_dir, exist_ok=True)

        print(f"1/4 Extracting 1-fps contact sheets (0..{args.duration}s)...")
        sheet_pat = os.path.join(sheets_dir, "sheet_%02d.jpg")
        try:
            run([
                "ffmpeg", "-y", "-v", "error", "-ss", "0", "-t", str(args.duration), "-i", video_path,
                "-vf", "fps=1,scale=320:180,drawtext=text='%{pts\\:gmtime\\:0\\:%M\\\\\\:%S}':x=6:y=6:fontsize=16:fontcolor=yellow:box=1:boxcolor=black@0.75,tile=5x10",
                "-q:v", "3", sheet_pat
            ])
        except subprocess.CalledProcessError:
            print("    [INFO] FFmpeg drawtext unavailable, using cross-platform Pillow fallback...")
            build_tiled_sheets_pillow(video_path, 0.0, float(args.duration), 1, 5, 10, sheet_pat, "mmss")

        print("2/4 Analyzing color palette & luminance tone...")
        analyze_palette(sheets_dir, os.path.join(args.out_dir, "palette_report.json"))

        print("3/4 Detecting scene cuts...")
        p = subprocess.run([
            "ffmpeg", "-v", "info", "-ss", "0", "-t", str(args.duration), "-i", video_path,
            "-vf", "select='gt(scene,0.12)',showinfo", "-f", "null", "-"
        ], capture_output=True, text=True)
        cuts = []
        for line in p.stderr.splitlines():
            if "pts_time:" in line:
                cuts.append(line.split("pts_time:")[1].split()[0])
        cuts_path = os.path.join(args.out_dir, "scene_cuts.txt")
        with open(cuts_path, "w", encoding="utf-8") as f:
            f.write("\n".join(cuts) + ("\n" if cuts else ""))
        print(f"    Found {len(cuts)} scene cuts -> {cuts_path}")

        print("4/4 Extracting 90-second MP3 chunks for ear-review...")
        for idx, start in enumerate(range(0, args.duration, 90), 1):
            dur = min(90, args.duration - start)
            out_mp3 = os.path.join(audio_dir, f"chunk_{idx:02d}_{start}_{start+dur}s.mp3")
            run([
                "ffmpeg", "-y", "-v", "error", "-ss", str(start), "-t", str(dur), "-i", video_path,
                "-vn", "-ac", "1", "-ar", "22050", "-b:a", "64k", out_mp3
            ])
        print(f"DONE base extraction -> {args.out_dir}")

    if args.keyframes:
        kf_dir = os.path.join(args.out_dir, "keyframes")
        os.makedirs(kf_dir, exist_ok=True)
        for i, ts in enumerate([x.strip() for x in args.keyframes.split(",") if x.strip()], 1):
            out_img = os.path.join(kf_dir, f"kf_{i:02d}_{ts}s.jpg")
            run(["ffmpeg", "-y", "-v", "error", "-ss", ts, "-i", video_path, "-frames:v", "1", "-q:v", "2", out_img])
            print(f"  Keyframe -> {out_img}")

    if args.strips:
        st_dir = os.path.join(args.out_dir, "strips")
        os.makedirs(st_dir, exist_ok=True)
        for i, pair in enumerate([x.strip() for x in args.strips.split(",") if x.strip()], 1):
            s, d = pair.split(":")
            n_frames = max(1, int(math.ceil(float(d) * args.strip_fps)))
            cols = 5
            rows = max(1, int(math.ceil(n_frames / cols)))
            out_img = os.path.join(st_dir, f"strip_{i:02d}_{s}s_{args.strip_fps}fps.jpg")
            try:
                run([
                    "ffmpeg", "-y", "-v", "error", "-ss", s, "-t", d, "-i", video_path,
                    "-vf", f"fps={args.strip_fps},scale=320:180,drawtext=text='%{{pts\\:flt}}':x=4:y=4:fontsize=14:fontcolor=yellow:box=1:boxcolor=black@0.7,tile={cols}x{rows}",
                    "-q:v", "3", out_img
                ])
            except subprocess.CalledProcessError:
                build_tiled_sheets_pillow(video_path, float(s), float(d), args.strip_fps, cols, rows, out_img, "flt")
            print(f"  {args.strip_fps}-fps strip ({cols}x{rows}) -> {out_img}")


if __name__ == "__main__":
    main()
