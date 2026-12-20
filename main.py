#!/usr/bin/env python3
"""Gravity Did It - a guilty cat, one tipped mug, and evidence everywhere.

Pure standard library: a small scanline rasteriser plus a PNG encoder,
deterministic, writes a 1024x1024 image to /output/entry.png.
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
rng = random.Random(20261220)
px = bytearray(W * H * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def put(x, y, c):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        px[i:i + 3] = bytes(c)


def span(y, x0, x1, c):
    if y < 0 or y >= H:
        return
    x0 = max(0, int(x0)); x1 = min(W - 1, int(x1))
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    px[i:i + (x1 - x0 + 1) * 3] = bytes(c) * (x1 - x0 + 1)


def blend_span(y, x0, x1, c, a):
    if y < 0 or y >= H:
        return
    x0 = max(0, int(x0)); x1 = min(W - 1, int(x1))
    ia = 1.0 - a
    for x in range(x0, x1 + 1):
        i = (y * W + x) * 3
        px[i] = clamp(px[i] * ia + c[0] * a)
        px[i + 1] = clamp(px[i + 1] * ia + c[1] * a)
        px[i + 2] = clamp(px[i + 2] * ia + c[2] * a)


def rect(x0, y0, x1, y1, c):
    for y in range(int(y0), int(y1) + 1):
        span(y, x0, x1, c)


def ellipse(cx, cy, rx, ry, c, a=1.0):
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        if a >= 1.0:
            span(y, cx - dx, cx + dx, c)
        else:
            blend_span(y, cx - dx, cx + dx, c, a)


def ring(cx, cy, rx, ry, thick, c, a0=0.0, a1=math.tau):
    steps = max(60, int((rx + ry) * 2.2))
    for s in range(steps + 1):
        t = a0 + (a1 - a0) * s / steps
        x = cx + rx * math.cos(t); y = cy + ry * math.sin(t)
        ellipse(x, y, thick, thick, c)


def polygon(pts, c, a=1.0):
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        nodes = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]; x1, y1 = pts[(i + 1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            if a >= 1.0:
                span(y, nodes[i], nodes[i + 1], c)
            else:
                blend_span(y, nodes[i], nodes[i + 1], c, a)


def capsule(x0, y0, x1, y1, r, c):
    lo_x = int(min(x0, x1) - r); hi_x = int(max(x0, x1) + r)
    lo_y = int(min(y0, y1) - r); hi_y = int(max(y0, y1) + r)
    dx = x1 - x0; dy = y1 - y0
    ln2 = dx * dx + dy * dy or 1
    for y in range(max(0, lo_y), min(H - 1, hi_y) + 1):
        run = None
        for x in range(max(0, lo_x), min(W - 1, hi_x) + 1):
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / ln2))
            d2 = (x - (x0 + t * dx)) ** 2 + (y - (y0 + t * dy)) ** 2
            inside = d2 <= r * r
            if inside and run is None:
                run = x
            if not inside and run is not None:
                span(y, run, x - 1, c); run = None
        if run is not None:
            span(y, run, min(W - 1, hi_x), c)


def line(x0, y0, x1, y1, thick, c):
    capsule(x0, y0, x1, y1, thick / 2, c)


def curve(pts, thick, c):
    # quadratic-ish smoothing through control points, drawn as capsules
    for i in range(len(pts) - 1):
        line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], thick, c)


def bez(p0, p1, p2, thick, c, steps=40):
    prev = p0
    for s in range(1, steps + 1):
        t = s / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        line(prev[0], prev[1], x, y, thick, c)
        prev = (x, y)


def mix(c1, c2, t):
    return tuple(clamp(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# palette
INK = (58, 32, 22)
TEAL_D = (16, 74, 78); TEAL_L = (52, 140, 132)
CREAM = (252, 238, 205); PAPER = (246, 231, 196)
ORANGE = (238, 138, 44); ORANGE_D = (196, 94, 26); ORANGE_L = (252, 180, 92)
TABBY = (166, 74, 24)
PINK = (244, 130, 138); PINK_D = (214, 92, 104)
RED = (205, 38, 44); RED_D = (150, 24, 34); RED_L = (238, 92, 88)
COFFEE = (74, 38, 18); COFFEE_L = (122, 70, 34)
WOOD = (154, 102, 58); WOOD_D = (110, 68, 36); WOOD_L = (196, 142, 88)
GREEN = (62, 138, 78); GREEN_D = (38, 102, 58)

# ---------- room ----------
for y in range(H):
    t = y / H
    span(y, 0, W - 1, mix(TEAL_D, TEAL_L, t * 0.85))
# wallpaper dots / texture
for _ in range(2600):
    x = rng.randrange(W); y = rng.randrange(650)
    put(x, y, mix(TEAL_L, CREAM, 0.25))
# window, top left, morning light
rect(52, 52, 300, 356, (92, 58, 34))
rect(68, 68, 284, 340, (250, 222, 158))
rect(68, 68, 284, 205, (168, 216, 222))
ellipse(226, 128, 42, 42, (255, 196, 72))
ellipse(120, 130, 58, 24, (255, 248, 226)); ellipse(168, 118, 46, 20, (255, 248, 226))
polygon([(68, 340), (130, 252), (196, 340)], (96, 150, 96))
polygon([(150, 340), (232, 236), (284, 340)], (72, 128, 84))
rect(168, 68, 184, 340, (92, 58, 34)); rect(68, 196, 284, 212, (92, 58, 34))
rect(40, 352, 312, 372, (120, 76, 42))
# light shaft
polygon([(300, 90), (760, 650), (430, 650), (90, 360)], (255, 232, 170), a=0.10)
# crooked fish picture, top right
cx, cy, ang = 852, 168, 0.16
def rot(x, y):
    return (cx + x * math.cos(ang) - y * math.sin(ang),
            cy + x * math.sin(ang) + y * math.cos(ang))
polygon([rot(-118, -88), rot(118, -88), rot(118, 88), rot(-118, 88)], (92, 58, 34))
polygon([rot(-102, -72), rot(102, -72), rot(102, 72), rot(-102, 72)], PAPER)
fx, fy = rot(-8, 0)
ellipse(fx, fy, 62, 30, (70, 150, 180))
polygon([rot(48, 0), rot(92, -34), rot(92, 34)], (52, 122, 156))
ex, ey = rot(-38, -8); ellipse(ex, ey, 7, 7, INK)
# hanging plant
line(560, 0, 560, 84, 5, INK)
polygon([(512, 84), (608, 84), (588, 150), (532, 150)], (178, 84, 52))
for i in range(16):
    a = rng.uniform(0, math.tau); ln = rng.uniform(42, 96)
    x1 = 560 + math.cos(a) * ln; y1 = 92 + abs(math.sin(a)) * ln * 0.8
    bez((560, 92), (560 + math.cos(a) * ln * 0.5, 70), (x1, y1), 7,
        GREEN if i % 2 else GREEN_D, steps=16)
    ellipse(x1, y1, 13, 8, GREEN if i % 2 else GREEN_D)
# wall clock, stopped at the moment of the crime
ellipse(668, 150, 62, 62, INK); ellipse(668, 150, 52, 52, CREAM)
for i in range(12):
    a = i * math.tau / 12
    line(668 + 42 * math.cos(a), 150 + 42 * math.sin(a),
         668 + 49 * math.cos(a), 150 + 49 * math.sin(a), 4, INK)
line(668, 150, 668, 112, 7, INK); line(668, 150, 696, 164, 6, RED)
ellipse(668, 150, 7, 7, RED)

# ---------- table ----------
rect(0, 648, W - 1, 944, WOOD)
for i, y in enumerate(range(648, 945, 62)):
    rect(0, y, W - 1, y + 5, WOOD_D)
    rect(0, y + 6, W - 1, y + 12, WOOD_L)
for _ in range(150):  # grain
    y = rng.randrange(660, 938); x = rng.randrange(0, 760)
    ln = rng.randrange(90, 280); wob = rng.uniform(-4, 4)
    bez((x, y), (x + ln / 2, y + wob), (x + ln, y), rng.choice([2, 3]),
        WOOD_D if rng.random() < 0.6 else WOOD_L, steps=18)
rect(0, 648, W - 1, 660, WOOD_L)
ellipse(430, 930, 330, 42, (70, 40, 20), a=0.35)  # cat shadow

# plate of croissant, far left, untouched alibi breakfast
ellipse(104, 852, 104, 32, (238, 240, 244)); ellipse(104, 846, 84, 24, (206, 214, 224))
for i, (ox, oy, r) in enumerate([(-48, 0, 28), (-18, -14, 34), (16, -16, 36), (48, -2, 28)]):
    ellipse(104 + ox, 832 + oy, r, r * 0.72, (216, 150, 76))
    ellipse(104 + ox - 6, 824 + oy, r * 0.55, r * 0.34, (238, 182, 104))
# sugar cubes + spoon
for (sx, sy) in [(300, 892), (336, 902), (318, 866)]:
    polygon([(sx, sy), (sx + 30, sy - 8), (sx + 38, sy + 16), (sx + 8, sy + 24)], (250, 248, 240))
    polygon([(sx, sy), (sx + 30, sy - 8), (sx + 22, sy + 4), (sx - 2, sy + 10)], (226, 224, 214))
line(238, 918, 356, 884, 9, (188, 196, 206))
ellipse(374, 880, 30, 15, (206, 214, 224)); ellipse(374, 880, 20, 9, (164, 174, 188))

# ---------- cat body ----------
ellipse(418, 716, 252, 262, INK)                 # outline mass
ellipse(418, 710, 238, 250, ORANGE)
ellipse(418, 768, 150, 178, CREAM)               # chest
ellipse(418, 790, 118, 140, (255, 246, 222))
# haunches + feet
ellipse(238, 884, 104, 62, INK); ellipse(238, 880, 94, 54, ORANGE)
ellipse(600, 884, 104, 62, INK); ellipse(600, 880, 94, 54, ORANGE)
for fx in (196, 238, 280, 558, 600, 642):
    line(fx, 902, fx, 926, 6, ORANGE_D)
# tail curling round, tip twitching up at the right
bez((620, 880), (770, 920), (812, 812), 46, INK, steps=36)
bez((620, 880), (770, 920), (812, 812), 34, ORANGE, steps=36)
ellipse(806, 818, 22, 26, TABBY)  # dark tail tip, twitching

# raised innocent paw (left), pads to camera
capsule(268, 672, 148, 548, 52, INK)
capsule(268, 672, 148, 548, 42, ORANGE)
ellipse(132, 516, 62, 70, INK); ellipse(132, 516, 52, 60, ORANGE_L)
ellipse(132, 540, 30, 24, PINK)
for (tx, ty) in [(92, 492), (120, 476), (150, 476), (176, 494)]:
    ellipse(tx, ty, 14, 17, PINK)
# motion arcs by the waving paw
for r in (86, 112):
    ring(132, 516, r, r, 4, CREAM, a0=math.radians(150), a1=math.radians(255))

# ---------- head: big, flattened ears, guilty face ----------
# ears pinned flat sideways
polygon([(252, 262), (52, 236), (104, 386), (238, 402)], INK)
polygon([(252, 272), (80, 254), (118, 368), (240, 390)], ORANGE)
polygon([(232, 292), (122, 276), (142, 348), (228, 364)], PINK)
polygon([(588, 262), (788, 236), (736, 386), (602, 402)], INK)
polygon([(588, 272), (760, 254), (722, 368), (600, 390)], ORANGE)
polygon([(608, 292), (718, 276), (698, 348), (612, 364)], PINK)
ellipse(420, 372, 272, 242, INK)
ellipse(420, 366, 258, 230, ORANGE)
ellipse(420, 330, 232, 196, ORANGE_L, a=0.35)
# cheek fluff spikes
for sgn in (-1, 1):
    for i in range(5):
        y0 = 420 + i * 34
        polygon([(420 + sgn * 238, y0), (420 + sgn * 292, y0 + 26),
                 (420 + sgn * 226, y0 + 40)], ORANGE)
# forehead tabby stripes
for dx, ln in [(-96, 74), (-48, 96), (0, 104), (48, 96), (96, 74)]:
    bez((420 + dx, 148), (420 + dx * 1.12, 148 + ln * 0.55),
        (420 + dx * 1.05, 148 + ln), 17, TABBY, steps=18)
for sgn in (-1, 1):  # cheek stripes
    for i in range(3):
        y0 = 392 + i * 42
        bez((420 + sgn * 248, y0), (420 + sgn * 196, y0 + 12),
            (420 + sgn * 158, y0 + 4), 13, TABBY, steps=16)
# worried brows, slanted up toward the middle
bez((238, 300), (300, 258), (368, 282), 15, TABBY, steps=20)
bez((602, 300), (540, 258), (472, 282), 15, TABBY, steps=20)
# eyes: wide, pupils slid hard right toward the mug
for ex in (318, 522):
    ellipse(ex, 368, 74, 84, INK)
    ellipse(ex, 368, 64, 75, (255, 252, 240))
    ellipse(ex + 32, 390, 34, 46, (42, 92, 66))       # iris, looking right-down
    ellipse(ex + 37, 392, 18, 32, (18, 14, 12))       # pupil
    ellipse(ex + 26, 368, 10, 12, (255, 255, 255))
    ellipse(ex + 48, 412, 5, 6, (255, 255, 255))
    # lid only kissing the top of the eye: wide, caught, staring sideways
    polygon([(ex - 66, 316), (ex + 66, 306), (ex + 62, 330), (ex - 60, 340)], ORANGE)
    bez((ex - 64, 330), (ex, 306), (ex + 62, 318), 9, INK, steps=20)
# muzzle
ellipse(420, 508, 158, 100, CREAM)
ellipse(352, 520, 74, 58, (255, 246, 222)); ellipse(488, 520, 74, 58, (255, 246, 222))
polygon([(392, 468), (448, 468), (420, 500)], PINK_D)
ellipse(420, 472, 26, 12, PINK)
line(420, 500, 420, 522, 7, INK)
# whistling mouth, off to one side, far too casual
ellipse(486, 542, 22, 18, INK)
ellipse(486, 542, 13, 10, (150, 70, 64))
ellipse(482, 536, 5, 4, (255, 220, 200))
bez((420, 522), (398, 544), (368, 536), 8, INK, steps=16)
# sweat drop of pure innocence
polygon([(648, 300), (622, 352), (674, 352)], (150, 214, 240))
ellipse(648, 352, 26, 24, (150, 214, 240))
ellipse(638, 344, 8, 12, (226, 246, 255))
# drooping whiskers
for sgn in (-1, 1):
    for i, dy in enumerate((-14, 8, 32)):
        bez((420 + sgn * 92, 500 + dy),
            (420 + sgn * 210, 492 + dy + i * 10),
            (420 + sgn * 316, 528 + dy + i * 22), 5, (255, 250, 236), steps=22)
# music notes: whistling, badly
def note(x, y, s, c):
    ellipse(x, y, 15 * s, 11 * s, c)
    rect(x + 11 * s, y - 52 * s, x + 16 * s, y, c)
    polygon([(x + 11 * s, y - 52 * s), (x + 38 * s, y - 40 * s),
             (x + 38 * s, y - 22 * s), (x + 11 * s, y - 34 * s)], c)
note(648, 556, 1.05, INK); note(722, 500, 0.85, INK); note(676, 444, 0.65, INK)

# fur texture: light strokes on the orange only, never across eyes or muzzle,
# so the guilty face stays readable at thumbnail size
def fur(cx, cy, rx, ry, n, keep_out=()):
    placed = 0
    while placed < n:
        a = rng.uniform(0, math.tau); r = math.sqrt(rng.random()) * 0.94
        x = cx + math.cos(a) * rx * r; y = cy + math.sin(a) * ry * r
        if any(((x - kx) / krx) ** 2 + ((y - ky) / kry) ** 2 < 1.0
               for kx, ky, krx, kry in keep_out):
            continue
        ln = rng.uniform(8, 20); ang = math.atan2(y - cy, x - cx) + rng.uniform(-0.5, 0.5)
        c = rng.choice([ORANGE_D, ORANGE_L, ORANGE_L, ORANGE])
        line(x, y, x + math.cos(ang) * ln, y + math.sin(ang) * ln, 2, c)
        placed += 1
fur(420, 366, 248, 220, 420,
    keep_out=[(318, 368, 92, 100), (522, 368, 92, 100), (420, 508, 175, 115)])
fur(418, 710, 228, 240, 380,
    keep_out=[(418, 778, 165, 190), (420, 500, 195, 140), (420, 366, 262, 236)])

# ---------- the crime scene: mug, spill, paw still on it ----------
# puddle first (under mug), glossy river running off toward viewer
for (ex, ey, erx, ery) in [(820, 856, 172, 50), (716, 892, 132, 38),
                           (916, 822, 96, 34), (624, 912, 82, 26),
                           (962, 884, 58, 26), (776, 814, 104, 28)]:
    ellipse(ex, ey, erx, ery, COFFEE)
for (ex, ey, erx, ery) in [(792, 848, 112, 28), (892, 818, 56, 17), (688, 888, 74, 18)]:
    ellipse(ex, ey, erx, ery, COFFEE_L, a=0.55)
for (ex, ey, erx) in [(748, 838, 40), (866, 862, 28), (656, 902, 22)]:
    ellipse(ex, ey, erx, 5, (255, 226, 180), a=0.8)   # gloss streaks
# splash droplets and crown spikes
for _ in range(46):
    a = rng.uniform(-2.6, -0.4); d = rng.uniform(60, 210)
    x = 884 + math.cos(a) * d; y = 800 + math.sin(a) * d * 0.55
    ellipse(x, y, rng.uniform(3, 9), rng.uniform(3, 8), COFFEE)
for (sx, sy) in [(952, 742), (978, 786), (930, 716)]:
    polygon([(sx - 9, sy + 26), (sx, sy - 30), (sx + 9, sy + 26)], COFFEE)
# coffee pawprints trailing from puddle straight to the suspect
def pawprint(x, y, s, ang):
    ca, sa = math.cos(ang), math.sin(ang)
    def tr(dx, dy):
        return (x + (dx * ca - dy * sa) * s, y + (dx * sa + dy * ca) * s)
    bx, by = tr(0, 8); ellipse(bx, by, 17 * s, 13 * s, COFFEE, a=0.9)
    for dx in (-20, -7, 7, 20):
        tx, ty = tr(dx, -12); ellipse(tx, ty, 7 * s, 9 * s, COFFEE, a=0.9)
pawprint(596, 862, 1.0, 0.5); pawprint(516, 896, 0.95, 0.2)
pawprint(660, 820, 0.9, 0.9); pawprint(452, 862, 0.85, -0.2)
# one damning print on the chest
pawprint(492, 724, 1.25, 0.4)

# tipped red mug on its side, big and unmistakable, mouth toward the puddle
polygon([(664, 668), (868, 612), (908, 782), (700, 842)], INK)
polygon([(678, 678), (856, 626), (894, 770), (712, 828)], RED)
polygon([(678, 678), (856, 626), (872, 692), (692, 746)], RED_L, a=0.65)
polygon([(712, 828), (894, 770), (886, 730), (706, 786)], RED_D, a=0.7)
# white stripe + paw emblem on the mug
polygon([(792, 650), (828, 640), (848, 786), (812, 798)], CREAM)
ellipse(736, 772, 22, 17, CREAM)
for dx in (-24, -8, 8, 24):
    ellipse(736 + dx, 744, 8, 11, CREAM)
# handle loop sticking up from the upper side
ring(724, 640, 56, 38, 14, INK, a0=math.radians(150), a1=math.radians(390))
ring(724, 640, 56, 38, 9, RED, a0=math.radians(150), a1=math.radians(390))
# open mouth of the mug, dark coffee inside, cream rim
ellipse(886, 700, 44, 82, CREAM)
ellipse(890, 700, 34, 71, COFFEE)
ellipse(894, 672, 19, 38, COFFEE_L, a=0.7)
# last stream pouring out
bez((904, 764), (932, 806), (924, 848), 15, COFFEE, steps=20)
bez((888, 774), (904, 812), (896, 844), 9, COFFEE_L, steps=20)
# scattered beans
for _ in range(12):
    x = rng.randrange(548, 680); y = rng.randrange(880, 934)
    ellipse(x, y, 10, 7, (92, 52, 28))
    line(x - 7, y, x + 7, y, 3, (58, 32, 18))

# arm reaching down at an angle, paw STILL gripping the top of the mug
capsule(552, 622, 726, 676, 52, INK)
capsule(552, 622, 726, 676, 42, ORANGE)
for i in range(4):  # tabby bands on the guilty arm
    t = 0.22 + i * 0.19
    x = 552 + (726 - 552) * t; y = 622 + (676 - 622) * t
    line(x - 14, y - 38, x + 16, y + 38, 9, TABBY)
ellipse(748, 676, 62, 48, INK)
ellipse(748, 672, 52, 40, ORANGE_L)
for i, dx in enumerate((-38, -13, 13, 38)):  # toes curled over the mug body
    ellipse(748 + dx, 708, 15, 21, ORANGE)
    line(748 + dx, 694, 748 + dx, 724, 5, ORANGE_D)
ellipse(726, 652, 24, 13, (255, 214, 160), a=0.8)

# steam curls rising off the spill, soft teal-white so they read as vapour
for (sx, sy, s) in [(962, 828, 0.9)]:
    pts = []
    for i in range(25):
        t = i / 24
        pts.append((sx + math.sin(t * 5.2) * 26 * s, sy - t * 120 * s))
    for i in range(len(pts) - 1):
        line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 7,
             (214, 240, 234))

# ---------- caption banner ----------
rect(0, 942, W - 1, H - 1, (34, 26, 38))
rect(0, 942, W - 1, 950, RED)
FONT = {
    'G': ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    'R': ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'V': ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    'I': ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    'T': ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    'Y': ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    'D': ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    '.': ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ' ': ["00000"] * 7,
}
msg = "GRAVITY DID IT."
scale = 9
tw = len(msg) * 6 * scale - scale
x0 = (W - tw) // 2; y0 = 942 + (82 - 7 * scale) // 2 + 4
for ci, ch in enumerate(msg):
    glyph = FONT[ch]
    for gy, row in enumerate(glyph):
        for gx, bit in enumerate(row):
            if bit == '1':
                rect(x0 + (ci * 6 + gx) * scale + 3, y0 + gy * scale + 3,
                     x0 + (ci * 6 + gx + 1) * scale + 2,
                     y0 + (gy + 1) * scale + 2, (120, 30, 40))
                rect(x0 + (ci * 6 + gx) * scale, y0 + gy * scale,
                     x0 + (ci * 6 + gx + 1) * scale - 1,
                     y0 + (gy + 1) * scale - 1, CREAM)

# ---------- grain + vignette ----------
# 2x2 block grain: painterly texture that still compresses under 1 MiB
for by in range(0, H, 2):
    vy = abs(by - 512) / 512
    for bx in range(0, W, 2):
        n = rng.randint(-12, 12)
        vx = abs(bx - 512) / 512
        dark = 1.0 - 0.16 * max(0.0, (vx * vx + vy * vy) - 0.55)
        for yy in (by, by + 1):
            base = yy * W * 3
            for xx in (bx, bx + 1):
                i = base + xx * 3
                px[i] = clamp((px[i] + n) * dark)
                px[i + 1] = clamp((px[i + 1] + n) * dark)
                px[i + 2] = clamp((px[i + 2] + n) * dark)


def write_png(path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(1)  # Sub filter: each byte minus the pixel to its left
        row = px[y * stride:(y + 1) * stride]
        filt = bytearray(stride)
        filt[:3] = row[:3]
        for i in range(3, stride):
            filt[i] = (row[i] - row[i - 3]) & 0xff
        raw += filt
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        size = write_png(out)
    except OSError:
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "entry.png")
        size = write_png(out)
    print(out, size)


if __name__ == "__main__":
    main()
