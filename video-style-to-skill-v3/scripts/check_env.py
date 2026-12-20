#!/usr/bin/env python3
"""
v3 Environment & Resource Pre-Flight Checker (macOS / Windows / Linux):
Verifies Python, Pillow, numpy, ffmpeg, ffprobe, node, npx, yt-dlp, hardware GPU encoder, and free disk space.
"""
import argparse
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def check_cmd(name: str, ver_flag: str = "--version") -> dict:
    p = shutil.which(name)
    if not p:
        return {"ok": False, "path": None, "version": None}
    try:
        res = subprocess.run([p, ver_flag], capture_output=True, text=True, timeout=8)
        first = (res.stdout or res.stderr or "").splitlines()
        return {"ok": True, "path": p, "version": first[0].strip()[:80] if first else "ok"}
    except Exception as e:
        return {"ok": True, "path": p, "version": str(e)}


def check_py_mod(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def detect_gpu_encoder() -> str:
    if not shutil.which("ffmpeg"):
        return "none"
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout or ""
    if "h264_videotoolbox" in enc:
        return "h264_videotoolbox (Apple Silicon / macOS GPU)"
    if "h264_nvenc" in enc:
        return "h264_nvenc (NVIDIA GPU)"
    return "libx264 (CPU fallback)"


def main():
    ap = argparse.ArgumentParser(description="Check environment readiness for video-style-to-skill-v3.")
    ap.add_argument("--work-dir", default=".", help="Directory whose disk free space to check.")
    ap.add_argument("--json", action="store_true", help="Output JSON report.")
    args = ap.parse_args()

    wd = Path(args.work_dir).resolve()
    while not wd.exists() and wd.parent != wd:
        wd = wd.parent
    free_gb = round(shutil.disk_usage(wd).free / (1024 ** 3), 1)

    report = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "free_disk_gb": free_gb,
        "disk_ready_for_4k": free_gb >= 10.0,
        "gpu_encoder": detect_gpu_encoder(),
        "tools": {
            "ffmpeg": check_cmd("ffmpeg", "-version"),
            "ffprobe": check_cmd("ffprobe", "-version"),
            "node": check_cmd("node", "--version"),
            "npx": check_cmd("npx", "--version"),
            "yt-dlp": check_cmd("yt-dlp", "--version"),
        },
        "python_packages": {
            "Pillow": check_py_mod("PIL"),
            "numpy": check_py_mod("numpy"),
        },
    }

    req_ok = (
        report["tools"]["ffmpeg"]["ok"]
        and report["tools"]["ffprobe"]["ok"]
        and report["tools"]["node"]["ok"]
        and report["tools"]["npx"]["ok"]
        and report["python_packages"]["Pillow"]
        and report["python_packages"]["numpy"]
    )
    report["ready"] = req_ok

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"OS         : {report['os']}")
        print(f"Python     : {report['python']}")
        print(f"GPU Encoder: {report['gpu_encoder']}")
        print(f"Free Disk  : {free_gb} GB ({'OK for 4K' if free_gb >= 10 else 'LOW for 4K — free up 10+ GB'})")
        print("\nTools:")
        for k, v in report["tools"].items():
            opt = " (optional, for --url)" if k == "yt-dlp" else ""
            mark = "OK  " if v["ok"] else ("OPT " if k == "yt-dlp" else "MISS")
            print(f"  [{mark}] {k:8s}: {v['version'] or 'not found'}{opt}")
        print("\nPython packages:")
        for k, ok in report["python_packages"].items():
            print(f"  [{'OK  ' if ok else 'MISS'}] {k}")
        print(f"\nSTATUS: {'READY' if req_ok else 'MISSING REQUIRED TOOLS (install above before running)'}")

    if not req_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
