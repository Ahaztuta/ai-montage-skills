#!/usr/bin/env python3
"""
Unified post-install environment check for ai-montage-skills (narezka + video-style-to-skill-v3).
Cross-platform: macOS / Windows / Linux.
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
        return {"ok": False, "version": None}
    try:
        res = subprocess.run([p, ver_flag], capture_output=True, text=True, timeout=8)
        lines = (res.stdout or res.stderr or "").splitlines()
        return {"ok": True, "version": lines[0].strip()[:80] if lines else "ok"}
    except Exception as e:
        return {"ok": True, "version": str(e)}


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
    return "libx264 (CPU)"


def main():
    ap = argparse.ArgumentParser(description="Verify environment for ai-montage-skills.")
    ap.add_argument("--work-dir", default=".", help="Directory whose free disk space to check.")
    ap.add_argument("--json", action="store_true", help="Output JSON.")
    args = ap.parse_args()

    wd = Path(args.work_dir).resolve()
    while not wd.exists() and wd.parent != wd:
        wd = wd.parent
    free_gb = round(shutil.disk_usage(wd).free / (1024 ** 3), 1)

    report = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "gpu_encoder": detect_gpu_encoder(),
        "free_disk_gb": free_gb,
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
            "faster_whisper": check_py_mod("faster_whisper"),
        },
    }

    core_ok = (
        report["tools"]["ffmpeg"]["ok"]
        and report["tools"]["ffprobe"]["ok"]
        and report["tools"]["node"]["ok"]
        and report["tools"]["npx"]["ok"]
        and report["python_packages"]["Pillow"]
        and report["python_packages"]["numpy"]
    )
    report["ready"] = core_ok

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print(f"OS         : {report['os']}")
    print(f"Python     : {report['python']}")
    print(f"GPU Encoder: {report['gpu_encoder']}")
    print(f"Free Disk  : {free_gb} GB ({'OK for 4K' if free_gb >= 10 else 'рекомендуется 10+ ГБ для 4K'})")
    print("\nTools:")
    for k, v in report["tools"].items():
        opt = " (опционально, для YouTube --url)" if k == "yt-dlp" else ""
        mark = "OK  " if v["ok"] else ("OPT " if k == "yt-dlp" else "MISS")
        print(f"  [{mark}] {k:8s}: {v['version'] or 'не найден'}{opt}")
    print("\nPython packages:")
    for k, ok in report["python_packages"].items():
        opt = " (нужен для скилла narezka: pip install faster-whisper)" if k == "faster_whisper" and not ok else ""
        mark = "OK  " if ok else ("OPT " if k == "faster_whisper" else "MISS")
        print(f"  [{mark}] {k}{opt}")

    print(f"\nSTATUS: {'READY' if core_ok else 'MISSING_DEPS'}")
    if not core_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
