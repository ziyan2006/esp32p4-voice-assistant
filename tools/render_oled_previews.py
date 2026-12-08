#!/usr/bin/env python3
"""
Generate pixel-accurate 1-bit 128x64 OLED animation style previews (4 styles x 4 states)
for ESP32-P4 Voice Interaction Terminal.
"""
import math
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 128, 64


class OLED1Bit:
    """Exact 128x64 1-bit framebuffer simulator matching our C oled_ui.c primitives."""

    def __init__(self):
        self.img = Image.new("1", (W, H), 0)
        self.d = ImageDraw.Draw(self.img)

    def px(self, x, y, on=1):
        if 0 <= x < W and 0 <= y < H:
            self.img.putpixel((int(x), int(y)), 1 if on else 0)

    def hline(self, x, y, w, on=1):
        if w > 0:
            self.d.line([(x, y), (x + w - 1, y)], fill=1 if on else 0)

    def vline(self, x, y, h, on=1):
        if h > 0:
            self.d.line([(x, y), (x, y + h - 1)], fill=1 if on else 0)

    def line(self, x0, y0, x1, y1, on=1):
        self.d.line([(x0, y0), (x1, y1)], fill=1 if on else 0)

    def rect(self, x, y, w, h, fill=True, on=1):
        if w <= 0 or h <= 0:
            return
        if fill:
            self.d.rectangle([x, y, x + w - 1, y + h - 1], fill=1 if on else 0)
        else:
            self.d.rectangle([x, y, x + w - 1, y + h - 1], outline=1 if on else 0)

    def rrect(self, x, y, w, h, r, fill=True, on=1):
        if w <= 0 or h <= 0:
            return
        if fill:
            self.d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=r, fill=1 if on else 0)
        else:
            self.d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=r, outline=1 if on else 0)

    def circle(self, cx, cy, r, fill=True, on=1):
        if fill:
            self.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=1 if on else 0)
        else:
            self.d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=1 if on else 0)

    def arc(self, cx, cy, r, start, end, width=1, on=1):
        self.d.arc([cx - r, cy - r, cx + r, cy + r], start=start, end=end, fill=1 if on else 0, width=width)

    def text_px(self, x, y, s, scale=1, on=1):
        # Use tiny crisp 5x7 font matching our C driver
        for ch in s:
            glyph = FONT5X7.get(ch, FONT5X7["?"])
            for col in range(5):
                bits = glyph[col]
                for row in range(7):
                    if bits & (1 << row):
                        for sy in range(scale):
                            for sx in range(scale):
                                self.px(x + col * scale + sx, y + row * scale + sy, on)
            x += 6 * scale


# Minimal 5x7 ASCII font (same as oled_ui.c)
FONT5X7 = {
    " ": [0x00, 0x00, 0x00, 0x00, 0x00], "!": [0x00, 0x00, 0x5F, 0x00, 0x00],
    "%": [0x23, 0x13, 0x08, 0x64, 0x62], "(": [0x00, 0x1C, 0x22, 0x41, 0x00],
    ")": [0x00, 0x41, 0x22, 0x1C, 0x00], "-": [0x08, 0x08, 0x08, 0x08, 0x08],
    ".": [0x00, 0x60, 0x60, 0x00, 0x00], "/": [0x20, 0x10, 0x08, 0x04, 0x02],
    "0": [0x3E, 0x51, 0x49, 0x45, 0x3E], "1": [0x00, 0x42, 0x7F, 0x40, 0x00],
    "2": [0x42, 0x61, 0x51, 0x49, 0x46], "3": [0x21, 0x41, 0x45, 0x4B, 0x31],
    "4": [0x18, 0x14, 0x12, 0x7F, 0x10], "5": [0x27, 0x45, 0x45, 0x45, 0x39],
    "6": [0x3C, 0x4A, 0x49, 0x49, 0x30], "7": [0x01, 0x71, 0x09, 0x05, 0x03],
    "8": [0x36, 0x49, 0x49, 0x49, 0x36], "9": [0x06, 0x49, 0x49, 0x29, 0x1E],
    ":": [0x00, 0x36, 0x36, 0x00, 0x00], "?": [0x02, 0x01, 0x51, 0x09, 0x06],
    "A": [0x7E, 0x11, 0x11, 0x11, 0x7E], "B": [0x7F, 0x49, 0x49, 0x49, 0x36],
    "C": [0x3E, 0x41, 0x41, 0x41, 0x22], "D": [0x7F, 0x41, 0x41, 0x22, 0x1C],
    "E": [0x7F, 0x49, 0x49, 0x49, 0x41], "F": [0x7F, 0x09, 0x09, 0x09, 0x01],
    "G": [0x3E, 0x41, 0x49, 0x49, 0x7A], "H": [0x7F, 0x08, 0x08, 0x08, 0x7F],
    "I": [0x00, 0x41, 0x7F, 0x41, 0x00], "J": [0x20, 0x40, 0x41, 0x3F, 0x01],
    "K": [0x7F, 0x08, 0x14, 0x22, 0x41], "L": [0x7F, 0x40, 0x40, 0x40, 0x40],
    "M": [0x7F, 0x02, 0x0C, 0x02, 0x7F], "N": [0x7F, 0x04, 0x08, 0x10, 0x7F],
    "O": [0x3E, 0x41, 0x41, 0x41, 0x3E], "P": [0x7F, 0x09, 0x09, 0x09, 0x06],
    "Q": [0x3E, 0x41, 0x51, 0x21, 0x5E], "R": [0x7F, 0x09, 0x19, 0x29, 0x46],
    "S": [0x46, 0x49, 0x49, 0x49, 0x31], "T": [0x01, 0x01, 0x7F, 0x01, 0x01],
    "U": [0x3F, 0x40, 0x40, 0x40, 0x3F], "V": [0x1F, 0x20, 0x40, 0x20, 0x1F],
    "W": [0x3F, 0x40, 0x38, 0x40, 0x3F], "X": [0x63, 0x14, 0x08, 0x14, 0x63],
    "Y": [0x07, 0x08, 0x70, 0x08, 0x07], "Z": [0x61, 0x51, 0x49, 0x45, 0x43],
    "[": [0x00, 0x7F, 0x41, 0x41, 0x00], "]": [0x00, 0x41, 0x41, 0x7F, 0x00],
    "a": [0x20, 0x54, 0x54, 0x54, 0x78], "b": [0x7F, 0x48, 0x44, 0x44, 0x38],
    "c": [0x38, 0x44, 0x44, 0x44, 0x20], "d": [0x38, 0x44, 0x44, 0x48, 0x7F],
    "e": [0x38, 0x54, 0x54, 0x54, 0x18], "f": [0x08, 0x7E, 0x09, 0x01, 0x02],
    "g": [0x0C, 0x52, 0x52, 0x52, 0x3E], "h": [0x7F, 0x08, 0x04, 0x04, 0x78],
    "i": [0x00, 0x44, 0x7D, 0x40, 0x00], "k": [0x7F, 0x10, 0x28, 0x44, 0x00],
    "l": [0x00, 0x41, 0x7F, 0x40, 0x00], "m": [0x7C, 0x04, 0x18, 0x04, 0x78],
    "n": [0x7C, 0x08, 0x04, 0x04, 0x78], "o": [0x38, 0x44, 0x44, 0x44, 0x38],
    "p": [0x7C, 0x14, 0x14, 0x14, 0x08], "r": [0x7C, 0x08, 0x04, 0x04, 0x08],
    "s": [0x48, 0x54, 0x54, 0x54, 0x20], "t": [0x04, 0x3F, 0x44, 0x40, 0x20],
    "u": [0x3C, 0x40, 0x40, 0x20, 0x7C], "v": [0x1C, 0x20, 0x40, 0x20, 0x1C],
    "w": [0x3C, 0x40, 0x30, 0x40, 0x3C], "x": [0x44, 0x28, 0x10, 0x28, 0x44],
    "y": [0x0C, 0x50, 0x50, 0x50, 0x3C], "z": [0x44, 0x64, 0x54, 0x4C, 0x44],
}


# ---------------- STYLE A: Vector / Emo Bot Pro ----------------
def style_a_idle():
    o = OLED1Bit()
    # Full-screen immersive cute rounded eyes (no rigid top bar)
    o.rrect(22, 13, 30, 28, 9, True, 1)
    o.rrect(76, 13, 30, 28, 9, True, 1)
    # Double sparkle highlights
    o.circle(31, 21, 3, True, 0)
    o.px(38, 25, 0); o.px(39, 25, 0); o.px(38, 26, 0); o.px(39, 26, 0)
    o.circle(85, 21, 3, True, 0)
    o.px(92, 25, 0); o.px(93, 25, 0); o.px(92, 26, 0); o.px(93, 26, 0)
    # Tiny cute cat mouth
    o.arc(60, 44, 4, 0, 180, 1, 1)
    o.arc(68, 44, 4, 0, 180, 1, 1)
    # Subtle breathing dots + corner volume
    for i in range(5):
        r = 1 if i == 2 else 0
        o.circle(48 + i * 8, 58, r, True, 1)
    o.text_px(2, 1, "NS", 1, 1)
    o.text_px(108, 1, "V72", 1, 1)
    return o.img


def style_a_awake():
    o = OLED1Bit()
    # Happy squinting arc eyes + cheek blush + acoustic ripples
    o.rrect(26, 12, 28, 26, 9, True, 1)
    o.rrect(74, 12, 28, 26, 9, True, 1)
    # Carve happy lower eyelids
    o.circle(40, 42, 16, True, 0)
    o.circle(88, 42, 16, True, 0)
    # Outer sound-wave brackets (( ... ))
    o.arc(22, 24, 12, 130, 230, 1, 1)
    o.arc(22, 24, 17, 135, 225, 1, 1)
    o.arc(106, 24, 12, -50, 50, 1, 1)
    o.arc(106, 24, 17, -45, 45, 1, 1)
    # Open happy mouth + voice ribbon
    o.arc(64, 38, 6, 0, 180, 2, 1)
    # Smooth bottom voice ribbon
    for x in range(14, 114):
        u = (x - 14) / 100.0
        env = math.sin(math.pi * u) ** 2
        y = int(round(55 + 6 * env * math.sin(u * 14.0)))
        o.px(x, y, 1)
        o.px(x, y - 1, 1)
    o.rrect(49, 1, 30, 9, 3, True, 1)
    o.text_px(53, 2, "12s", 1, 0)
    return o.img


def style_a_spectrum():
    o = OLED1Bit()
    # Mirror-symmetric center-expanding floating spectrum!
    o.rrect(2, 1, 36, 9, 3, True, 1)
    o.text_px(5, 2, "NS ON", 1, 0)
    o.text_px(48, 2, "MIRROR", 1, 1)
    o.text_px(96, 2, "LV:68", 1, 1)
    vals = [22, 40, 68, 88, 76, 95, 64, 82, 58, 72, 48, 60, 38, 46, 30, 20]
    cy = 37
    o.hline(2, cy, 124, 1)
    for b, v in enumerate(vals):
        h = int(v * 23 / 100)
        x = 2 + b * 8
        o.rrect(x, cy - h, 6, h * 2 + 1, 2, True, 1)
        # Floating symmetric peak dots
        ph = min(24, h + 3)
        o.hline(x + 1, cy - ph, 4, 1)
        o.hline(x + 1, cy + ph, 4, 1)
    return o.img


def style_a_timer():
    o = OLED1Bit()
    # Left animated hourglass + large rounded digits + dotted progress bar
    o.text_px(4, 2, "FOCUS", 1, 1)
    o.rrect(94, 1, 32, 9, 3, True, 1)
    o.text_px(98, 2, "RUN", 1, 0)
    # Hourglass icon on left
    o.hline(8, 17, 14, 1); o.hline(8, 41, 14, 1)
    o.line(9, 18, 15, 29, 1); o.line(21, 18, 15, 29, 1)
    o.line(9, 40, 15, 29, 1); o.line(21, 40, 15, 29, 1)
    o.rect(12, 21, 6, 4, True, 1)
    o.rect(11, 36, 8, 4, True, 1)
    o.px(15, 31, 1); o.px(15, 33, 1)
    # Big digits
    o.text_px(30, 19, "00:42", 3, 1)
    # Dotted pill progress bar
    o.rrect(8, 51, 112, 9, 4, False, 1)
    for x in range(12, 74, 4):
        o.rect(x, 53, 3, 5, True, 1)
    return o.img


# ---------------- STYLE B: Cyber Scope / Hi-Fi Instrument ----------------
def style_b_idle():
    o = OLED1Bit()
    # Instrument frame + live oscilloscope trace + VU meter bar
    o.rect(0, 0, 128, 64, False, 1)
    o.rect(0, 0, 128, 11, True, 1)
    o.text_px(4, 2, "UESTC ACOUSTIC", 1, 0)
    o.text_px(102, 2, "NS", 1, 0)
    # Scope grid
    for gx in range(16, 120, 16):
        for gy in range(15, 48, 4):
            o.px(gx, gy, 1)
    o.hline(4, 31, 120, 1)
    # Live oscilloscope waveform
    prev = (4, 31)
    for x in range(5, 124):
        y = int(round(31 + 10 * math.sin(x * 0.19) * math.sin((x - 4) * math.pi / 120)))
        o.line(prev[0], prev[1], x, y, 1)
        prev = (x, y)
    # Bottom VU bar
    o.hline(1, 50, 126, 1)
    o.text_px(4, 54, "VU", 1, 1)
    for i in range(18):
        if i < 11:
            o.rect(20 + i * 5, 53, 3, 7, True, 1)
        else:
            o.rect(20 + i * 5, 55, 3, 3, False, 1)
    o.text_px(111, 54, "OK", 1, 1)
    return o.img


def style_b_awake():
    o = OLED1Bit()
    o.rect(0, 0, 128, 64, False, 1)
    o.rect(0, 0, 128, 11, True, 1)
    o.text_px(4, 2, "RADAR VAD", 1, 0)
    o.text_px(94, 2, "12.0s", 1, 0)
    # Left radar pulse rings
    cx, cy = 28, 37
    o.circle(cx, cy, 18, False, 1)
    o.circle(cx, cy, 11, False, 1)
    o.circle(cx, cy, 4, True, 1)
    o.line(cx, cy, cx + 13, cy - 12, 1)
    # Right stacked telemetry + wave
    o.text_px(54, 16, "STATUS:AWAKE", 1, 1)
    o.text_px(54, 26, "AFE: NSNet2", 1, 1)
    o.rect(54, 37, 68, 21, False, 1)
    prev = (56, 47)
    for x in range(57, 120):
        u = (x - 56) / 64.0
        y = int(round(47 + 7 * math.sin(u * 18) * math.sin(math.pi * u)))
        o.line(prev[0], prev[1], x, y, 1)
        prev = (x, y)
    return o.img


def style_b_spectrum():
    o = OLED1Bit()
    # Pro Hi-Fi analyzer with dB scale ticks + peak markers + RAW/NS badge
    o.text_px(2, 1, "FFT", 1, 1)
    o.rrect(24, 0, 32, 9, 2, False, 1)
    o.text_px(29, 1, "RAW", 1, 1)
    o.text_px(64, 1, "8kHz", 1, 1)
    o.text_px(95, 1, "-18dB", 1, 1)
    o.hline(0, 10, 128, 1)
    # Left dB scale axis
    o.vline(12, 13, 47, 1)
    for tick_y in (14, 29, 44, 59):
        o.hline(9, tick_y, 3, 1)
    o.text_px(1, 12, "0", 1, 1)
    o.text_px(1, 54, "-", 1, 1)
    vals = [78, 86, 92, 74, 82, 68, 76, 88, 64, 70, 58, 66, 52, 60, 48, 42]
    for b, v in enumerate(vals):
        x = 15 + b * 7
        h = int(v * 44 / 100)
        for dy in range(0, h, 3):
            o.rect(x, 59 - dy - 1, 5, 2, True, 1)
        pk = min(45, h + 4)
        o.hline(x, 59 - pk, 5, 1)
    return o.img


def style_b_timer():
    o = OLED1Bit()
    o.rect(0, 0, 128, 64, False, 1)
    o.text_px(4, 3, "CHRONO", 1, 1)
    o.rrect(86, 2, 38, 9, 2, True, 1)
    o.text_px(90, 3, "FOCUS", 1, 0)
    o.hline(1, 12, 126, 1)
    # Left circular gauge arc + right bold digits
    cx, cy, r = 26, 38, 19
    o.circle(cx, cy, r, False, 1)
    o.arc(cx, cy, r - 3, -90, 150, 3, 1)
    o.text_px(16, 35, "68%", 1, 1)
    o.text_px(54, 22, "00:42", 2, 1)
    o.text_px(54, 44, "SAY:PAUSE", 1, 1)
    return o.img


# ---------------- STYLE C: AI Orb / Nothing OS Dot-Matrix ----------------
def style_c_idle():
    o = OLED1Bit()
    # Minimal dot-matrix breathing AI Orb + orbiting satellites
    cx, cy = 64, 29
    # Orbiting tilted ellipse
    for deg in range(0, 360, 8):
        a = math.radians(deg)
        ox = int(round(cx + 34 * math.cos(a)))
        oy = int(round(cy + 10 * math.sin(a) + 6 * math.cos(a) * 0.35))
        if deg % 16 == 0:
            o.px(ox, oy, 1)
    # Two satellites on orbit
    o.circle(cx + 31, cy - 3, 2, True, 1)
    o.circle(cx - 28, cy + 7, 1, True, 1)
    # Core Bayer-dithered glowing sphere (r=14)
    r = 14
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            dist = math.hypot(dx, dy)
            if dist <= r:
                # Bright center, dithered rim
                if dist < 6:
                    o.px(cx + dx, cy + dy, 1)
                elif dist < 11 and ((dx + dy) & 1) == 0:
                    o.px(cx + dx, cy + dy, 1)
                elif dist >= 12.8:
                    o.px(cx + dx, cy + dy, 1)
    o.text_px(22, 54, "UESTC AI ORB", 1, 1)
    return o.img


def style_c_awake():
    o = OLED1Bit()
    # Dynamic multi-lobe Siri sound-flower orb expanding with voice
    cx, cy = 64, 28
    for layer, base_r, amp, freq in [(0, 10, 2.5, 5), (1, 17, 4.5, 6), (2, 23, 3.0, 4)]:
        pts = []
        for deg in range(0, 361, 5):
            a = math.radians(deg)
            rr = base_r + amp * math.sin(freq * a + layer * 1.1)
            pts.append((int(round(cx + rr * math.cos(a))), int(round(cy + rr * math.sin(a)))))
        for i in range(len(pts) - 1):
            if layer < 2 or (i & 1) == 0:
                o.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 1)
    o.circle(cx, cy, 4, True, 1)
    o.rrect(32, 53, 64, 10, 4, True, 1)
    o.text_px(38, 55, "LISTENING", 1, 0)
    return o.img


def style_c_spectrum():
    o = OLED1Bit()
    # Smooth mountain-ridge polyline + Bayer dither gradient fill!
    o.text_px(2, 1, "SPECTRUM", 1, 1)
    o.rrect(88, 0, 38, 9, 4, True, 1)
    o.text_px(93, 1, "NS ON", 1, 0)
    vals = [18, 36, 62, 85, 72, 92, 78, 54, 68, 82, 60, 48, 64, 42, 28, 16]
    pts = [(4 + i * 8, 61 - int(v * 46 / 100)) for i, v in enumerate(vals)]
    # Dithered fill under curve
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        for x in range(x0, x1 + 1):
            t = (x - x0) / max(1, (x1 - x0))
            yt = int(round(y0 + (y1 - y0) * t))
            o.px(x, yt, 1)
            o.px(x, yt + 1, 1)
            for y in range(yt + 2, 62):
                depth = y - yt
                if depth < 10 and ((x + y) & 1) == 0:
                    o.px(x, y, 1)
                elif depth >= 10 and (x % 2 == 0) and (y % 2 == 0):
                    o.px(x, y, 1)
    # Bright nodes on peaks
    for px, py in pts[::2]:
        o.circle(px, py, 1, True, 1)
    o.hline(2, 62, 124, 1)
    return o.img


def style_c_timer():
    o = OLED1Bit()
    # Nothing-OS dot-matrix style ring + minimal time
    cx, cy = 96, 32
    for deg in range(0, 360, 12):
        a = math.radians(deg - 90)
        x = int(round(cx + 22 * math.cos(a)))
        y = int(round(cy + 22 * math.sin(a)))
        o.circle(x, y, 2 if deg < 240 else 0, True, 1)
    o.text_px(86, 29, "70%", 1, 1)
    o.text_px(8, 18, "00:42", 2, 1)
    o.text_px(8, 38, "FOCUS", 1, 1)
    o.hline(8, 48, 52, 1)
    o.text_px(8, 52, "NS ACTIVE", 1, 1)
    return o.img


# ---------------- STYLE D: Pixel Buddy / Flipper-Zero Style ----------------
def draw_pixel_bot(o, x, y, happy=False, dj=False):
    # Headphone band
    o.arc(x + 12, y + 7, 13, 180, 360, 1, 1)
    o.rect(x - 2, y + 5, 3, 8, True, 1)
    o.rect(x + 24, y + 5, 3, 8, True, 1)
    # Head box
    o.rrect(x + 1, y + 2, 23, 17, 4, False, 1)
    if happy:
        # ^  ^ eyes
        o.line(x + 5, y + 10, x + 8, y + 7, 1); o.line(x + 8, y + 7, x + 11, y + 10, 1)
        o.line(x + 14, y + 10, x + 17, y + 7, 1); o.line(x + 17, y + 7, x + 20, y + 10, 1)
        o.arc(x + 12, y + 12, 3, 0, 180, 1, 1)
    elif dj:
        # Cool shades!
        o.rect(x + 4, y + 7, 7, 4, True, 1)
        o.rect(x + 14, y + 7, 7, 4, True, 1)
        o.hline(x + 11, y + 8, 3, 1)
        o.hline(x + 9, y + 14, 7, 1)
    else:
        o.rect(x + 6, y + 7, 3, 4, True, 1)
        o.rect(x + 16, y + 7, 3, 4, True, 1)
        o.hline(x + 10, y + 14, 5, 1)
    # Body
    o.rrect(x + 5, y + 20, 15, 12, 3, False, 1)
    o.rect(x + 9, y + 23, 7, 5, True, 1)
    # Arms
    if happy:
        o.line(x + 5, y + 22, x, y + 16, 1)
        o.line(x + 20, y + 22, x + 25, y + 16, 1)
    else:
        o.line(x + 5, y + 23, x + 1, y + 28, 1)
        o.line(x + 20, y + 23, x + 24, y + 28, 1)
    # Feet
    o.rect(x + 7, y + 32, 4, 3, True, 1)
    o.rect(x + 14, y + 32, 4, 3, True, 1)


def style_d_idle():
    o = OLED1Bit()
    o.text_px(2, 1, "P4 BUDDY", 1, 1)
    o.text_px(96, 1, "V72", 1, 1)
    o.hline(0, 10, 128, 1)
    draw_pixel_bot(o, 18, 18, happy=False)
    # Speech bubble
    o.rrect(52, 16, 70, 22, 4, False, 1)
    o.line(52, 28, 47, 31, 1); o.line(52, 32, 47, 31, 1)
    o.text_px(58, 20, "Say:", 1, 1)
    o.text_px(58, 29, "DianZiKeDa", 1, 1)
    # Desk ground line + music note
    o.hline(4, 54, 120, 1)
    o.text_px(56, 56, "STANDBY", 1, 1)
    return o.img


def style_d_awake():
    o = OLED1Bit()
    o.rrect(2, 0, 40, 9, 2, True, 1)
    o.text_px(6, 1, "AWAKE", 1, 0)
    o.text_px(102, 1, "14s", 1, 1)
    o.hline(0, 10, 128, 1)
    draw_pixel_bot(o, 51, 17, happy=True)
    # Left/right sound sparks
    o.text_px(18, 22, "((", 1, 1)
    o.text_px(96, 22, "))", 1, 1)
    o.rrect(24, 53, 80, 10, 3, True, 1)
    o.text_px(32, 55, "HI! SPEAK!", 1, 0)
    return o.img


def style_d_spectrum():
    o = OLED1Bit()
    o.text_px(2, 1, "DJ MODE", 1, 1)
    o.rrect(88, 0, 38, 9, 3, True, 1)
    o.text_px(93, 1, "NS ON", 1, 0)
    o.hline(0, 10, 128, 1)
    # Pixel DJ bot on left + 11 bouncing bars on right!
    draw_pixel_bot(o, 6, 20, dj=True)
    vals = [42, 74, 92, 65, 86, 58, 78, 46, 62, 38, 50]
    for i, v in enumerate(vals):
        h = int(v * 44 / 100)
        x = 40 + i * 8
        o.rrect(x, 60 - h, 6, h, 1, True, 1)
        o.hline(x, max(13, 60 - h - 3), 6, 1)
    return o.img


def style_d_timer():
    o = OLED1Bit()
    o.text_px(2, 1, "POMODORO", 1, 1)
    o.rrect(92, 0, 34, 9, 2, True, 1)
    o.text_px(97, 1, "RUN", 1, 0)
    o.hline(0, 10, 128, 1)
    # Cute pixel tomato clock on left
    o.circle(20, 34, 12, False, 1)
    o.circle(20, 34, 10, False, 1)
    o.line(20, 34, 20, 27, 1); o.line(20, 34, 25, 34, 1)
    o.line(16, 20, 20, 22, 1); o.line(24, 20, 20, 22, 1)
    o.text_px(40, 22, "00:42", 2, 1)
    o.rrect(40, 44, 80, 9, 4, False, 1)
    o.rrect(42, 46, 52, 5, 2, True, 1)
    return o.img


def render_oled_tile(bw_img: Image.Image, scale: int = 2) -> Image.Image:
    """Render 1-bit 128x64 image as realistic glowing cyan-white OLED screen with bezel."""
    pad = 8
    sw, sh = W * scale, H * scale
    tile = Image.new("RGB", (sw + pad * 2, sh + pad * 2), (16, 20, 28))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle([0, 0, sw + pad * 2 - 1, sh + pad * 2 - 1], radius=10,
                        fill=(10, 13, 18), outline=(56, 68, 86), width=2)
    d.rectangle([pad - 2, pad - 2, pad + sw + 1, pad + sh + 1], fill=(3, 6, 10), outline=(28, 36, 48))

    px_src = bw_img.load()
    px_dst = tile.load()
    for y in range(H):
        for x in range(W):
            on = px_src[x, y] != 0
            # Realistic SSD1306 ice-blue/white phosphor + subtle pixel pitch
            col = (145, 240, 255) if on else (6, 12, 18)
            dim = (95, 195, 220) if on else (4, 8, 12)
            for sy in range(scale):
                for sx in range(scale):
                    c = col if (sx == 0 and sy == 0) else dim
                    px_dst[pad + x * scale + sx, pad + y * scale + sy] = c
    return tile


def load_cn_font(size: int):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def main():
    styles = [
        ("方案 A：灵动桌宠 · 矢量萌眼 (Vector / Emo Bot)",
         "全屏沉浸高光大眼 + 笑眼声波 + 居中镜像频谱 + 旋转沙漏计时",
         [style_a_idle(), style_a_awake(), style_a_spectrum(), style_a_timer()]),
        ("方案 B：赛博声学仪表 · 极客示波器 (最契合声学课设)",
         "实时示波器 + VU电平表 + 雷达VAD + 带dB刻度专业频谱 + 环形计时仪表",
         [style_b_idle(), style_b_awake(), style_b_spectrum(), style_b_timer()]),
        ("方案 C：极简流体球 · AI 点阵内核 (Siri / Nothing OS)",
         "点阵呼吸轨道球 + 多瓣声波花环 + 山峰渐变阴影频谱 + 点阵圆环计时",
         [style_c_idle(), style_c_awake(), style_c_spectrum(), style_c_timer()]),
        ("方案 D：像素风桌面小精灵 (Flipper / 复古掌机)",
         "戴耳机像素小机器人 + 对话气泡 + DJ打碟频谱 + 像素番茄钟",
         [style_d_idle(), style_d_awake(), style_d_spectrum(), style_d_timer()]),
    ]
    col_labels = ["1. 待机主页 (Idle)", "2. 唤醒聆听 (Awake)", "3. 频谱模式 (NS / RAW)", "4. 专注计时 (Timer)"]

    scale = 2
    tile_w, tile_h = W * scale + 16, H * scale + 16
    margin_x, margin_y = 28, 24
    col_gap = 18
    row_hdr = 52
    row_gap = 22
    top_banner = 92

    canvas_w = margin_x * 2 + tile_w * 4 + col_gap * 3
    canvas_h = top_banner + 16 + len(styles) * (row_hdr + tile_h + row_gap) + margin_y

    canvas = Image.new("RGB", (canvas_w, canvas_h), (12, 15, 22))
    d = ImageDraw.Draw(canvas)

    f_title = load_cn_font(24)
    f_sub = load_cn_font(15)
    f_row = load_cn_font(18)
    f_desc = load_cn_font(13)
    f_col = load_cn_font(14)

    d.text((margin_x, 18), "ESP32-P4  128x64 I2C OLED 动画风格预选方案（1:1 真实单色像素仿真 · 50 FPS）",
           fill=(235, 245, 255), font=f_title)
    d.text((margin_x, 50), "所有方案均为 1-bit 单色逐像素仿真（实机显示效果与预览图完全一致），支持混搭不同页面的风格！",
           fill=(140, 165, 195), font=f_sub)

    for c_idx, lbl in enumerate(col_labels):
        cx = margin_x + c_idx * (tile_w + col_gap)
        d.text((cx + 8, top_banner - 10), lbl, fill=(120, 215, 240), font=f_col)

    y_cur = top_banner + 22
    for title, desc, imgs in styles:
        d.rounded_rectangle([margin_x - 10, y_cur - 6, canvas_w - margin_x + 10, y_cur + row_hdr + tile_h + 6],
                            radius=12, fill=(20, 25, 36), outline=(44, 54, 72), width=1)
        d.text((margin_x + 4, y_cur + 2), title, fill=(245, 250, 255), font=f_row)
        d.text((margin_x + 4, y_cur + 26), desc, fill=(155, 175, 200), font=f_desc)

        for c_idx, bw in enumerate(imgs):
            tile = render_oled_tile(bw, scale=scale)
            tx = margin_x + c_idx * (tile_w + col_gap)
            ty = y_cur + row_hdr
            canvas.paste(tile, (tx, ty))

        y_cur += row_hdr + tile_h + row_gap

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "oled_style_previews.png")
    canvas.save(out_path)
    print(f"SAVED: {out_path} ({canvas.size[0]}x{canvas.size[1]})")


if __name__ == "__main__":
    main()
