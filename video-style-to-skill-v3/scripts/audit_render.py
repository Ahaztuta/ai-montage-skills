#!/usr/bin/env python3
"""
v3 Automated Pre-Delivery Render Audit Gate:
1. Decode Integrity Check : runs `ffmpeg -v warning -i <video> -f null -` (catches invalid NALU / bad DTS / frozen seams)
2. Photo <-> Caption Audit: scans all chapter index.html files for non-bg <img> tags, detects duplicate image hashes,
                            and generates a visual contact sheet (`audit_photos_sheet.jpg`)
3. 1-fps Regression Diff  : compares every second of <video> against an approved <--ref-preview> MP4 and saves
                            side-by-side anomalies (`audit_diff_sheet.jpg`) to catch missing videos or hidden layers
4. 1:1 4K Sharpness Crops : extracts full-resolution 1:1 face/text crops at <--crops> timestamps (`audit_4k_crops_1to1.jpg`)
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path


def check_decode_integrity(video_path: str) -> dict:
    print("1/4 Running full stream decode integrity check (ffmpeg -v warning -f null)...", flush=True)
    res = subprocess.run(
        ["ffmpeg", "-v", "warning", "-i", video_path, "-f", "null", "-"],
        capture_output=True, text=True
    )
    lines = [ln.strip() for ln in (res.stderr or "").splitlines() if ln.strip()]
    bad = [
        ln for ln in lines
        if any(k in ln.lower() for k in ("invalid", "non monotonically", "error", "corrupt", "undecodable", "missing"))
    ]
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,duration,sample_rate",
        "-of", "json", video_path
    ]).decode())
    streams = probe.get("streams", [])
    v_dur = next((float(s["duration"]) for s in streams if s.get("codec_type") == "video" and "duration" in s), 0.0)
    a_dur = next((float(s["duration"]) for s in streams if s.get("codec_type") == "audio" and "duration" in s), 0.0)
    drift_ms = round(abs(v_dur - a_dur) * 1000.0, 1) if (v_dur and a_dur) else 0.0
    print(f"    Decode warnings={len(bad)} | av_drift={drift_ms} ms | rc={res.returncode}")
    return {"returncode": res.returncode, "decode_warnings": len(bad), "sample_warnings": bad[:10], "av_drift_ms": drift_ms}


def audit_photos(chapters_dir: str, out_dir: Path) -> dict:
    from PIL import Image, ImageDraw
    print("2/4 Auditing all non-background <img> assets <-> captions...", flush=True)
    root = Path(chapters_dir)
    html_files = sorted(root.rglob("index.html"))
    records = []
    hashes = defaultdict(list)

    for html_p in html_files:
        if any(skip in html_p.parts for skip in ("_tmp", "node_modules", ".hyperframes")):
            continue
        html = html_p.read_text(encoding="utf-8", errors="ignore")
        ch_name = html_p.parent.name
        for m in re.finditer(r'<img\b([^>]+)>', html):
            attrs = m.group(1)
            if "blur-bg" in attrs or "assets/bg/" in attrs:
                continue
            sm = re.search(r'src="([^"]+)"', attrs)
            if not sm:
                continue
            src = sm.group(1)
            if "${" in src:
                continue
            fp = (html_p.parent / src).resolve()
            ctx = re.sub(r'<[^>]+>', ' ', html[max(0, m.start() - 350):min(len(html), m.end() + 200)])
            ctx = re.sub(r'\s+', ' ', ctx).strip()[:100]
            h = hashlib.md5(fp.read_bytes()).hexdigest()[:10] if fp.exists() else "MISSING"
            hashes[h].append(f"{ch_name}/{src}")
            records.append((ch_name, src, fp, h, ctx))

    dups = {h: paths for h, paths in hashes.items() if h != "MISSING" and len(paths) > 1}
    missing = [f"{c}/{s}" for c, s, fp, _, _ in records if not fp.exists()]

    if records:
        cols = 4
        rows = (len(records) + cols - 1) // cols
        tw, th = 360, 220
        sh = Image.new("RGB", (cols * tw, rows * th), (18, 20, 26))
        dr = ImageDraw.Draw(sh)
        for idx, (ch, src, fp, h, ctx) in enumerate(records):
            r, c = divmod(idx, cols)
            x, y = c * tw, r * th
            if fp.exists():
                im = Image.open(fp).convert("RGB")
                im.thumbnail((tw - 8, th - 32), Image.LANCZOS)
                sh.paste(im, (x + (tw - im.width) // 2, y + 28 + (th - 32 - im.height) // 2))
            dr.rectangle([x, y, x + tw, y + 26], fill=(0, 0, 0))
            col_txt = (255, 110, 110) if (h in dups or not fp.exists()) else (120, 255, 180)
            dr.text((x + 6, y + 6), f"[{idx+1:02d}] {ch} | {Path(src).name}", fill=col_txt)
        sh.save(out_dir / "audit_photos_sheet.jpg", quality=88)

    print(f"    Images audited={len(records)} | missing={len(missing)} | duplicate_groups={len(dups)}")
    return {"total_images": len(records), "missing": missing, "duplicate_groups": dups}


def diff_vs_preview(video_path: str, ref_path: str, out_dir: Path, threshold: float) -> dict:
    import numpy as np
    from PIL import Image, ImageDraw
    print("3/4 Running full 1-fps visual regression diff vs approved preview...", flush=True)

    def grab_1fps(p):
        raw = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", p,
            "-vf", "fps=1,scale=160:90", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
        ])
        n = len(raw) // (160 * 90 * 3)
        return np.frombuffer(raw[:n * 160 * 90 * 3], dtype=np.uint8).reshape(n, 90, 160, 3).astype(np.float32)

    a, b = grab_1fps(ref_path), grab_1fps(video_path)
    n = min(len(a), len(b))
    diffs = np.mean(np.abs(a[:n] - b[:n]), axis=(1, 2, 3))
    bad = [(t, round(float(diffs[t]), 1)) for t in range(n) if diffs[t] > threshold]

    if bad:
        reps = []
        for t, d in bad:
            if not reps or t - reps[-1][0] >= 3:
                reps.append((t, d))
        reps = reps[:16]
        tw, th = 320, 180
        sh = Image.new("RGB", (tw * 4, th * ((len(reps) + 1) // 2)), (12, 12, 16))
        dr = ImageDraw.Draw(sh)
        for i, (t, d) in enumerate(reps):
            row, col = i // 2, (i % 2) * 2
            sh.paste(Image.fromarray(a[t].astype(np.uint8)).resize((tw, th), Image.NEAREST), (col * tw, row * th))
            sh.paste(Image.fromarray(b[t].astype(np.uint8)).resize((tw, th), Image.NEAREST), ((col + 1) * tw, row * th))
            mm, ss = divmod(t, 60)
            dr.rectangle([col * tw + 2, row * th + 2, col * tw + 110, row * th + 22], fill=(0, 0, 0))
            dr.text((col * tw + 6, row * th + 6), f"{mm:02d}:{ss:02d} REF", fill=(120, 255, 180))
            dr.rectangle([(col + 1) * tw + 2, row * th + 2, (col + 1) * tw + 150, row * th + 22], fill=(0, 0, 0))
            dr.text(((col + 1) * tw + 6, row * th + 6), f"{mm:02d}:{ss:02d} NEW d={d:.0f}", fill=(255, 110, 110))
        sh.save(out_dir / "audit_diff_sheet.jpg", quality=90)

    print(f"    Compared {n}s | anomalies(>{threshold})={len(bad)}")
    return {"seconds_compared": n, "anomalies_count": len(bad), "anomalies": bad[:40]}


def build_4k_crops(video_path: str, crops_str: str, out_dir: Path) -> None:
    from PIL import Image, ImageDraw
    ts_list = [float(x.strip()) for x in crops_str.split(",") if x.strip()]
    if not ts_list:
        return
    print(f"4/4 Extracting {len(ts_list)} full-res 1:1 sharpness crops...", flush=True)
    cols = 2
    rows = (len(ts_list) + cols - 1) // cols
    cw, ch = 960, 680
    sh = Image.new("RGB", (cols * cw, rows * (ch + 36)), (14, 14, 18))
    dr = ImageDraw.Draw(sh)
    for i, ts in enumerate(ts_list):
        b = subprocess.check_output([
            "ffmpeg", "-v", "error", "-ss", f"{ts:.2f}", "-i", video_path,
            "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"
        ])
        im = Image.open(io.BytesIO(b)).convert("RGB")
        w, h = im.size
        cx, cy = w // 2, int(h * 0.44)
        x0, y0 = max(0, cx - cw // 2), max(0, cy - ch // 2)
        crop = im.crop((x0, y0, min(w, x0 + cw), min(h, y0 + ch)))
        r, c = divmod(i, cols)
        x, y = c * cw, r * (ch + 36)
        sh.paste(crop, (x, y + 36))
        mm, ss = divmod(ts, 60)
        dr.text((x + 12, y + 10), f"{int(mm):02d}:{ss:04.1f} 1:1 crop ({w}x{h})", fill=(120, 255, 180))
    sh.save(out_dir / "audit_4k_crops_1to1.jpg", quality=95)


def main():
    ap = argparse.ArgumentParser(description="v3 Automated Pre-Delivery Render Audit Gate.")
    ap.add_argument("--video", required=True, help="Final rendered MP4 to audit.")
    ap.add_argument("--out-dir", required=True, help="Directory to write audit_report.json and visual sheets.")
    ap.add_argument("--chapters-dir", default="", help="Optional root folder containing chapter index.html files for photo audit.")
    ap.add_argument("--ref-preview", default="", help="Optional approved 720p preview MP4 for 1-fps visual diff.")
    ap.add_argument("--diff-threshold", type=float, default=22.0, help="Mean RGB diff threshold for 1-fps anomaly flagging.")
    ap.add_argument("--crops", default="5,65,180,310", help="Comma-separated seconds for 1:1 full-res sharpness crops.")
    ap.add_argument("--strict", action="store_true", help="Exit with code 1 if decode warnings > 0 or missing images > 0.")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"video": os.path.abspath(args.video)}

    report["decode"] = check_decode_integrity(args.video)
    if args.chapters_dir:
        report["photos"] = audit_photos(args.chapters_dir, out_dir)
    if args.ref_preview:
        report["diff"] = diff_vs_preview(args.video, args.ref_preview, out_dir, args.diff_threshold)
    if args.crops:
        build_4k_crops(args.video, args.crops, out_dir)

    passed = (
        report["decode"]["returncode"] == 0
        and report["decode"]["decode_warnings"] == 0
        and report["decode"]["av_drift_ms"] <= 60.0
        and len(report.get("photos", {}).get("missing", [])) == 0
    )
    report["status"] = "PASS" if passed else "FAIL"
    rep_p = out_dir / "audit_report.json"
    rep_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nAUDIT STATUS: {report['status']} -> {rep_p}")
    if args.strict and not passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
