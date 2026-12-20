#!/usr/bin/env python3
"""
v3 Studio SFX Fetcher & Spectral Anti-SHHH Gate:
- Downloads curated, studio-recorded open-source SFX from GitHub:
  * wyzowl/sfx-kit (CC0, commercial-safe motion-graphics & foley WAVs)
  * romainsimon/uisfx (glass / studio / organic UI micro-interactions)
- Trims silence, converts to 48 kHz 16-bit stereo WAV, peak-normalizes to 0.62
- Runs automatic spectral audit: REJECTS any file with >5% energy above 2.5 kHz (zero annoying "SHHHH"!)
- Outputs clean sfx_catalog.json categorized by semantic intent (TRANS, POP, CLICK, PHOTO, DATA, WIN)
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
import wave
from pathlib import Path

WYZ = "https://raw.githubusercontent.com/wyzowl/sfx-kit/main/sounds"
UISFX = "https://raw.githubusercontent.com/romainsimon/uisfx/main/packages/uisfx/sounds"

CURATED_SOURCES = {
    # Silky transitions (warm lowpass <1.8 kHz -> 0% SHHH)
    "wz_whoosh_med":    ("TRANS", f"{WYZ}/whooshes/whoosh-medium-soft.wav",       "lowpass=f=1500"),
    "wz_whoosh_soft":   ("TRANS", f"{WYZ}/whooshes/whoosh-fast-soft.wav",         "lowpass=f=1600"),
    "wz_swipe_soft":    ("TRANS", f"{WYZ}/swipes/swipe-fast-soft.wav",            "lowpass=f=1800"),
    "wz_flip_quick":    ("TRANS", f"{WYZ}/appear-and-vanish/appear-flip-quick.wav","lowpass=f=2400"),
    # Clean organic pops & UI card opens
    "wz_pop_sm_in":     ("POP",   f"{WYZ}/pops/pop-small-in.wav",                 "lowpass=f=3600"),
    "wz_pop_md_in":     ("POP",   f"{WYZ}/pops/pop-medium-in.wav",                "lowpass=f=3600"),
    "wz_pop_sm_bub":    ("POP",   f"{WYZ}/pops/pop-small-bubble.wav",             "lowpass=f=3600"),
    "wz_pop_md_bub":    ("POP",   f"{WYZ}/pops/pop-medium-bubble.wav",            "lowpass=f=3600"),
    "ui_glass_open":    ("POP",   f"{UISFX}/glass/open.mp3",                      "lowpass=f=3800"),
    "ui_studio_open":   ("POP",   f"{UISFX}/studio/open.mp3",                     "lowpass=f=3600"),
    "ui_organic_open":  ("POP",   f"{UISFX}/organic/open.mp3",                    "lowpass=f=3400"),
    # Tactile clicks & card touches
    "wz_click_soft":    ("CLICK", f"{WYZ}/interface/click-button-soft.wav",       "lowpass=f=3200"),
    "wz_card_touch":    ("CLICK", f"{WYZ}/foley/foley-card-touch.wav",            "lowpass=f=2800"),
    "wz_glass_touch":   ("CLICK", f"{WYZ}/foley/foley-glass-touch.wav",           "lowpass=f=3200"),
    # Real photo/screenshot shutter
    "wz_shutter_light": ("PHOTO", f"{WYZ}/mechanical/mechanical-shutter-light.wav","lowpass=f=3000"),
    # Numbers, money & checkmarks
    "wz_money_tap":     ("DATA",  f"{WYZ}/money/money-card-tap.wav",              "lowpass=f=3200"),
    "wz_data_land":     ("DATA",  f"{WYZ}/data/data-number-land.wav",             "lowpass=f=3600"),
    "wz_boom_soft":     ("DATA",  f"{WYZ}/booms-and-bass/boom-hit-soft.wav",      "lowpass=f=1200"),
    "ui_glass_check":   ("WIN",   f"{UISFX}/glass/check.mp3",                     "lowpass=f=3800"),
    "ui_studio_check":  ("WIN",   f"{UISFX}/studio/check.mp3",                    "lowpass=f=3600"),
    "ui_organic_check": ("WIN",   f"{UISFX}/organic/check.mp3",                   "lowpass=f=3400"),
    "wz_sting_min":     ("WIN",   f"{WYZ}/logo-stings/sting-minimal-short.wav",   "lowpass=f=3600"),
}


def to_jsdelivr_mirror(url: str) -> str:
    """Convert raw.githubusercontent.com/<user>/<repo>/main/<path> to cdn.jsdelivr.net mirror."""
    prefix = "https://raw.githubusercontent.com/"
    if url.startswith(prefix):
        rest = url[len(prefix):].split("/", 3)
        if len(rest) == 4:
            user, repo, branch, path = rest
            return f"https://cdn.jsdelivr.net/gh/{user}/{repo}@{branch}/{path}"
    return ""


def download_with_mirror(url: str, dst: Path) -> str:
    urls = [url]
    mirror = to_jsdelivr_mirror(url)
    if mirror:
        urls.append(mirror)
    last_err = None
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            dst.write_bytes(urllib.request.urlopen(req, timeout=15).read())
            return u
        except Exception as e:
            last_err = e
    raise last_err


def spectral_audit(wav_path: Path):
    import numpy as np
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if len(arr) == 0:
        return 0.0, 0.0, 100.0
    if nch > 1:
        arr = arr.reshape(-1, nch).mean(axis=1)
    dur = len(arr) / sr
    spec = np.abs(np.fft.rfft(arr)) ** 2
    freqs = np.fft.rfftfreq(len(arr), 1.0 / sr)
    tot = float(spec.sum()) + 1e-12
    hi_pct = float(spec[freqs > 2500].sum() / tot * 100.0)
    centroid = float((freqs * spec).sum() / tot)
    return dur, centroid, hi_pct


def main():
    ap = argparse.ArgumentParser(description="Download real studio CC0 SFX from GitHub with automatic anti-SHHH spectral audit.")
    ap.add_argument("--out-dir", required=True, help="Output directory for clean 48 kHz WAV SFX.")
    ap.add_argument("--max-hiss-pct", type=float, default=5.0, help="Reject any sample with >X%% energy above 2.5 kHz (default: 5.0).")
    ap.add_argument("--peak", type=float, default=0.62, help="Normalized peak amplitude 0..1 (default: 0.62).")
    args = ap.parse_args()

    import numpy as np

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="v3_sfx_"))
    catalog = {"accepted": {}, "rejected": []}

    try:
        for name, (cat, url, af) in CURATED_SOURCES.items():
            ext = url.rsplit(".", 1)[-1]
            raw_p = tmp_dir / f"{name}.{ext}"
            dst_p = out_dir / f"{name}.wav"
            try:
                download_with_mirror(url, raw_p)
                full_af = (
                    "silenceremove=start_periods=1:start_duration=0.004:start_threshold=-45dB,"
                    "atrim=0:0.65,afade=t=in:st=0:d=0.004,afade=t=out:st=0.55:d=0.10,"
                    f"highpass=f=60,{af}"
                )
                subprocess.run([
                    "ffmpeg", "-y", "-v", "error", "-i", str(raw_p),
                    "-af", full_af, "-ar", "48000", "-ac", "2", str(dst_p)
                ], check=True)
                with wave.open(str(dst_p), "rb") as w:
                    params = w.getparams()
                    arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
                pk = float(np.max(np.abs(arr))) if len(arr) else 0.0
                if pk < 1e-4:
                    dst_p.unlink(missing_ok=True)
                    catalog["rejected"].append({"name": name, "reason": "empty"})
                    continue
                arr = arr * (args.peak / pk)
                with wave.open(str(dst_p), "wb") as w:
                    w.setparams(params)
                    w.writeframes((np.clip(arr, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())

                dur, cent, hi_pct = spectral_audit(dst_p)
                if hi_pct > args.max_hiss_pct:
                    dst_p.unlink(missing_ok=True)
                    catalog["rejected"].append({"name": name, "reason": f"hiss {hi_pct:.1f}% > {args.max_hiss_pct}%"})
                    print(f"  [REJECT SHHH] {name:18s} | hi(>2.5k)={hi_pct:4.1f}%")
                else:
                    catalog["accepted"][name] = {
                        "file": dst_p.name, "category": cat,
                        "duration_s": round(dur, 3), "centroid_hz": round(cent, 0), "hi_2500hz_pct": round(hi_pct, 2),
                    }
                    print(f"  [OK {cat:5s}] {name:18s} | dur={dur:.3f}s | cent={cent:5.0f} Hz | hi={hi_pct:4.1f}%")
            except Exception as e:
                catalog["rejected"].append({"name": name, "reason": str(e)})
                print(f"  [SKIP] {name}: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    cat_path = out_dir / "sfx_catalog.json"
    cat_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDONE: {len(catalog['accepted'])} clean studio SFX saved -> {out_dir} (catalog: {cat_path})")


if __name__ == "__main__":
    main()
