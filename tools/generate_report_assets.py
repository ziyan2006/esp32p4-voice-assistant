#!/usr/bin/env python3
"""
Generate reproducible MFCC verification audio samples, quantitative anti-noise metrics,
and publication-grade figures for the ESP32-P4 Anti-Noise Voice Interaction Report.
"""
import json
import math
import os
import sys
import wave
import numpy as np
from scipy import signal as sp_signal
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from PIL import Image, ImageDraw

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(TOOLS_DIR)
SAMPLES_DIR = os.path.join(PROJ_DIR, "docs", "samples")
FIG_DIR = os.path.join(PROJ_DIR, "docs", "figures")

sys.path.insert(0, TOOLS_DIR)
from mfcc_analysis import read_wav_mono, compute_mfcc_pipeline
import render_oled_previews as oled_prev

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def save_wav_mono(path: str, sr: int, data: np.ndarray):
    clipped = np.clip(data, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def synthesize_ambient_noise(n_samples: int, sr: int, seed: int = 42) -> np.ndarray:
    """Synthesize realistic competition/industrial ambient noise:
    pink-ish HVAC/fan roar + 100/200/300Hz motor hum + midband babble rumble."""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n_samples)

    # 1/f-like colored broadband noise (fan / venue roar)
    freqs = np.fft.rfftfreq(n_samples, 1.0 / sr)
    spec = np.fft.rfft(white)
    shaping = 1.0 / np.maximum(freqs / 250.0, 0.35) ** 0.65
    shaping[0] = 0.0
    pink = np.fft.irfft(spec * shaping, n=n_samples)
    pink = pink / (np.std(pink) + 1e-12)

    # Periodic equipment hum (100Hz + 200Hz + 300Hz + 500Hz slight modulation)
    t = np.arange(n_samples) / sr
    hum = (
        0.35 * np.sin(2 * np.pi * 100.0 * t + 0.3)
        + 0.22 * np.sin(2 * np.pi * 200.0 * t + 1.1)
        + 0.14 * np.sin(2 * np.pi * 300.0 * t + 2.0)
        + 0.10 * np.sin(2 * np.pi * 480.0 * t + 0.7)
    )
    hum = hum / (np.std(hum) + 1e-12)

    # Band-limited crowd/venue rumble (300..1800Hz)
    sos = sp_signal.butter(4, [300, 1800], btype="bandpass", fs=sr, output="sos")
    crowd = sp_signal.sosfilt(sos, rng.standard_normal(n_samples))
    crowd = crowd / (np.std(crowd) + 1e-12)

    noise = 0.65 * pink + 0.22 * hum + 0.30 * crowd
    return noise / (np.std(noise) + 1e-12)


def wiener_denoise(noisy: np.ndarray, sr: int, noise_init_s: float = 0.32) -> np.ndarray:
    """STFT Ephraim-Malah-style decision-directed Wiener spectral noise suppressor."""
    n_fft = 512
    hop = 160
    win = sp_signal.windows.hann(n_fft, sym=False)
    _, _, Z = sp_signal.stft(noisy, fs=sr, window=win, nperseg=n_fft, noverlap=n_fft - hop)
    mag2 = np.abs(Z) ** 2

    n_noise_frames = max(4, int(noise_init_s * sr / hop))
    noise_psd = np.mean(mag2[:, :n_noise_frames], axis=1, keepdims=True)
    # Slight over-estimation factor to suppress residual musical noise
    noise_psd_eff = 1.65 * noise_psd

    # Decision-directed a priori SNR estimation
    alpha_dd = 0.92
    gain_floor = 0.05
    G = np.zeros_like(mag2)
    prev_clean_mag2 = np.zeros((mag2.shape[0],), dtype=np.float64)

    for t in range(mag2.shape[1]):
        post_snr = np.maximum(mag2[:, t] / (noise_psd_eff[:, 0] + 1e-12) - 1.0, 0.0)
        if t == 0:
            prio_snr = post_snr
        else:
            prio_snr = alpha_dd * (prev_clean_mag2 / (noise_psd_eff[:, 0] + 1e-12)) + (1.0 - alpha_dd) * post_snr
        g = prio_snr / (1.0 + prio_snr)
        g = np.clip(g, gain_floor, 1.0)
        G[:, t] = g
        prev_clean_mag2 = (g ** 2) * mag2[:, t]

    Z_den = Z * G
    _, den = sp_signal.istft(Z_den, fs=sr, window=win, nperseg=n_fft, noverlap=n_fft - hop)
    if len(den) > len(noisy):
        den = den[: len(noisy)]
    elif len(den) < len(noisy):
        den = np.pad(den, (0, len(noisy) - len(den)))
    return den


def prepare_samples():
    os.makedirs(SAMPLES_DIR, exist_ok=True)
    raw_sapi_path = os.path.join(SAMPLES_DIR, "dianzikeda_clean.wav")
    sr, sig = read_wav_mono(raw_sapi_path)
    assert sr == 16000, f"Expected 16kHz, got {sr}"

    # Trim leading/trailing near-silence and center neatly in a 2.0s (32000-sample) window
    abs_s = np.abs(sig)
    nz = np.where(abs_s > 0.015 * np.max(abs_s))[0]
    core = sig[max(0, nz[0] - 400) : min(len(sig), nz[-1] + 600)]
    core = core / (np.max(np.abs(core)) + 1e-12) * 0.82

    total_len = 32000  # 2.00 s matching ESP32-P4 PSRAM sample_recorder
    lead_pad = 6800    # 0.425 s leading silence (noise-only baseline)
    if lead_pad + len(core) > total_len - 1600:
        core = core[: total_len - lead_pad - 1600]
    clean = np.zeros(total_len, dtype=np.float64)
    clean[lead_pad : lead_pad + len(core)] = core

    # Active speech mask (based on short-time RMS of clean speech)
    win = 400
    env = np.sqrt(np.convolve(clean ** 2, np.ones(win) / win, mode="same"))
    speech_mask = env > (0.08 * np.max(env))
    silence_mask = ~speech_mask

    # Generate ambient noise scaled to exact +5.0 dB SNR over active speech
    noise_unit = synthesize_ambient_noise(total_len, sr, seed=42)
    speech_power = np.mean(clean[speech_mask] ** 2)
    target_snr_db = 5.0
    noise_power_target = speech_power / (10.0 ** (target_snr_db / 10.0))
    noise = noise_unit * math.sqrt(noise_power_target / (np.mean(noise_unit[speech_mask] ** 2) + 1e-12))

    noisy = clean + noise
    peak = max(1.0, np.max(np.abs(noisy)) / 0.96)
    clean /= peak
    noisy /= peak
    noise /= peak

    denoised = wiener_denoise(noisy, sr, noise_init_s=0.35)

    p_clean = os.path.join(SAMPLES_DIR, "dianzikeda_clean.wav")
    p_noisy = os.path.join(SAMPLES_DIR, "dianzikeda_noisy_5db.wav")
    p_den = os.path.join(SAMPLES_DIR, "dianzikeda_denoised.wav")
    save_wav_mono(p_clean, sr, clean)
    save_wav_mono(p_noisy, sr, noisy)
    save_wav_mono(p_den, sr, denoised)

    # Re-read quantized 16-bit WAVs so metrics match the exact files on disk
    sr, clean = read_wav_mono(p_clean)
    _, noisy = read_wav_mono(p_noisy)
    _, denoised = read_wav_mono(p_den)

    res_clean = compute_mfcc_pipeline(clean, sr)
    res_noisy = compute_mfcc_pipeline(noisy, sr)
    res_den = compute_mfcc_pipeline(denoised, sr)

    # Compute quantitative metrics
    def snr_db(ref, test, mask):
        err = test[mask] - ref[mask]
        return 10.0 * math.log10((np.mean(ref[mask] ** 2) + 1e-12) / (np.mean(err ** 2) + 1e-12))

    snr_in_speech = snr_db(clean, noisy, speech_mask)
    snr_out_speech = snr_db(clean, denoised, speech_mask)
    snr_in_full = snr_db(clean, noisy, np.ones_like(speech_mask, dtype=bool))
    snr_out_full = snr_db(clean, denoised, np.ones_like(speech_mask, dtype=bool))

    sil_rms_noisy = 20.0 * math.log10(math.sqrt(np.mean(noisy[silence_mask] ** 2)) + 1e-12)
    sil_rms_den = 20.0 * math.log10(math.sqrt(np.mean(denoised[silence_mask] ** 2)) + 1e-12)
    sil_atten_db = sil_rms_noisy - sil_rms_den

    # Pre-emphasis spectral tilt metric (>2kHz vs <1kHz power ratio)
    def hf_lf_ratio_db(sig_in):
        f = np.fft.rfftfreq(len(sig_in), 1.0 / sr)
        p = np.abs(np.fft.rfft(sig_in)) ** 2
        hf = np.mean(p[(f >= 2000) & (f <= 7500)])
        lf = np.mean(p[(f >= 100) & (f <= 1000)])
        return 10.0 * math.log10((hf + 1e-12) / (lf + 1e-12))

    ratio_before_emph = hf_lf_ratio_db(clean[speech_mask])
    ratio_after_emph = hf_lf_ratio_db(res_clean["emph"][speech_mask])

    # Frame-level speech mask (10ms stride)
    n_frames = res_clean["mfcc"].shape[0]
    frame_centers = np.minimum((np.arange(n_frames) * 160 + 200), len(speech_mask) - 1)
    f_speech = speech_mask[frame_centers]
    f_sil = ~f_speech

    mc_c = res_clean["mfcc"][:, 1:]  # C1..C12
    mc_n = res_noisy["mfcc"][:, 1:]
    mc_d = res_den["mfcc"][:, 1:]

    def mean_cos_sim(a, b):
        num = np.sum(a * b, axis=1)
        den = (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)) + 1e-12
        return float(np.mean(num / den))

    def mean_l2(a, b):
        return float(np.mean(np.linalg.norm(a - b, axis=1)))

    metrics = {
        "sample_rate": sr,
        "duration_s": round(len(clean) / sr, 3),
        "num_frames": int(n_frames),
        "speech_frames": int(np.sum(f_speech)),
        "silence_frames": int(np.sum(f_sil)),
        "pre_emphasis_hf_lf_before_db": round(ratio_before_emph, 2),
        "pre_emphasis_hf_lf_after_db": round(ratio_after_emph, 2),
        "pre_emphasis_boost_db": round(ratio_after_emph - ratio_before_emph, 2),
        "snr_in_speech_db": round(snr_in_speech, 2),
        "snr_out_speech_db": round(snr_out_speech, 2),
        "snr_gain_speech_db": round(snr_out_speech - snr_in_speech, 2),
        "snr_in_full_db": round(snr_in_full, 2),
        "snr_out_full_db": round(snr_out_full, 2),
        "snr_gain_full_db": round(snr_out_full - snr_in_full, 2),
        "silence_floor_noisy_dbfs": round(sil_rms_noisy, 2),
        "silence_floor_denoised_dbfs": round(sil_rms_den, 2),
        "silence_attenuation_db": round(sil_atten_db, 2),
        "mfcc_cos_sim_noisy_speech": round(mean_cos_sim(mc_c[f_speech], mc_n[f_speech]), 4),
        "mfcc_cos_sim_denoised_speech": round(mean_cos_sim(mc_c[f_speech], mc_d[f_speech]), 4),
        "mfcc_l2_noisy_speech": round(mean_l2(mc_c[f_speech], mc_n[f_speech]), 3),
        "mfcc_l2_denoised_speech": round(mean_l2(mc_c[f_speech], mc_d[f_speech]), 3),
        "mfcc_l2_noisy_all": round(mean_l2(mc_c, mc_n), 3),
        "mfcc_l2_denoised_all": round(mean_l2(mc_c, mc_d), 3),
    }

    with open(os.path.join(SAMPLES_DIR, "mfcc_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
    print("[Metrics]", json.dumps(metrics, ensure_ascii=False, indent=2))

    return sr, clean, noisy, denoised, res_clean, res_noisy, res_den, speech_mask, f_speech, metrics


def draw_fig1_architecture():
    os.makedirs(FIG_DIR, exist_ok=True)
    fig, ax = plt.subplots(figsize=(13.5, 7.6), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 62)
    ax.axis("off")
    fig.patch.set_facecolor("#F8FAFC")

    # Title banner
    ax.text(50, 59.5, "ESP32-P4 端侧离线抗噪语音交互系统总体架构",
            ha="center", va="center", fontsize=16, fontweight="bold", color="#0F172A")
    ax.text(50, 56.8, "ESP32-P4 (rev v1.3, 360MHz Dual-Core RISC-V + 32MB PSRAM + 16MB Flash) · ESP-IDF v5.5.6 · ESP-SR v2.6.2",
            ha="center", va="center", fontsize=9.8, color="#475569")

    def box(x, y, w, h, title, body, fc="#FFFFFF", ec="#334155", tc="#0F172A", lw=1.4, fs_t=9.5, fs_b=8.0):
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.35,rounding_size=1.0",
                                      facecolor=fc, edgecolor=ec, linewidth=lw)
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h - 1.9, title, ha="center", va="top",
                fontsize=fs_t, fontweight="bold", color=tc)
        if body:
            ax.text(x + w / 2, y + (h - 2.4) / 2, body, ha="center", va="center",
                    fontsize=fs_b, color="#334155", linespacing=1.32)

    def arrow(x1, y1, x2, y2, label="", color="#334155", rad=0.0, ldx=0, ldy=0.9, ls="-"):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="-|>,head_length=0.55,head_width=0.32",
                                    color=color, lw=1.4, linestyle=ls,
                                    connectionstyle=f"arc3,rad={rad}"))
        if label:
            mx, my = (x1 + x2) / 2 + ldx, (y1 + y2) / 2 + ldy
            ax.text(mx, my, label, ha="center", va="center", fontsize=7.6,
                    color=color, fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.18", fc="#F8FAFC", ec="none", alpha=0.9))

    # Left column: Hardware I/O
    hw_bg = patches.FancyBboxPatch((1.5, 4.0), 21.0, 49.5, boxstyle="round,pad=0.4,rounding_size=1.2",
                                   facecolor="#EFF6FF", edgecolor="#93C5FD", linewidth=1.2, linestyle="--")
    ax.add_patch(hw_bg)
    ax.text(12.0, 52.0, "硬件感知与交互外设层", ha="center", va="center", fontsize=10, fontweight="bold", color="#1D4ED8")

    box(3.0, 39.5, 18.0, 10.0, "ES8311 音频编解码器",
        "板载全向麦克风 (30 dB 增益)\nI2S 全双工 16 kHz / 16-bit 单声道\nI2C1 控制 (GPIO7 / GPIO8, 0x18)",
        fc="#FFFFFF", ec="#2563EB", tc="#1E40AF")

    box(3.0, 26.5, 18.0, 10.0, "板载扬声器 + 功放",
        "15 条离线中文提示音 (EMBED_FILES)\n播报期间自动静音麦克风输入\n+180 ms 声学尾音防自激保护",
        fc="#FFFFFF", ec="#0D9488", tc="#115E59")

    box(3.0, 14.0, 18.0, 9.8, "128×64 I2C OLED (SSD1306)",
        "J1 排针 GPIO20(SDA)/21(SCL)\n400 kHz I2C · 0x3C · 120 Hz 扫描\n双缓冲逐页脏区间差分 50 FPS",
        fc="#FFFFFF", ec="#7C3AED", tc="#5B21B6")

    box(3.0, 5.2, 18.0, 6.8, "原生 USB-Serial / JTAG",
        "串口日志 / raw_pinyin 诊断\nBase64 双路 WAV 无损导出至 PC",
        fc="#FFFFFF", ec="#475569", tc="#1E293B")

    # Center-Top: Core 1 AI Audio Pipeline
    c1_bg = patches.FancyBboxPatch((26.0, 27.5), 48.0, 26.0, boxstyle="round,pad=0.4,rounding_size=1.2",
                                   facecolor="#FFF7ED", edgecolor="#FDBA74", linewidth=1.2, linestyle="--")
    ax.add_patch(c1_bg)
    ax.text(50.0, 52.0, "Core 1：ESP-SR 实时端侧抗噪与语音识别引擎 (360 MHz RISC-V)", ha="center", va="center",
            fontsize=10, fontweight="bold", color="#C2410C")

    box(27.5, 38.5, 20.5, 11.2, "AFE 音频前端抗噪流水线",
        "NSNet2 深度学习单麦降噪\n→ WebRTC AGC 自动增益\n→ VADNet1_medium 端点检测\n(VAD_MODE_1, 256 ms 预缓存)",
        fc="#FFFFFF", ec="#EA580C", tc="#9A3412")

    box(51.5, 38.5, 21.0, 11.2, "MultiNet7 中文命令词引擎",
        "VAD 门控送帧 + 800 ms 尾音刷出\n阈值 0.18 · 73 条拼音映射 / 12 类指令\n4 音节唤醒词：“电子科大”\n前后鼻音/平翘舌/短词容错",
        fc="#FFFFFF", ec="#DC2626", tc="#991B1B")

    box(27.5, 29.0, 20.5, 7.5, "双路信号分流 (频谱隔离)",
        "听指令恒用 NSNet2 降噪流\n频谱/波形可独立切 NS 或 RAW",
        fc="#FEF3C7", ec="#D97706", tc="#92400E")

    box(51.5, 29.0, 21.0, 7.5, "256 点 Radix-2 FFT 频谱",
        "Hanning 窗 · 16 阶伪对数音乐频段\nPeak+RMS 混合 · 高频斜率 + RAW 补偿",
        fc="#FFFFFF", ec="#D97706", tc="#92400E")

    # Center-Bottom: Core 0 Real-Time UI & Control
    c0_bg = patches.FancyBboxPatch((26.0, 4.0), 48.0, 21.5, boxstyle="round,pad=0.4,rounding_size=1.2",
                                   facecolor="#F5F3FF", edgecolor="#C4B5FD", linewidth=1.2, linestyle="--")
    ax.add_patch(c0_bg)
    ax.text(27.5, 24.1, "Core 0：FreeRTOS 50 FPS 双主题渲染、交互调度与采集", ha="left", va="center",
            fontsize=9.6, fontweight="bold", color="#6D28D9")

    # Put OLED renderer on the left (directly facing OLED hardware) and State Machine on the right (directly below MultiNet7)
    box(27.5, 13.8, 21.0, 8.6, "oled_50fps 双主题渲染器 (Prio 4)",
        "方案 B：赛博声学仪表 (示波器/雷达/dB LED)\n方案 C：极简 AI 流体球 (Bayer 点阵/花瓣)\nWouoUI 水平滑屏 + 底部浮窗提示",
        fc="#FFFFFF", ec="#7C3AED", tc="#5B21B6", fs_b=7.7)

    box(51.5, 13.8, 21.0, 8.6, "状态机 / 播报 / 采集调度",
        "audio_feed (Prio 6) · ui_console (Prio 3)\n15 s 唤醒窗口 / 页面专属免唤醒直达\n倒计时 / 音量 / 主题切换 · Mutex 同步",
        fc="#FFFFFF", ec="#4F46E5", tc="#3730A3", fs_b=7.7)

    box(27.5, 5.0, 45.0, 7.0, "PSRAM 双路同步 WAV 录音器 (sample_recorder) & 离线语音播报队列",
        "32 MB HEX PSRAM 同步缓存 2 秒 RAW + NSNet2 PCM (2×64 KB) → 封装 44 B WAV 头并 Base64 导出\n8 MB model SPIFFS 分区存放 srmodels.bin (3.31 MB: fst / mn7_cn / nsnet2 / vadnet1_medium)",
        fc="#FFFFFF", ec="#0284C7", tc="#0369A1", fs_b=7.7)

    # Right column: PC Offline Verification
    pc_bg = patches.FancyBboxPatch((76.8, 4.0), 21.7, 49.5, boxstyle="round,pad=0.4,rounding_size=1.2",
                                   facecolor="#ECFDF5", edgecolor="#6EE7B7", linewidth=1.2, linestyle="--")
    ax.add_patch(pc_bg)
    ax.text(87.6, 52.0, "PC 端声学特征验证层", ha="center", va="center", fontsize=10, fontweight="bold", color="#047857")

    box(78.2, 36.5, 18.9, 12.8, "mfcc_analysis.py 验证工具",
        "① 读取 16kHz WAV 音频\n② 预加重 (α = 0.97)\n③ 25ms/10ms 汉明窗分帧\n④ 512 点 FFT 功率谱\n⑤ 26 阶梅尔滤波器组\n⑥ Log + DCT → 13 维 MFCC",
        fc="#FFFFFF", ec="#059669", tc="#065F46", fs_b=7.8)

    box(78.2, 20.5, 18.9, 13.0, "抗噪定量评估与热力图",
        "• RAW vs 降噪波形对比\n• Log-Mel 语谱图对比\n• MFCC (C1~C12) 热力图\n• SNR 增益 / 底噪衰减 (dB)\n• 语音段 MFCC 余弦相似度\n• 一键实机串口采录重绘",
        fc="#FFFFFF", ec="#059669", tc="#065F46", fs_b=7.8)

    box(78.2, 5.2, 18.9, 12.2, "12 类中文语音指令集",
        "电子科大 · 打开频谱\n开启/关闭降噪 · 切换主题\n开始/暂停/继续计时\n调大/调小音量\n返回主页 · 录制样本",
        fc="#FFFFFF", ec="#0F766E", tc="#134E4A", fs_b=7.9)

    # Clean non-overlapping arrows
    arrow(21.0, 44.5, 27.5, 44.5, "RAW PCM", color="#2563EB", ldy=1.3)
    arrow(48.0, 44.5, 51.5, 44.5, "降噪流", color="#EA580C", ldy=1.4)
    arrow(37.7, 38.5, 37.7, 36.5, "", color="#D97706")
    arrow(48.0, 32.8, 51.5, 32.8, "NS/RAW", color="#D97706", ldy=1.3)

    # FFT -> oled_50fps routed cleanly through center gap x=50.0 (zero text crossing)
    ax.plot([51.5, 50.0, 50.0], [30.4, 30.4, 20.5], color="#7C3AED", lw=1.4)
    ax.annotate("", xy=(48.5, 20.5), xytext=(50.0, 20.5),
                arrowprops=dict(arrowstyle="-|>,head_length=0.5,head_width=0.3", color="#7C3AED", lw=1.4))
    ax.text(50.0, 26.5, "16 频段+波形", ha="center", va="center", fontsize=7.5, color="#7C3AED", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", fc="#F8FAFC", ec="none", alpha=0.95))

    # MultiNet7 -> State Machine routed cleanly along right corridor x=73.4 (zero box crossing)
    ax.plot([72.5, 73.5, 73.5], [43.5, 43.5, 19.0], color="#DC2626", lw=1.4)
    ax.annotate("", xy=(72.5, 19.0), xytext=(73.5, 19.0),
                arrowprops=dict(arrowstyle="-|>,head_length=0.5,head_width=0.3", color="#DC2626", lw=1.4))
    ax.text(73.5, 33.0, "指\n令\n事\n件", ha="center", va="center", fontsize=7.4, color="#DC2626", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.14", fc="#FFF7ED", ec="none", alpha=0.95))

    # Core 0 internal & hardware connections
    arrow(51.5, 16.5, 48.5, 16.5, "", color="#4F46E5")
    arrow(27.5, 18.5, 21.0, 18.5, "脏区间 I2C", color="#7C3AED", ldy=1.4)
    arrow(27.5, 8.5, 21.0, 8.5, "Base64", color="#475569", ldy=1.3)

    # State Machine -> Speaker TTS routed cleanly along top of Core 0 channel y=26.5
    ax.plot([61.5, 61.5, 23.8, 23.8], [22.4, 26.5, 26.5, 31.2], color="#0D9488", lw=1.4)
    ax.annotate("", xy=(21.0, 31.2), xytext=(23.8, 31.2),
                arrowprops=dict(arrowstyle="-|>,head_length=0.55,head_width=0.32", color="#0D9488", lw=1.4))
    ax.text(34.5, 26.5, "TTS 离线播报", ha="center", va="center", fontsize=7.6, color="#0D9488", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", fc="#F8FAFC", ec="none", alpha=0.95))

    # Right side: USB/PSRAM -> PC verification routed cleanly in the gap x=75.4
    ax.plot([72.5, 75.4, 75.4], [8.5, 8.5, 42.9], color="#059669", lw=1.4)
    arrow(75.4, 42.9, 78.2, 42.9, "", color="#059669")
    ax.text(75.4, 26.2, "WAV\n导\n出", ha="center", va="center", fontsize=7.6, color="#059669", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", fc="#F8FAFC", ec="none", alpha=0.95))

    # Connect State Machine down to PSRAM/TTS bar
    arrow(62.0, 13.8, 62.0, 12.0, "", color="#0284C7")

    out = os.path.join(FIG_DIR, "fig1_system_architecture.png")
    fig.tight_layout(pad=0.4)
    fig.savefig(out, dpi=200, facecolor=fig.get_facecolor())
    plt.close(fig)
    print("[Chart] Saved", out)


def draw_fig2_mfcc_pipeline(sr, clean, res_clean, speech_mask, metrics):
    t = np.arange(len(clean)) / sr
    emph = res_clean["emph"]

    fig, axes = plt.subplots(2, 2, figsize=(13.2, 8.2), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")
    fig.suptitle("MFCC 声学特征提取全流程算法验证（唤醒词：“电子科大”，16 kHz / 16-bit 单声道）",
                 fontsize=13.5, fontweight="bold", color="#0F172A", y=0.98)

    # Panel 1: Original vs Pre-emphasized waveform
    ax = axes[0, 0]
    ax.plot(t, clean, lw=0.75, color="#2563EB", alpha=0.85, label="原始语音波形 x[n]")
    ax.plot(t, emph, lw=0.65, color="#EA580C", alpha=0.78, label="预加重后 y[n] = x[n] - 0.97x[n-1]")
    ax.set_title(f"(a) 时域波形与一阶高通预加重（高频/低频比提升 +{metrics['pre_emphasis_boost_db']:.1f} dB）",
                 fontsize=10.5, fontweight="bold")
    ax.set_xlabel("时间 (s)")
    ax.set_ylabel("归一化幅值")
    ax.set_xlim(0, 2.0)
    ax.grid(True, alpha=0.25, ls="--")
    ax.legend(loc="upper right", fontsize=8.5, framealpha=0.9)

    # Panel 2: Single active frame before & after Hamming window
    ax = axes[0, 1]
    frame_energies = np.sum(res_clean["raw_frames"] ** 2, axis=1)
    peak_idx = int(np.argmax(frame_energies))
    n_idx = np.arange(res_clean["raw_frames"].shape[1])
    raw_f = res_clean["raw_frames"][peak_idx]
    win_f = res_clean["win_frames"][peak_idx]
    ham = res_clean["hamming"]
    scale_h = np.max(np.abs(raw_f)) * 1.05
    ax.plot(n_idx, raw_f, lw=1.0, color="#64748B", alpha=0.85, label="分帧原始段 (25 ms = 400 点)")
    ax.plot(n_idx, win_f, lw=1.15, color="#DC2626", label="汉明窗加窗后 (平滑两端抑制频谱泄露)")
    ax.plot(n_idx, ham * scale_h, lw=1.0, ls="--", color="#059669", alpha=0.85, label="汉明窗包络 w[n]")
    ax.plot(n_idx, -ham * scale_h, lw=1.0, ls="--", color="#059669", alpha=0.85)
    ax.set_title(f"(b) 语音活动帧分帧与汉明窗加窗效果（第 {peak_idx} 帧，帧移 10 ms）",
                 fontsize=10.5, fontweight="bold")
    ax.set_xlabel("帧内采样点序号 n (0 ~ 399)")
    ax.set_ylabel("幅值")
    ax.set_xlim(0, 399)
    ax.grid(True, alpha=0.25, ls="--")
    ax.legend(loc="upper right", fontsize=8.2, framealpha=0.9)

    # Panel 3: 26-channel Mel triangular filterbank
    ax = axes[1, 0]
    freqs = np.linspace(0, sr / 2.0, res_clean["fbank"].shape[1])
    cmap = plt.cm.turbo(np.linspace(0.08, 0.92, res_clean["fbank"].shape[0]))
    for m in range(res_clean["fbank"].shape[0]):
        ax.plot(freqs, res_clean["fbank"][m], lw=1.05, color=cmap[m])
    ax.set_title("(c) 26 通道梅尔三角滤波器组（低频密集、高频稀疏，模拟人耳非线性听觉）",
                 fontsize=10.5, fontweight="bold")
    ax.set_xlabel("物理频率 (Hz)")
    ax.set_ylabel("滤波器幅度响应")
    ax.set_xlim(0, sr / 2.0)
    ax.set_ylim(0, 1.08)
    ax.grid(True, alpha=0.25, ls="--")
    ax.annotate("人耳对低频敏感\n滤波器密集分布", xy=(900, 0.95), xytext=(2200, 0.84),
                fontsize=8.3, color="#1E3A8A",
                bbox=dict(boxstyle="round,pad=0.25", fc="#FFFFFF", ec="#93C5FD", alpha=0.92),
                arrowprops=dict(arrowstyle="->", color="#1E3A8A", lw=1.1))
    ax.annotate("高频分辨力下降\n滤波器带宽拉宽", xy=(6300, 0.92), xytext=(4200, 0.56),
                fontsize=8.3, color="#9A3412",
                bbox=dict(boxstyle="round,pad=0.25", fc="#FFFFFF", ec="#FDBA74", alpha=0.92),
                arrowprops=dict(arrowstyle="->", color="#9A3412", lw=1.1))

    # Panel 4: MFCC Heatmap (C1..C12)
    ax = axes[1, 1]
    mfcc_vis = res_clean["mfcc"][:, 1:].T  # 12 x T
    dur = len(clean) / sr
    im = ax.imshow(mfcc_vis, aspect="auto", origin="lower", cmap="magma",
                   extent=[0, dur, 1, 12], interpolation="nearest")
    ax.set_title("(d) 12 维 MFCC 倒谱系数热力图（C1 ~ C12，剔除直流能量项 C0）",
                 fontsize=10.5, fontweight="bold")
    ax.set_xlabel("时间 (s)（帧移 10 ms，共 {} 帧）".format(res_clean["mfcc"].shape[0]))
    ax.set_ylabel("MFCC 系数维数")
    ax.set_yticks(range(1, 13))
    cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cb.set_label("倒谱幅值", fontsize=8.5)

    # Mark speech start/end bounds
    sp_idx = np.where(speech_mask)[0]
    if len(sp_idx) > 0:
        t0, t1 = sp_idx[0] / sr, sp_idx[-1] / sr
        ax.axvline(t0, color="#38BDF8", ls="--", lw=1.1)
        ax.axvline(t1, color="#38BDF8", ls="--", lw=1.1)
        ax.text((t0 + t1) / 2, 11.2, "有效唤醒词段：“电-子-科-大”",
                ha="center", va="center", fontsize=8.5, color="#FFFFFF", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.22", fc="#0F172A", ec="#38BDF8", alpha=0.82))

    fig.tight_layout(rect=[0, 0, 1, 0.95])
    out = os.path.join(FIG_DIR, "fig2_mfcc_pipeline.png")
    fig.savefig(out, dpi=200)
    plt.close(fig)
    print("[Chart] Saved", out)


def draw_fig3_antinoise(sr, clean, noisy, denoised, res_clean, res_noisy, res_den, metrics):
    t = np.arange(len(clean)) / sr
    dur = len(clean) / sr

    fig, axes = plt.subplots(3, 3, figsize=(14.2, 9.2), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")
    fig.suptitle("强噪声环境下抗噪处理前后的时域、Log-Mel 语谱与 MFCC 特征对比（“电子科大”，SNR = 5.0 dB 环境底噪）",
                 fontsize=13.2, fontweight="bold", color="#0F172A", y=0.985)

    cols = [
        ("① 纯净参考语音 (Clean)", clean, res_clean, "#2563EB"),
        (f"② 含噪原始麦输入 (RAW, SNR={metrics['snr_in_speech_db']:.1f} dB)", noisy, res_noisy, "#DC2626"),
        (f"③ 谱降噪后输出 (Denoised, SNR={metrics['snr_out_speech_db']:.1f} dB)", denoised, res_den, "#059669"),
    ]

    # Shared color scales for fair visual comparison across the 3 columns
    lm_vmin = -18.5
    lm_vmax = float(np.percentile(res_clean["log_mel"], 99.5))
    mc_vmin = float(np.percentile(res_clean["mfcc"][:, 1:], 2))
    mc_vmax = float(np.percentile(res_clean["mfcc"][:, 1:], 98))

    im1_ref, im2_ref = None, None
    for c_idx, (title, sig, res, color) in enumerate(cols):
        # Row 0: Time-domain waveform
        ax0 = axes[0, c_idx]
        ax0.plot(t, sig, lw=0.65, color=color)
        ax0.set_title(title, fontsize=10.2, fontweight="bold", color="#0F172A")
        ax0.set_xlim(0, dur)
        ax0.set_ylim(-1.02, 1.02)
        ax0.grid(True, alpha=0.25, ls="--")
        if c_idx == 0:
            ax0.set_ylabel("时域归一化幅值", fontsize=9.2)

        # Row 1: Log-Mel Spectrogram
        ax1 = axes[1, c_idx]
        im1 = ax1.imshow(res["log_mel"].T, aspect="auto", origin="lower", cmap="inferno",
                         extent=[0, dur, 1, 26], vmin=lm_vmin, vmax=lm_vmax, interpolation="nearest")
        ax1.set_title("Log-Mel 对数梅尔语谱图 (26 通道)", fontsize=9.5)
        if c_idx == 0:
            ax1.set_ylabel("梅尔通道号", fontsize=9.2)
        im1_ref = im1

        # Row 2: MFCC Heatmap (C1..C12)
        ax2 = axes[2, c_idx]
        im2 = ax2.imshow(res["mfcc"][:, 1:].T, aspect="auto", origin="lower", cmap="viridis",
                         extent=[0, dur, 1, 12], vmin=mc_vmin, vmax=mc_vmax, interpolation="nearest")
        ax2.set_title("MFCC 特征热力图 (C1 ~ C12)", fontsize=9.5)
        ax2.set_xlabel("时间 (s)", fontsize=9.2)
        ax2.set_yticks([1, 3, 6, 9, 12])
        if c_idx == 0:
            ax2.set_ylabel("MFCC 维数", fontsize=9.2)
        im2_ref = im2

    # Summary metrics footer banner
    summary = (
        f"定量对比指标  |  语音段 SNR: {metrics['snr_in_speech_db']:.2f} dB → {metrics['snr_out_speech_db']:.2f} dB "
        f"(提升 +{metrics['snr_gain_speech_db']:.2f} dB)  |  "
        f"静默段底噪抑制: -{metrics['silence_attenuation_db']:.2f} dB  |  "
        f"语音段 MFCC 余弦相似度: {metrics['mfcc_cos_sim_noisy_speech']:.4f} → {metrics['mfcc_cos_sim_denoised_speech']:.4f}  |  "
        f"MFCC 欧氏距离误差: {metrics['mfcc_l2_noisy_speech']:.2f} → {metrics['mfcc_l2_denoised_speech']:.2f}"
    )
    fig.text(0.49, 0.015, summary, ha="center", va="center", fontsize=9.2, fontweight="bold",
             color="#0F172A",
             bbox=dict(boxstyle="round,pad=0.4", fc="#F1F5F9", ec="#94A3B8", lw=1.0))

    fig.subplots_adjust(left=0.055, right=0.905, top=0.92, bottom=0.085, wspace=0.14, hspace=0.34)
    # Dedicated external colorbars cleanly aligned to row 1 and row 2
    p1 = axes[1, 2].get_position()
    cax1 = fig.add_axes([0.92, p1.y0, 0.014, p1.height])
    fig.colorbar(im1_ref, cax=cax1, label="对数能量")

    p2 = axes[2, 2].get_position()
    cax2 = fig.add_axes([0.92, p2.y0, 0.014, p2.height])
    fig.colorbar(im2_ref, cax=cax2, label="倒谱系数")
    out = os.path.join(FIG_DIR, "fig3_antinoise_mfcc_comparison.png")
    fig.savefig(out, dpi=200)
    plt.close(fig)
    print("[Chart] Saved", out)


def draw_fig4_dual_themes():
    """Render clean 2-row x 4-col showcase of the TWO implemented OLED themes (Theme B + Theme C)."""
    styles = [
        ("主题 B：赛博声学仪表 (UI_THEME_CYBER · 开机默认)",
         "64 点实时示波器 + 18 段 VU 电平表 + 旋转声学雷达 + dB 刻度分段 LED 频谱 + 圆形计时仪表盘",
         [oled_prev.style_b_idle(), oled_prev.style_b_awake(), oled_prev.style_b_spectrum(), oled_prev.style_b_timer()]),
        ("主题 C：极简 AI 流体球 (UI_THEME_ORB · 语音“切换主题”实时切换)",
         "Bayer 点阵呼吸球 + 双星轨道 + 三层旋转 Siri 声波花瓣 + 抖动山脊频谱 + 30 点 Nothing OS 计时环",
         [oled_prev.style_c_idle(), oled_prev.style_c_awake(), oled_prev.style_c_spectrum(), oled_prev.style_c_timer()]),
    ]
    col_labels = ["1. 待机主页 (Idle)", "2. 唤醒聆听 (Awake)", "3. 实时频谱 (NS / RAW)", "4. 专注计时 (Timer)"]

    scale = 2
    tile_w, tile_h = oled_prev.W * scale + 16, oled_prev.H * scale + 16
    margin_x, margin_y = 28, 22
    col_gap = 18
    row_hdr = 52
    row_gap = 22
    top_banner = 88

    canvas_w = margin_x * 2 + tile_w * 4 + col_gap * 3
    canvas_h = top_banner + 14 + len(styles) * (row_hdr + tile_h + row_gap) + margin_y

    canvas = Image.new("RGB", (canvas_w, canvas_h), (12, 16, 24))
    d = ImageDraw.Draw(canvas)

    f_title = oled_prev.load_cn_font(23)
    f_sub = oled_prev.load_cn_font(14)
    f_row = oled_prev.load_cn_font(17)
    f_desc = oled_prev.load_cn_font(13)
    f_col = oled_prev.load_cn_font(14)

    d.text((margin_x, 16), "ESP32-P4  50 FPS 双主题 128×64 OLED 界面展示（1:1 真实单色像素帧缓冲）",
           fill=(238, 246, 255), font=f_title)
    d.text((margin_x, 48), "支持语音指令“切换主题”或串口按键 m 无缝水平滑屏切换 · 400 kHz I2C 脏区间差分刷新",
           fill=(145, 175, 205), font=f_sub)

    for c_idx, lbl in enumerate(col_labels):
        cx = margin_x + c_idx * (tile_w + col_gap)
        d.text((cx + 8, top_banner - 12), lbl, fill=(115, 220, 245), font=f_col)

    y_cur = top_banner + 18
    for title, desc, imgs in styles:
        d.rounded_rectangle([margin_x - 10, y_cur - 6, canvas_w - margin_x + 10, y_cur + row_hdr + tile_h + 6],
                            radius=12, fill=(20, 26, 38), outline=(48, 60, 82), width=1)
        d.text((margin_x + 4, y_cur + 2), title, fill=(245, 250, 255), font=f_row)
        d.text((margin_x + 4, y_cur + 26), desc, fill=(158, 180, 208), font=f_desc)

        for c_idx, bw in enumerate(imgs):
            tile = oled_prev.render_oled_tile(bw, scale=scale)
            tx = margin_x + c_idx * (tile_w + col_gap)
            ty = y_cur + row_hdr
            canvas.paste(tile, (tx, ty))

        y_cur += row_hdr + tile_h + row_gap

    out = os.path.join(FIG_DIR, "fig4_oled_dual_themes.png")
    canvas.save(out)
    print(f"[Chart] Saved {out} ({canvas.size[0]}x{canvas.size[1]})")


def main():
    sr, clean, noisy, denoised, res_clean, res_noisy, res_den, speech_mask, _, metrics = prepare_samples()
    draw_fig1_architecture()
    draw_fig2_mfcc_pipeline(sr, clean, res_clean, speech_mask, metrics)
    draw_fig3_antinoise(sr, clean, noisy, denoised, res_clean, res_noisy, res_den, metrics)
    draw_fig4_dual_themes()


if __name__ == "__main__":
    main()
