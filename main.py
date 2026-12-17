#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

A deterministic, standard-library-only renderer.  The scene is painted with
scanline spans on a 2x supersampled canvas, box-downsampled to 1024x1024,
finished with a soft vignette and a whisper of dither, and written as a PNG
by hand (zlib + struct).  No third-party packages, no fonts, no assets:
the lettering is a small stroke font defined below.
"""
import math
import os
import struct
import zlib

SS = 2                      # supersample factor
W = 1024 * SS
H = 1024 * SS
buf = bytearray(W * H * 3)


def C(hexstr):
    h = hexstr.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


_TABLES = {}


def _blend_table(src_times_alpha, ia):
    key = (src_times_alpha, ia)
    t = _TABLES.get(key)
    if t is None:
        t = bytes((src_times_alpha + d * ia) // 255 for d in range(256))
        _TABLES[key] = t
    return t


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t + 0.5) for i in range(3))


def _span(y, x0, x1, col, alpha=255):
    """Fill one horizontal span (canvas pixels)."""
    if y < 0 or y >= H:
        return
    if x0 < 0:
        x0 = 0
    if x1 >= W:
        x1 = W - 1
    if x1 < x0:
        return
    base = (y * W + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        buf[base:base + n * 3] = bytes(col) * n
    elif alpha > 0:
        # blend via per-channel translate tables (C speed, exact same math)
        ia = 255 - alpha
        end = base + n * 3
        for c in range(3):
            src = col[c] * alpha
            table = _blend_table(src, ia)
            buf[base + c:end:3] = bytes(buf[base + c:end:3]).translate(table)


def rect(x, y, w, h, col, alpha=255):
    x0, x1 = int(x * SS), int((x + w) * SS) - 1
    for yy in range(int(y * SS), int((y + h) * SS)):
        _span(yy, x0, x1, col, alpha)


def ellipse(cx, cy, rx, ry, col, alpha=255):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    y0, y1 = int(cy - ry), int(cy + ry)
    for yy in range(y0, y1 + 1):
        t = (yy - cy) / ry
        if t < -1 or t > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        _span(yy, int(cx - dx), int(cx + dx), col, alpha)


def polygon(pts, col, alpha=255):
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    y0, y1 = int(min(ys)), int(max(ys))
    n = len(p)
    for yy in range(y0, y1 + 1):
        xs = []
        for i in range(n):
            x1, y1e = p[i]
            x2, y2e = p[(i + 1) % n]
            if (y1e <= yy < y2e) or (y2e <= yy < y1e):
                xs.append(x1 + (yy - y1e) * (x2 - x1) / (y2e - y1e))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(yy, int(xs[i]), int(xs[i + 1]), col, alpha)


def capsule(x1, y1, x2, y2, r, col, alpha=255):
    dx, dy = x2 - x1, y2 - y1
    ln = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / ln * r, dx / ln * r
    polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
              (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, alpha)
    ellipse(x1, y1, r, r, col, alpha)
    ellipse(x2, y2, r, r, col, alpha)


def polyline(pts, r, col, alpha=255):
    for i in range(len(pts) - 1):
        capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                r, col, alpha)


def arc(cx, cy, rx, ry, a0, a1, r, col, alpha=255, steps=40):
    pts = []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    polyline(pts, r, col, alpha)


def rrect(x, y, w, h, rad, col, alpha=255):
    rect(x + rad, y, w - 2 * rad, h, col, alpha)
    rect(x, y + rad, w, h - 2 * rad, col, alpha)
    for cx, cy in ((x + rad, y + rad), (x + w - rad, y + rad),
                   (x + rad, y + h - rad), (x + w - rad, y + h - rad)):
        ellipse(cx, cy, rad, rad, col, alpha)


def quad(p0, p1, p2, steps=28):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        pts.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return pts


def cubic(p0, p1, p2, p3, steps=36):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        pts.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] +
                    3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] +
                    3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return pts


# ---------------------------------------------------------------- stroke font
# Each glyph: list of strokes, points in a 0..1 box (y down).  '.' = dot.
GLYPH = {
    'a': [[(.78, .38), (.55, .30), (.25, .38), (.14, .62), (.25, .86),
           (.55, .94), (.78, .86)], [(.78, .30), (.78, .94)]],
    'b': [[(.22, .06), (.22, .94)],
          [(.22, .40), (.55, .32), (.78, .45), (.78, .75), (.55, .92),
           (.22, .88)]],
    'c': [[(.80, .45), (.58, .30), (.28, .38), (.16, .62), (.28, .88),
           (.58, .94), (.80, .82)]],
    'd': [[(.74, .40), (.50, .30), (.22, .40), (.14, .64), (.26, .88),
           (.52, .94), (.74, .84)], [(.74, .06), (.74, .94)]],
    'e': [[(.16, .58), (.80, .54), (.76, .40), (.52, .30), (.26, .40),
           (.16, .64), (.28, .88), (.56, .94), (.80, .84)]],
    'f': [[(.72, .14), (.50, .06), (.36, .20), (.36, .94)],
          [(.18, .42), (.62, .42)]],
    'g': [[(.78, .40), (.52, .30), (.24, .42), (.16, .66), (.30, .88),
           (.58, .92), (.78, .80)], [(.78, .32), (.78, .86), (.66, 1.02),
           (.38, 1.04), (.20, .96)]],
    'h': [[(.20, .06), (.20, .94)],
          [(.20, .55), (.42, .34), (.68, .36), (.78, .58), (.78, .94)]],
    'i': [[(.48, .36), (.48, .94)], '.'],
    'j': [[(.66, .36), (.66, .86), (.52, 1.02), (.28, 1.02), (.16, .94)],
          '.'],
    'k': [[(.22, .06), (.22, .94)], [(.74, .34), (.26, .68)],
          [(.40, .56), (.78, .94)]],
    'l': [[(.46, .06), (.46, .94)]],
    'm': [[(.14, .94), (.14, .34)], [(.14, .52), (.34, .34), (.50, .44),
           (.50, .94)], [(.50, .52), (.66, .34), (.84, .44), (.84, .94)]],
    'n': [[(.18, .94), (.18, .34)],
          [(.18, .54), (.42, .34), (.68, .38), (.78, .60), (.78, .94)]],
    'o': [[(.50, .30), (.78, .40), (.84, .64), (.72, .88), (.46, .94),
           (.22, .86), (.14, .62), (.24, .40), (.50, .30)]],
    'p': [[(.22, .34), (.22, 1.04)],
          [(.22, .42), (.56, .32), (.78, .46), (.76, .72), (.54, .88),
           (.22, .84)]],
    'q': [[(.76, .40), (.50, .30), (.24, .42), (.16, .66), (.30, .88),
           (.58, .92), (.76, .80)], [(.76, .34), (.76, 1.04)]],
    'r': [[(.22, .94), (.22, .34)],
          [(.22, .54), (.46, .34), (.72, .38), (.80, .52)]],
    's': [[(.76, .42), (.54, .30), (.28, .38), (.24, .56), (.44, .66),
           (.70, .72), (.74, .86), (.52, .95), (.24, .88)]],
    't': [[(.48, .16), (.48, .84), (.60, .94), (.76, .92)],
          [(.22, .40), (.74, .40)]],
    'u': [[(.20, .34), (.20, .76), (.36, .92), (.60, .90), (.78, .74)],
          [(.78, .34), (.78, .94)]],
    'v': [[(.14, .34), (.48, .94), (.84, .34)]],
    'w': [[(.06, .34), (.26, .94), (.48, .46), (.70, .94), (.92, .34)]],
    'x': [[(.18, .34), (.80, .94)], [(.80, .34), (.18, .94)]],
    'y': [[(.16, .34), (.48, .68), (.82, .34)],
          [(.48, .68), (.44, .94), (.30, 1.04), (.16, 1.0)]],
    'z': [[(.18, .34), (.80, .34), (.20, .94), (.82, .94)]],
    'A': [[(.08, .94), (.50, .06), (.92, .94)], [(.28, .64), (.72, .64)]],
    'B': [[(.22, .06), (.22, .94)], [(.22, .08), (.58, .08), (.74, .24),
           (.58, .46), (.22, .46)], [(.22, .46), (.62, .46), (.78, .66),
           (.62, .92), (.22, .92)]],
    'C': [[(.84, .30), (.58, .08), (.28, .20), (.14, .50), (.28, .84),
           (.58, .94), (.84, .74)]],
    'D': [[(.24, .06), (.24, .94)], [(.24, .08), (.56, .10), (.80, .34),
           (.80, .68), (.56, .92), (.24, .92)]],
    'E': [[(.78, .08), (.24, .08), (.24, .92), (.80, .92)],
          [(.24, .50), (.66, .50)]],
    'F': [[(.80, .08), (.24, .08), (.24, .94)], [(.24, .50), (.64, .50)]],
    'G': [[(.84, .32), (.56, .08), (.26, .22), (.14, .52), (.30, .86),
           (.60, .94), (.84, .80), (.84, .58), (.58, .58)]],
    'H': [[(.20, .06), (.20, .94)], [(.80, .06), (.80, .94)],
          [(.20, .50), (.80, .50)]],
    'I': [[(.50, .06), (.50, .94)], [(.28, .08), (.72, .08)],
          [(.28, .92), (.72, .92)]],
    'J': [[(.76, .06), (.76, .76), (.58, .94), (.30, .94), (.16, .80)]],
    'K': [[(.22, .06), (.22, .94)], [(.78, .08), (.26, .54)],
          [(.42, .42), (.82, .94)]],
    'L': [[(.26, .06), (.26, .92), (.80, .92)]],
    'M': [[(.10, .94), (.10, .06), (.50, .52), (.90, .06), (.90, .94)]],
    'N': [[(.16, .94), (.16, .06), (.84, .94), (.84, .06)]],
    'O': [[(.50, .06), (.80, .18), (.88, .50), (.78, .84), (.48, .94),
           (.20, .82), (.12, .48), (.24, .16), (.50, .06)]],
    'P': [[(.24, .94), (.24, .06), (.62, .08), (.80, .28), (.62, .50),
           (.24, .50)]],
    'Q': [[(.50, .06), (.80, .18), (.88, .50), (.78, .84), (.48, .94),
           (.20, .82), (.12, .48), (.24, .16), (.50, .06)],
          [(.60, .72), (.90, .98)]],
    'R': [[(.24, .94), (.24, .06), (.62, .08), (.80, .28), (.62, .50),
           (.24, .50)], [(.54, .50), (.84, .94)]],
    'S': [[(.80, .26), (.56, .08), (.28, .18), (.22, .40), (.44, .54),
           (.74, .62), (.78, .82), (.52, .95), (.22, .84)]],
    'T': [[(.10, .08), (.90, .08)], [(.50, .08), (.50, .94)]],
    'U': [[(.16, .06), (.16, .72), (.34, .92), (.66, .92), (.84, .72),
           (.84, .06)]],
    'V': [[(.10, .06), (.50, .94), (.90, .06)]],
    'W': [[(.04, .06), (.24, .94), (.50, .34), (.76, .94), (.96, .06)]],
    'X': [[(.14, .06), (.86, .94)], [(.86, .06), (.14, .94)]],
    'Y': [[(.12, .06), (.50, .48), (.88, .06)], [(.50, .48), (.50, .94)]],
    'Z': [[(.14, .08), (.86, .08), (.16, .92), (.88, .92)]],
    ';': ['.', [(.56, .62), (.44, .86), (.30, .96)]],
    ':': ['.', '.'],
    '!': [[(.50, .06), (.50, .66)], '.'],
    '?': [[(.26, .28), (.44, .08), (.70, .14), (.74, .36), (.50, .54),
           (.50, .68)], '.'],
    '.': ['.'],
    ',': [[(.56, .70), (.44, .92), (.30, 1.0)]],
    '-': [[(.16, .52), (.84, .52)]],
    ' ': [],
}
CHECK = [[(.10, .56), (.40, .86), (.92, .14)]]


def text_width(s, size, tracking=0.72):
    return len(s) * size * tracking


def draw_text(s, x, y, size, col, weight=None, tracking=0.72, alpha=255):
    """Stroke text; (x, y) is the top-left of the cap box."""
    if weight is None:
        weight = max(2.0, size * 0.085)
    cx = x
    for ch in s:
        strokes = CHECK if ch == '✓' else GLYPH.get(ch, [])
        dots = 0
        for st in strokes:
            if st == '.':
                # dot position depends on glyph kind / order
                if ch == 'i' or ch == 'j':
                    dx, dy = 0.48, 0.14
                elif ch == ';' or ch == ':':
                    dx, dy = 0.50, (0.38 if dots == 0 else 0.78)
                    if ch == ';':
                        dy = 0.38
                elif ch == '!':
                    dx, dy = 0.50, 0.88
                elif ch == '?':
                    dx, dy = 0.50, 0.90
                else:
                    dx, dy = 0.50, 0.88
                dots += 1
                ellipse(cx + dx * size * 0.72, y + dy * size,
                        weight * 1.15, weight * 1.15, col, alpha)
            else:
                pts = [(cx + px * size * 0.72, y + py * size)
                       for px, py in st]
                if len(pts) > 2:
                    smooth = []
                    for i in range(len(pts) - 1):
                        mx = (pts[i][0] + pts[i + 1][0]) / 2
                        my = (pts[i][1] + pts[i + 1][1]) / 2
                        smooth.append(pts[i])
                        smooth.append((mx, my))
                    smooth.append(pts[-1])
                    pts = smooth
                polyline(pts, weight, col, alpha)
        cx += size * tracking
    return cx - x


# ------------------------------------------------------------------- palette
INK = C('#23202e')
WALL_TOP = C('#171c3a')
WALL_BOT = C('#3b2a5e')
DESK = C('#8a5636')
DESK_D = C('#6e4026')
SCREEN = C('#0e2e2a')
SCREEN_L = C('#1a5044')
MINT = C('#7dffc4')
MINT_D = C('#2fd98f')
FUR = C('#f59b3c')
FUR_L = C('#ffb45e')
FUR_D = C('#d97a24')
STRIPE = C('#b95f16')
BELLY = C('#ffe8c2')
PINK = C('#ff8fab')
PINK_D = C('#e55d84')
KEY = C('#2c3550')
KEY_L = C('#46588c')
KEY_TXT = C('#cfe0ff')
GLOWKEY = C('#ffd23f')
RED = C('#ff4757')


def rng(seed):
    """Deterministic LCG so every run paints the identical picture."""
    s = seed & 0x7fffffff
    while True:
        s = (s * 1103515245 + 12345) & 0x7fffffff
        yield s / 0x7fffffff


def background():
    for yy in range(1024):
        t = yy / 1023
        col = mix(WALL_TOP, WALL_BOT, t ** 1.15)
        for sy in range(SS):
            _span(yy * SS + sy, 0, W - 1, col)
    for i in range(22, 0, -1):
        r = 170 + i * 24
        ellipse(680, 300, r, r * 0.76, C('#5a4a9e'), alpha=7)
    for i in range(16, 0, -1):
        r = 110 + i * 19
        ellipse(340, 460, r, r * 0.85, C('#7a5aa8'), alpha=6)
    r = rng(4242)
    for _ in range(60):
        x, y = next(r) * 1024, next(r) * 640
        rad = 2 + next(r) * 6
        ellipse(x, y, rad, rad, C('#8f7fd0'), alpha=24 + int(next(r) * 28))
    # cropped picture frame, top-left room cue
    rrect(-30, 30, 200, 142, 10, C('#10142c'), alpha=170)
    rrect(-16, 44, 172, 114, 8, C('#2a2f5c'), alpha=170)
    ellipse(62, 122, 56, 30, C('#3d3a75'), alpha=170)
    ellipse(108, 78, 18, 18, C('#e8d9a0'), alpha=150)


def check_mark(x, y, s, col, weight):
    polyline([(x, y + s * 0.55), (x + s * 0.38, y + s * 0.92),
              (x + s, y)], weight, col)


def monitor():
    polygon([(720, 530), (840, 530), (868, 700), (692, 700)], C('#151a2e'))
    ellipse(780, 706, 145, 24, C('#10142a'))
    rrect(420, 36, 580, 502, 34, C('#12172c'))
    rect(456, 40, 508, 7, C('#4a5790'))
    for i in range(56):
        col = mix(SCREEN_L, SCREEN, i / 55)
        rect(446, 62 + i * 8, 528, 9, col)
    for yy in range(80, 504, 16):
        rect(454, yy, 512, 2, MINT, alpha=13)
    polygon([(590, 62), (716, 62), (580, 510), (446, 510), (446, 420)],
             C('#bfffe0'), alpha=18)
    # chat header, clear of the cat
    rrect(636, 84, 314, 54, 16, C('#123c34'))
    ellipse(672, 111, 16, 16, PINK)
    ellipse(665, 106, 3.2, 4.4, INK)
    ellipse(679, 106, 3.2, 4.4, INK)
    arc(672, 114, 8, 7, 0.25, math.pi - 0.25, 2.6, INK)
    rect(702, 98, 140, 12, C('#9fe8c8'))
    rect(702, 118, 88, 10, C('#4d9a80'))
    ellipse(916, 111, 14, 14, MINT_D)
    check_mark(907, 102, 18, C('#06351f'), 4.2)
    # the crime, huge and fully clear of the head
    draw_text('asdfghjkl;;;', 514, 162, 47, MINT, weight=6.2, tracking=0.80)
    draw_text('qwertyuiop!!', 524, 240, 43, C('#a8ffd8'), weight=5.8,
              tracking=0.80)
    draw_text('zxcvbnm,,,', 646, 312, 38, MINT_D, weight=5.2, tracking=0.80)
    rect(940, 316, 24, 38, MINT)  # cursor still blinking
    # sent pill: the twist - it already went out
    rrect(612, 396, 350, 82, 41, RED)
    rrect(612, 396, 350, 32, 16, C('#ff7a86'))
    draw_text('SENT', 648, 410, 54, C('#ffffff'), weight=7.6, tracking=0.82)
    check_mark(836, 416, 40, C('#ffffff'), 10)
    check_mark(894, 416, 40, C('#ffffff'), 10)
    # sticky note on the bezel corner: the denial, in writing
    note = [(392, 26), (524, 8), (542, 134), (410, 152)]
    polygon([(x + 7, y + 9) for x, y in note], C('#000000'), alpha=70)
    polygon(note, C('#ffe14d'))
    polygon([(392, 26), (524, 8), (532, 58), (400, 76)], C('#ffef8a'))
    ellipse(466, 30, 12, 12, RED)
    ellipse(461, 25, 4.2, 4.2, C('#ffb3ba'))
    draw_text('NOT', 426, 52, 35, INK, weight=5.6, tracking=0.84)
    draw_text('ME!', 438, 94, 35, INK, weight=5.6, tracking=0.84)


def desk_and_props():
    polygon([(0, 692), (1024, 692), (1024, 1024), (0, 1024)], DESK)
    polygon([(0, 692), (1024, 692), (1024, 724), (0, 724)], C('#a06a42'))
    r = rng(777)
    for _ in range(40):
        y = 706 + next(r) * 300
        x = next(r) * 900
        ln = 60 + next(r) * 200
        polyline([(x, y), (x + ln, y + (next(r) - 0.5) * 8)], 2.2,
                 DESK_D, alpha=65)
    # tipped mug at the left edge, coffee escaping
    ellipse(84, 756, 104, 24, C('#000000'), alpha=55)
    polyline(quad((6, 762), (96, 792), (196, 768)), 11, C('#5a3420'),
             alpha=185)
    polygon([(-6, 648), (98, 648), (88, 714), (4, 714)], C('#4a90d9'))
    ellipse(46, 648, 52, 16, C('#2c5f96'))
    ellipse(46, 648, 42, 11, C('#4a2c18'))
    arc(104, 680, 26, 30, -1.25, 1.25, 10, C('#3f7fbf'))
    polyline(quad((28, 618), (14, 592), (32, 566)), 5, C('#cfd8ff'),
             alpha=105)
    polyline(quad((66, 618), (54, 590), (72, 564)), 5, C('#cfd8ff'),
             alpha=85)
    # escaped mouse on the desk, cable trailing away
    polyline(cubic((884, 668), (806, 618), (912, 580), (1016, 606)), 5,
             INK, alpha=195)
    ellipse(902, 676, 54, 36, C('#39415f'))
    ellipse(902, 667, 48, 29, C('#4d5a85'))
    polyline([(902, 644), (902, 694)], 4, INK, alpha=160)
    ellipse(902, 659, 7, 12, RED)


def keyboard():
    polygon([(70, 730), (954, 730), (1024, 1024), (0, 1024)], C('#1b2138'))
    polygon([(70, 730), (954, 730), (968, 766), (56, 766)], C('#313c63'))
    rows = [
        (758, 828, 'QWERTYUIOP'),
        (836, 916, 'ASDFGHJKL;'),
        (924, 1012, 'ZXCVBNM,.'),
    ]
    for ri, (yt, yb, letters) in enumerate(rows):
        t = ((yt + yb) / 2 - 730) / 294
        lx, rx = 70 - 70 * t, 954 + 70 * t
        kw = (rx - lx - 32) / len(letters)
        for i, ch in enumerate(letters):
            x = lx + 16 + i * kw + ri * 14
            if x + kw - 10 > rx - 6:
                continue
            pressed = ch in 'HJKL' and ri == 1
            warm = ch in 'ASDF' and ri == 1
            col = GLOWKEY if pressed else (C('#54679e') if warm else KEY)
            rrect(x, yt, kw - 10, yb - yt, 13, C('#12172c'))
            rrect(x, yt - 5, kw - 10, yb - yt, 13, col)
            rrect(x + 5, yt - 1, kw - 20, 15, 7,
                  C('#ffe98a') if pressed else KEY_L)
            draw_text(ch, x + kw / 2 - 14, yt + (yb - yt) / 2 - 18, 37,
                      C('#7a5200') if pressed else KEY_TXT, weight=5.2)
    rrect(322, 988, 380, 42, 16, C('#12172c'))
    rrect(322, 982, 380, 42, 16, C('#39466e'))
    rrect(336, 988, 352, 12, 6, KEY_L)


def fur_texture(cx, cy, rx, ry, seed, count):
    r = rng(seed)
    placed = guard = 0
    while placed < count and guard < count * 30:
        guard += 1
        a = next(r) * math.tau
        d = math.sqrt(next(r)) * 0.9
        x, y = cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d
        ln = 10 + next(r) * 16
        ang = a + math.pi / 2 + (next(r) - 0.5) * 0.6
        polyline([(x, y), (x + math.cos(ang) * ln, y + math.sin(ang) * ln)],
                 2.4, STRIPE, alpha=22)
        placed += 1


def tail():
    pts = cubic((548, 838), (790, 922), (958, 884), (944, 744), steps=44)
    polyline([(x, y + 12) for x, y in pts], 34, C('#000000'), alpha=50)
    polyline(pts, 36, FUR_D)
    polyline([(x, y - 8) for x, y in pts], 29, FUR)
    for t in (0.34, 0.52, 0.70, 0.86):
        i = int(t * (len(pts) - 1))
        x, y = pts[i]
        x2, y2 = pts[min(i + 3, len(pts) - 1)]
        dx, dy = x2 - x, y2 - y
        ln = math.hypot(dx, dy) or 1
        nx, ny = -dy / ln, dx / ln
        capsule(x - nx * 29, y - ny * 29, x + nx * 29, y + ny * 29, 11,
                STRIPE, alpha=205)
    ellipse(944, 736, 38, 38, FUR)
    ellipse(944, 736, 25, 25, FUR_L)


def cat_body():
    ellipse(368, 884, 286, 116, C('#000000'), alpha=65)
    ellipse(178, 818, 106, 118, FUR_D)
    ellipse(558, 818, 106, 118, FUR_D)
    ellipse(368, 742, 236, 228, FUR)
    ellipse(368, 716, 236, 228, FUR_L, alpha=48)
    ellipse(368, 796, 146, 156, BELLY)
    ellipse(368, 772, 118, 130, C('#fff0d2'))
    fur_texture(368, 730, 224, 214, 111, 34)
    for fx in (182, 554):
        ellipse(fx, 928, 86, 48, FUR)
        ellipse(fx, 915, 72, 39, FUR_L)
        for tx in (-40, 0, 40):
            polyline([(fx + tx, 900), (fx + tx, 924)], 5, STRIPE, alpha=150)
            ellipse(fx + tx, 942, 14, 10, PINK)
    fluff = []
    for i in range(9):
        fluff.append((292 + i * 19, 622 + (24 if i % 2 else 0)))
    polygon(fluff + [(444, 578), (292, 578)], BELLY)


def ears_and_head():
    # left ear up; right ear folded flat down the side of the head
    polygon([(150, 348), (196, 150), (338, 256)], FUR_D)
    polygon([(176, 322), (212, 196), (312, 266)], FUR)
    polygon([(202, 296), (226, 228), (284, 272)], PINK)
    polygon([(492, 262), (668, 332), (572, 462)], FUR_D)
    polygon([(512, 288), (630, 342), (566, 430)], FUR)
    polygon([(536, 312), (600, 350), (566, 404)], PINK_D)
    for sx, sgn in ((118, -1), (592, 1)):
        for i, dy in enumerate((-42, 8, 56)):
            polygon([(sx, 486 + dy),
                      (sx + sgn * (58 - i * 9), 526 + dy),
                      (sx + sgn * 6, 560 + dy)], FUR)
    ellipse(355, 455, 245, 220, FUR)
    ellipse(355, 428, 232, 204, FUR_L, alpha=52)
    fur_texture(355, 448, 230, 204, 222, 30)
    for dx in (-88, -44, 0, 44, 88):
        ln = 68 - abs(dx) * 0.32
        polyline(quad((355 + dx, 244), (355 + dx * 1.08, 244 + ln * 0.6),
                      (355 + dx * 1.14, 244 + ln)), 10, STRIPE, alpha=210)
    for sgn in (-1, 1):
        for dy in (0, 42):
            x0 = 355 + sgn * 214
            polyline(quad((x0, 478 + dy), (x0 - sgn * 54, 492 + dy),
                          (x0 - sgn * 106, 484 + dy)), 8, STRIPE, alpha=185)
    ellipse(296, 574, 88, 66, BELLY)
    ellipse(418, 574, 88, 66, BELLY)
    ellipse(357, 590, 76, 54, C('#fff6e0'))
    ellipse(176, 546, 48, 27, PINK, alpha=115)
    ellipse(536, 546, 48, 27, PINK, alpha=115)


def face():
    polyline(quad((202, 352), (268, 308), (334, 340)), 12, STRIPE)
    polyline(quad((384, 340), (452, 304), (518, 354)), 12, STRIPE)
    for ex in (268, 452):
        ellipse(ex, 448, 61, 75, C('#ffffff'))
        arc(ex, 448, 61, 75, 0, math.tau, 5, C('#8a4d14'), alpha=150)
        ellipse(ex + 27, 435, 30, 41, C('#2e7d5b'))
        ellipse(ex + 31, 435, 17, 30, INK)
        ellipse(ex + 21, 416, 10, 13, C('#ffffff'))
        ellipse(ex + 40, 456, 5.5, 7.5, C('#ffffff'), alpha=220)
        arc(ex, 440, 63, 77, math.pi * 1.08, math.pi * 1.92, 8, INK)
    polygon([(334, 546), (380, 546), (357, 574)], PINK_D)
    ellipse(357, 552, 23, 12, PINK)
    polyline([(357, 574), (357, 588)], 6, C('#8a4d14'))
    # small open "o" of protest + a short nervous wobble running from it
    ellipse(390, 610, 20, 26, C('#7a2e3a'))
    ellipse(390, 621, 13, 12, PINK_D)
    polygon([(376, 588), (390, 588), (383, 604)], C('#ffffff'))
    polyline(quad((330, 600), (344, 612), (362, 604)), 5, C('#8a4d14'))
    polyline(quad((418, 604), (434, 612), (446, 598)), 5, C('#8a4d14'))
    for sgn in (-1, 1):
        for dy, lift in ((-24, -30), (2, -4), (28, 26)):
            x0 = 357 + sgn * 70
            polyline(quad((x0, 564 + dy),
                          (x0 + sgn * 104, 560 + dy + lift * 0.4),
                          (x0 + sgn * 156, 552 + dy + lift)), 4.2,
                     C('#ffffff'), alpha=210)
    for (x, y, s, ang) in ((88, 322, 0.95, -0.7), (624, 372, 0.8, 0.8)):
        dx, dy = math.sin(ang), -math.cos(ang)
        tip = (x + dx * 42 * s, y + dy * 42 * s)
        polygon([tip, (x - 19 * s, y + 15 * s), (x + 19 * s, y + 15 * s)],
                C('#6fd3ff'))
        ellipse(x, y + 13 * s, 20 * s, 18 * s, C('#6fd3ff'))
        ellipse(x - 7 * s, y + 7 * s, 7 * s, 9 * s, C('#d8f6ff'))
    draw_text('!', 52, 176, 96, RED, weight=11)
    # collar and bell: a pet, caught in the act
    polyline(quad((248, 642), (355, 694), (462, 642)), 15, RED)
    ellipse(355, 682, 21, 21, GLOWKEY)
    ellipse(348, 674, 7, 7, C('#fff3b0'))
    polyline([(340, 692), (370, 692)], 5, C('#b8860b'))
    ellipse(355, 698, 5, 5, C('#b8860b'))


def raised_paw():
    capsule(208, 692, 128, 592, 58, FUR_D)
    capsule(208, 680, 130, 586, 50, FUR)
    for r in (104, 136):
        arc(108, 492, r, r, math.pi * 0.62, math.pi * 1.42, 9,
            C('#ffd23f'), alpha=215)
    ellipse(108, 492, 78, 94, FUR)
    ellipse(108, 480, 67, 82, FUR_L)
    ellipse(108, 512, 42, 37, PINK)
    ellipse(93, 499, 16, 12, C('#ffc2d1'))
    for tx, ty in ((-52, -54), (-18, -70), (18, -70), (52, -54)):
        ellipse(108 + tx, 492 + ty, 17, 22, PINK)
        ellipse(108 + tx - 5, 492 + ty - 7, 6.5, 8.5, C('#ffc2d1'))


def pressing_paw():
    capsule(532, 686, 684, 828, 56, FUR_D)
    capsule(532, 674, 682, 818, 48, FUR)
    cx, cy = 702, 884
    star = []
    for i in range(24):
        a = i * math.tau / 24
        r = 142 if i % 2 == 0 else 82
        star.append((cx + math.cos(a) * r, cy + math.sin(a) * r * 0.6))
    polygon(star, GLOWKEY, alpha=195)
    polygon([(cx + (x - cx) * 0.72, cy + (y - cy) * 0.72) for x, y in star],
             C('#fff3b0'), alpha=215)
    ellipse(cx, cy + 26, 92, 32, C('#000000'), alpha=55)
    ellipse(cx, cy, 88, 63, FUR)
    ellipse(cx, cy - 13, 76, 51, FUR_L)
    for tx in (-50, -17, 17, 50):
        ellipse(cx + tx, cy + 36, 20, 25, FUR)
        polyline([(cx + tx, cy + 20), (cx + tx, cy + 46)], 5, STRIPE,
                 alpha=175)
        polygon([(cx + tx - 7, cy + 55), (cx + tx + 7, cy + 55),
                 (cx + tx, cy + 74)], C('#fff6e0'))
    burst = [('a', 588, 708, C('#ff8fab')),
             ('s', 812, 700, MINT),
             ('d', 852, 782, C('#ffd23f')),
             ('!', 664, 622, C('#8fd0ff'))]
    for ch, x, y, col in burst:
        ellipse(x + 24, y + 27, 36, 36, col)
        arc(x + 24, y + 27, 36, 36, 0, math.tau, 5, C('#ffffff'), alpha=200)
        draw_text(ch, x + 5, y, 52, INK, weight=7.4)


def finish():
    """Box-downsample 2x, add vignette + a whisper of dither."""
    out = bytearray(1024 * 1024 * 3)
    r = rng(20261217)
    grain = [int(next(r) * 3) - 1 for _ in range(4096)]
    gi = 0
    for y in range(1024):
        dy = (y - 512) / 512
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        orow = y * 1024 * 3
        for x in range(1024):
            dx = (x - 512) / 512
            vig = 1.0 - 0.18 * max(0.0, dx * dx + dy * dy - 0.55)
            i0 = row0 + 2 * x * 3
            i1 = row1 + 2 * x * 3
            g = grain[gi & 4095]
            gi += 1
            o = orow + x * 3
            for c in range(3):
                v = (buf[i0 + c] + buf[i0 + 3 + c] +
                     buf[i1 + c] + buf[i1 + 3 + c]) >> 2
                v = int(v * vig) + g
                out[o + c] = 0 if v < 0 else (255 if v > 255 else v)
    return bytes(out)


def write_png(path, rgb):
    raw = bytearray()
    stride = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    png = (b'\x89PNG\r\n\x1a\n' +
           chunk(b'IHDR', struct.pack('>IIBBBBB', 1024, 1024, 8, 2, 0, 0, 0)) +
           chunk(b'IDAT', zlib.compress(bytes(raw), 9)) +
           chunk(b'IEND', b''))
    with open(path, 'wb') as fh:
        fh.write(png)
    return len(png)


def render():
    background()
    monitor()
    desk_and_props()
    keyboard()
    tail()
    cat_body()
    ears_and_head()
    face()
    raised_paw()
    pressing_paw()


def main():
    render()
    rgb = finish()
    out_dir = os.environ.get('MAKEFUN_OUTPUT_DIR') or '/output'
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, 'entry.png'), rgb)


if __name__ == '__main__':
    main()
