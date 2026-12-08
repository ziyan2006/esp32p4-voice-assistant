#!/usr/bin/env python3
"""
MFCC Acoustic Feature Analysis & Anti-Noise Verification Tool (Slide 42 Report)
Supports:
  1) Live capture of RAW + AFE-NS denoised WAV samples from ESP32-P4 over USB serial:
       python tools/mfcc_analysis.py --port COM6 --record --out-dir report_out
  2) Offline analysis of any existing WAV file(s):
       python tools/mfcc_analysis.py --raw raw.wav --denoised denoised.wav --out-dir report_out
"""

import argparse
import base64
import math
import os
import sys
import time
import wave
import numpy as np


def read_wav_mono(path: str):
    with wave.open(path, "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        frames = wf.readframes(wf.getnframes())
    if sw != 2:
        raise ValueError(f"Expected 16-bit PCM WAV, got {sw * 8}-bit")
    data = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
    if nch > 1:
        data = data.reshape(-1, nch).mean(axis=1)
    return sr, data


def pre_emphasis(signal: np.ndarray, alpha: float = 0.97) -> np.ndarray:
    """Slide 34: y(t) = x(t) - 0.97 * x(t - 1)"""
    return np.append(signal[0], signal[1:] - alpha * signal[:-1])


def frame_and_window(signal: np.ndarray, sr: int, frame_ms: float = 25.0, stride_ms: float = 10.0):
    """Slide 35-36: 25ms framing, 10ms hop, Hamming window"""
    frame_len = int(round(sr * frame_ms / 1000.0))
    frame_step = int(round(sr * stride_ms / 1000.0))
    sig_len = len(signal)
    num_frames = max(1, int(math.ceil((sig_len - frame_len) / frame_step)) + 1)
    pad_len = (num_frames - 1) * frame_step + frame_len
    padded = np.pad(signal, (0, max(0, pad_len - sig_len)), mode="constant")

    indices = (
        np.tile(np.arange(0, frame_len), (num_frames, 1))
        + np.tile(np.arange(0, num_frames * frame_step, frame_step), (frame_len, 1)).T
    )
    frames = padded[indices]
    hamming = 0.54 - 0.46 * np.cos(2.0 * np.pi * np.arange(frame_len) / (frame_len - 1))
    return frames, frames * hamming, hamming


def hz_to_mel(hz):
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def mel_to_hz(mel):
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def mel_filterbank(sr: int, n_fft: int = 512, n_mels: int = 26):
    """Slide 38 & 41: Nonlinear Mel triangular filterbank"""
    low_mel = hz_to_mel(0.0)
    high_mel = hz_to_mel(sr / 2.0)
    mel_points = np.linspace(low_mel, high_mel, n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sr).astype(int)

    fbank = np.zeros((n_mels, n_fft // 2 + 1))
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, center):
            if center > left:
                fbank[m - 1, k] = (k - left) / (center - left)
        for k in range(center, right):
            if right > center:
                fbank[m - 1, k] = (right - k) / (right - center)
    return fbank


def dct_type2(x: np.ndarray, num_ceps: int = 13) -> np.ndarray:
    n = x.shape[1]
    k = np.arange(num_ceps)[:, None]
    i = np.arange(n)[None, :]
    basis = np.cos(np.pi * k * (i + 0.5) / n)
    return (x @ basis.T) * math.sqrt(2.0 / n)


def compute_mfcc_pipeline(signal: np.ndarray, sr: int, n_fft: int = 512, n_mels: int = 26, num_ceps: int = 13):
    emph = pre_emphasis(signal, 0.97)
    raw_frames, win_frames, hamming = frame_and_window(emph, sr, 25.0, 10.0)
    mag = np.abs(np.fft.rfft(win_frames, n_fft))
    pow_spec = (1.0 / n_fft) * (mag ** 2)
    fbank = mel_filterbank(sr, n_fft, n_mels)
    mel_e = np.dot(pow_spec, fbank.T)
    mel_e = np.where(mel_e < 1e-12, 1e-12, mel_e)
    log_mel = np.log(mel_e)
    mfcc = dct_type2(log_mel, num_ceps)
    return {
        "emph": emph,
        "raw_frames": raw_frames,
        "win_frames": win_frames,
        "hamming": hamming,
        "fbank": fbank,
        "log_mel": log_mel,
        "mfcc": mfcc,
    }


def capture_from_board(port: str, baud: int, out_dir: str):
    import serial

    os.makedirs(out_dir, exist_ok=True)
    print(f"[Serial] Opening {port} @ {baud} ...")
    with serial.Serial(port, baud, timeout=0.2) as ser:
        time.sleep(0.3)
        ser.reset_input_buffer()
        print("[Serial] Sending 'r' to trigger 2-second RAW + AFE_NS recording...")
        print(">>> Speak your wake word (e.g. '电子科大') right after the prompt! <<<")
        ser.write(b"r")
        ser.flush()

        current_label = None
        chunks = {"raw": [], "denoised": []}
        deadline = time.time() + 25.0
        while time.time() < deadline:
            line = ser.readline().decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            if line.startswith("===WAV_BEGIN:"):
                current_label = line.split(":", 1)[1].rstrip("=")
                chunks[current_label] = []
                print(f"[Serial] Receiving {current_label}.wav ...")
            elif line.startswith("===WAV_END:"):
                lbl = line.split(":", 1)[1].rstrip("=")
                print(f"[Serial] Received {lbl}.wav ({len(chunks[lbl])} base64 lines)")
                current_label = None
                if chunks["raw"] and chunks["denoised"]:
                    break
            elif current_label is not None:
                chunks[current_label].append(line)
            else:
                print(f"  [ESP32] {line}")

    paths = {}
    for lbl in ("raw", "denoised"):
        if not chunks[lbl]:
            raise RuntimeError(f"Did not receive {lbl} WAV dump from board")
        wav_bytes = base64.b64decode("".join(chunks[lbl]))
        p = os.path.join(out_dir, f"{lbl}.wav")
        with open(p, "wb") as f:
            f.write(wav_bytes)
        paths[lbl] = p
        print(f"[Saved] {p} ({len(wav_bytes)} bytes)")
    return paths["raw"], paths["denoised"]


def plot_report(raw_path: str, denoised_path: str, out_dir: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["axes.unicode_minus"] = False
    os.makedirs(out_dir, exist_ok=True)

    sr1, sig_raw = read_wav_mono(raw_path)
    res_raw = compute_mfcc_pipeline(sig_raw, sr1)
    t_raw = np.arange(len(sig_raw)) / sr1

    has_den = denoised_path is not None and os.path.exists(denoised_path)
    if has_den:
        sr2, sig_den = read_wav_mono(denoised_path)
        res_den = compute_mfcc_pipeline(sig_den, sr2)
        t_den = np.arange(len(sig_den)) / sr2

    # Figure 1: Pipeline stages (Waveform -> Pre-emphasis -> Hamming Frame -> Mel Filterbank)
    fig, axes = plt.subplots(2, 2, figsize=(12, 7))
    axes[0, 0].plot(t_raw, sig_raw, lw=0.7, label="Original")
    axes[0, 0].plot(t_raw, res_raw["emph"], lw=0.7, alpha=0.75, label="Pre-emphasized (a=0.97)")
    axes[0, 0].set_title("1. Time-Domain & Pre-emphasis")
    axes[0, 0].set_xlabel("Time (s)")
    axes[0, 0].legend(fontsize=8)

    mid = len(res_raw["raw_frames"]) // 2
    axes[0, 1].plot(res_raw["raw_frames"][mid], label="Raw Frame (25ms)")
    axes[0, 1].plot(res_raw["win_frames"][mid], label="Hamming Windowed")
    axes[0, 1].set_title("2. Single Frame Before/After Hamming Window")
    axes[0, 1].set_xlabel("Sample Index")
    axes[0, 1].legend(fontsize=8)

    freqs = np.linspace(0, sr1 / 2, res_raw["fbank"].shape[1])
    for m in range(res_raw["fbank"].shape[0]):
        axes[1, 0].plot(freqs, res_raw["fbank"][m], lw=0.8)
    axes[1, 0].set_title("3. Mel Filterbank (26 Triangular Filters)")
    axes[1, 0].set_xlabel("Frequency (Hz)")

    im = axes[1, 1].imshow(res_raw["mfcc"][:, 1:].T, aspect="auto", origin="lower", cmap="magma")
    axes[1, 1].set_title("4. MFCC Heatmap (C1..C12)")
    axes[1, 1].set_xlabel("Frame Index (10ms/frame)")
    axes[1, 1].set_ylabel("MFCC Coefficient")
    fig.colorbar(im, ax=axes[1, 1])

    fig.tight_layout()
    p1 = os.path.join(out_dir, "mfcc_pipeline_stages.png")
    fig.savefig(p1, dpi=160)
    plt.close(fig)
    print(f"[Chart] Saved {p1}")

    # Figure 2: Raw vs AFE-NS Denoised Comparison (Waveform + MFCC Heatmap)
    if has_den:
        fig2, ax2 = plt.subplots(2, 2, figsize=(12, 7))
        ax2[0, 0].plot(t_raw, sig_raw, lw=0.7, color="#d9534f")
        ax2[0, 0].set_title("RAW Mic Waveform (Before AFE NSNet2)")
        ax2[0, 0].set_xlabel("Time (s)")
        ax2[0, 0].set_ylim(-1.0, 1.0)

        ax2[0, 1].plot(t_den, sig_den, lw=0.7, color="#2e8b57")
        ax2[0, 1].set_title("AFE NSNet2 Denoised Waveform")
        ax2[0, 1].set_xlabel("Time (s)")
        ax2[0, 1].set_ylim(-1.0, 1.0)

        im_r = ax2[1, 0].imshow(res_raw["mfcc"][:, 1:].T, aspect="auto", origin="lower", cmap="viridis")
        ax2[1, 0].set_title("RAW MFCC Heatmap")
        ax2[1, 0].set_xlabel("Frame Index")
        ax2[1, 0].set_ylabel("MFCC Coeff")
        fig2.colorbar(im_r, ax=ax2[1, 0])

        im_d = ax2[1, 1].imshow(res_den["mfcc"][:, 1:].T, aspect="auto", origin="lower", cmap="viridis")
        ax2[1, 1].set_title("AFE NSNet2 Denoised MFCC Heatmap")
        ax2[1, 1].set_xlabel("Frame Index")
        ax2[1, 1].set_ylabel("MFCC Coeff")
        fig2.colorbar(im_d, ax=ax2[1, 1])

        fig2.tight_layout()
        p2 = os.path.join(out_dir, "mfcc_raw_vs_denoised.png")
        fig2.savefig(p2, dpi=160)
        plt.close(fig2)
        print(f"[Chart] Saved {p2}")

        rms_raw = np.sqrt(np.mean(sig_raw ** 2)) + 1e-12
        rms_den = np.sqrt(np.mean(sig_den ** 2)) + 1e-12
        print(f"[Metrics] RAW RMS={20*math.log10(rms_raw):.2f} dBFS | DENOISED RMS={20*math.log10(rms_den):.2f} dBFS")


def main():
    ap = argparse.ArgumentParser(description="ESP32-P4 MFCC Feature & Anti-Noise Report Generator")
    ap.add_argument("--port", default="COM6", help="Serial port (default: COM6)")
    ap.add_argument("--baud", type=int, default=115200, help="Baud rate")
    ap.add_argument("--record", action="store_true", help="Trigger 2s RAW+Denoised capture from ESP32-P4")
    ap.add_argument("--raw", help="Path to existing raw WAV file")
    ap.add_argument("--denoised", help="Path to existing denoised WAV file")
    ap.add_argument("--out-dir", default="mfcc_report", help="Output directory for WAV and PNG charts")
    args = ap.parse_args()

    if args.record:
        raw_p, den_p = capture_from_board(args.port, args.baud, args.out_dir)
    elif args.raw:
        raw_p, den_p = args.raw, args.denoised
    else:
        ap.print_help()
        sys.exit(1)

    plot_report(raw_p, den_p, args.out_dir)


if __name__ == "__main__":
    main()
