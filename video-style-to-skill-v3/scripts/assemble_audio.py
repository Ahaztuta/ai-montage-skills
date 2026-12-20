#!/usr/bin/env python3
"""
v3 Audio + Video Assembler (0 ms drift, multi-track BGM + voice-pocket EQ, zero QuickTime splice freezes):
- Fast numpy/FFmpeg mixing (no slow pure-Python sample loops)
- Supports single --bgm OR multi-track --bgm-plan <json> with automatic voice-pocket EQ (-4.5 dB @ 1100 Hz)
- Cross-platform H.264 High CFR re-encode (--reencode-cfr, auto-detects h264_videotoolbox / h264_nvenc / libx264)
  so QuickTime/YouTube NEVER freeze on chapter seams
- Built-in ResourceGuard free disk-space check
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path

AUDIO_RE = re.compile(
    r'<audio\s+id="(sfx_[^"]+)"[^>]*src="assets/audio/([^"]+)"[^>]*data-start="([^"]+)"[^>]*data-volume="([^"]+)"'
)


def ff_concat_escape(path: str) -> str:
    """Escape path safely for FFmpeg concat demuxer on macOS, Linux, and Windows."""
    return str(Path(path).resolve()).replace("\\", "/").replace("'", "'\\''")


def check_disk_gb(path: str, min_gb: float = 3.0) -> None:
    target = Path(path).resolve()
    while not target.exists() and target.parent != target:
        target = target.parent
    free_gb = shutil.disk_usage(target).free / (1024 ** 3)
    if free_gb < min_gb:
        raise SystemExit(f"[ResourceGuard] Low disk space: {free_gb:.1f} GB free (< {min_gb:.1f} GB required).")


def detect_h264_encoder(bitrate: str = "24M") -> list:
    res = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    enc = res.stdout or ""
    if "h264_videotoolbox" in enc:
        return ["-c:v", "h264_videotoolbox", "-b:v", bitrate, "-profile:v", "high", "-level:v", "5.2"]
    if "h264_nvenc" in enc:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17", "-b:v", bitrate, "-profile:v", "high"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-profile:v", "high", "-level:v", "5.2"]


def mute_expr(mutes: list, fade: float = 0.22) -> str:
    if not mutes:
        return ""
    expr = "1"
    for a, b in reversed(mutes):
        t0, t1, t2, t3 = max(0.0, a - fade), a, b, b + fade
        expr = (
            f"if(between(t,{t0:.3f},{t1:.3f}),1-(t-{t0:.3f})/{fade:.3f},"
            f"if(between(t,{t1:.3f},{t2:.3f}),0,"
            f"if(between(t,{t2:.3f},{t3:.3f}),(t-{t2:.3f})/{fade:.3f},{expr})))"
        )
    return f"volume='{expr}':eval=frame,"


def mix_sfx_onto_voice(voice_wav: str, sfx_cues: list, out_wav: str) -> None:
    import numpy as np

    def rd_wav(p: str):
        with wave.open(p, "rb") as w:
            ch = w.getnchannels()
            arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        return arr.reshape(-1, ch)[:, :2] if ch > 1 else np.stack([arr, arr], axis=1)

    sr = 48000
    mix = rd_wav(voice_wav)
    n_total = len(mix)
    cache = {}
    mixed = 0
    for t_sec, sfx_path, vol in sfx_cues:
        if not os.path.exists(sfx_path):
            print(f"  [WARN] Missing SFX: {sfx_path}")
            continue
        if sfx_path not in cache:
            cache[sfx_path] = rd_wav(sfx_path)
        s = cache[sfx_path] * vol
        i0 = int(round(t_sec * sr))
        if 0 <= i0 < n_total:
            n = min(len(s), n_total - i0)
            mix[i0:i0 + n] += s[:n]
            mixed += 1

    peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
    if peak > 0.94:
        mix *= 0.94 / peak
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())
    print(f"    Mixed {mixed} SFX cues into 48 kHz voice stem (peak={peak:.3f}).", flush=True)


def parse_mutes_str(s: str) -> list:
    out = []
    for chunk in (s or "").split(","):
        chunk = chunk.strip()
        if "-" in chunk:
            a, b = chunk.split("-", 1)
            out.append([float(a), float(b)])
    return out


def main():
    ap = argparse.ArgumentParser(description="v3 Fast 48kHz Audio & Continuous CFR Video Assembler (0 ms drift).")
    ap.add_argument("--master-video", required=True, help="Original master talking-head video (clean voice source).")
    ap.add_argument("--sfx-dir", required=True, help="Directory with studio 48 kHz WAV SFX.")
    ap.add_argument("--bgm", default=None, help="Single optional BGM track (MP3/WAV) looped softly with voice-pocket EQ.")
    ap.add_argument("--bgm-vol", type=float, default=0.062, help="Single BGM volume (~0.06 = -22..-24 dB under voice).")
    ap.add_argument("--bgm-mutes", default="", help="Comma-separated mute intervals for single --bgm, e.g. '49.0-51.0,315.3-318.9'.")
    ap.add_argument("--bgm-plan", default=None, help="Optional JSON file with multi-track BGM segments list.")
    ap.add_argument("--parts", nargs="+", required=True, help="Specs: '<project_dir>:<rendered_mp4>:<offset_seconds>'.")
    ap.add_argument("--fps", type=int, default=60, help="Target output CFR fps when --reencode-cfr is enabled (default: 60).")
    ap.add_argument("--bitrate", default="28M", help="Target video bitrate when --reencode-cfr is enabled (default: 28M).")
    ap.add_argument("--copy-video", action="store_true", help="Stream-copy video instead of continuous CFR re-encode (only safe for 1 part!).")
    ap.add_argument("--output", required=True, help="Final output MP4 path.")
    args = ap.parse_args()

    check_disk_gb(args.output, min_gb=3.0)
    out_dir = os.path.dirname(os.path.abspath(args.output))
    os.makedirs(out_dir, exist_ok=True)

    tmp_voice = os.path.join(out_dir, "_tmp_voice_48k.wav")
    tmp_vsfx = os.path.join(out_dir, "_tmp_voice_sfx_48k.wav")
    tmp_concat = os.path.join(out_dir, "_tmp_concat.txt")

    parsed = []
    for spec in args.parts:
        proj_dir, mp4_path, off_str = spec.split(":")
        parsed.append((os.path.abspath(proj_dir), os.path.abspath(mp4_path), float(off_str)))

    print("1/4 Extracting normalized 48 kHz stereo voice from master...", flush=True)
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", args.master_video,
        "-vn", "-ar", "48000", "-ac", "2",
        "-af", "highpass=f=75,loudnorm=I=-14:TP=-1.5:LRA=11",
        tmp_voice
    ], check=True)

    print("2/4 Collecting & mixing studio SFX cues...", flush=True)
    cues = []
    for proj_dir, _, offset in parsed:
        html_p = os.path.join(proj_dir, "index.html")
        if not os.path.exists(html_p):
            continue
        html = open(html_p, "r", encoding="utf-8", errors="ignore").read()
        for m in AUDIO_RE.finditer(html):
            _, fname, st_s, vol_s = m.group(1), m.group(2), float(m.group(3)), float(m.group(4))
            p = os.path.join(proj_dir, "assets", "audio", fname)
            if not os.path.exists(p):
                p = os.path.join(args.sfx_dir, fname)
            cues.append((offset + st_s, p, vol_s))
    mix_sfx_onto_voice(tmp_voice, sorted(cues, key=lambda x: x[0]), tmp_vsfx)

    with open(tmp_concat, "w", encoding="utf-8") as f:
        for _, mp4_path, _ in parsed:
            f.write(f"file '{ff_concat_escape(mp4_path)}'\n")

    print("3/4 Building FFmpeg audio mix (voice-pocket EQ + multi-track BGM + limiter)...", flush=True)
    cmd = ["ffmpeg", "-y", "-v", "warning", "-fflags", "+genpts", "-f", "concat", "-safe", "0", "-i", tmp_concat, "-i", tmp_vsfx]
    filters = []

    if args.bgm_plan:
        plan = json.load(open(args.bgm_plan, "r", encoding="utf-8"))
        seg_labels = []
        for idx, seg in enumerate(plan):
            inp_idx = 2 + idx
            cmd += ["-i", seg["path"]]
            s0 = float(seg.get("src_start", 0.0))
            dur = float(seg["duration"])
            tl0 = float(seg["timeline_start"])
            vol = float(seg.get("volume", 0.062))
            fi = float(seg.get("fade_in", 0.5))
            fo = float(seg.get("fade_out", 1.2))
            m_str = mute_expr(seg.get("mutes", []))
            delay_ms = int(round(tl0 * 1000))
            lbl = f"b{idx}"
            filters.append(
                f"[{inp_idx}:a]atrim={s0:.3f}:{s0+dur:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fi:.3f},afade=t=out:st={max(0.0, dur-fo):.3f}:d={fo:.3f},"
                f"{m_str}volume={vol:.4f},adelay={delay_ms}|{delay_ms}[{lbl}]"
            )
            seg_labels.append(f"[{lbl}]")
        filters.append(
            f"{''.join(seg_labels)}amix=inputs={len(seg_labels)}:duration=longest:dropout_transition=0:normalize=0,"
            f"highpass=f=80,equalizer=f=1100:t=q:w=1.2:g=-4.5,equalizer=f=3200:t=q:w=1.5:g=-2.0[bgm]"
        )
        filters.append("[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95:attack=5:release=50[aout]")
    elif args.bgm:
        cmd += ["-stream_loop", "-1", "-i", args.bgm]
        m_str = mute_expr(parse_mutes_str(args.bgm_mutes))
        filters.append(
            f"[2:a]{m_str}volume={args.bgm_vol:.4f},"
            f"highpass=f=80,equalizer=f=1100:t=q:w=1.2:g=-4.5,equalizer=f=3200:t=q:w=1.5:g=-2.0[bgm]"
        )
        filters.append("[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95:attack=5:release=50[aout]")
    else:
        filters.append("[1:a]alimiter=limit=0.95:attack=5:release=50[aout]")

    cmd += ["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[aout]"]

    if args.copy_video and len(parsed) == 1:
        print("4/4 Stream-copying single video part + muxing 48 kHz AAC 256k...", flush=True)
        cmd += ["-c:v", "copy"]
    else:
        enc_flags = detect_h264_encoder(args.bitrate)
        print(f"4/4 Writing continuous H.264 High CFR ({args.fps}fps, {enc_flags[1]}) + 48 kHz AAC 256k...", flush=True)
        cmd += enc_flags + ["-r", str(args.fps), "-fps_mode", "cfr", "-pix_fmt", "yuv420p"]

    cmd += ["-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", "-shortest", "-movflags", "+faststart", args.output]
    subprocess.run(cmd, check=True)

    for p in (tmp_voice, tmp_vsfx, tmp_concat):
        if os.path.exists(p):
            os.remove(p)
    print(f"DONE: {args.output}", flush=True)


if __name__ == "__main__":
    main()
