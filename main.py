#!/usr/bin/env python3
"""Corgi astronaut slurping ramen in zero gravity.

Pure-stdlib rasterizer: scanline span fills at 2x supersampling,
box-downsampled to a 1024x1024 PNG written to /output/entry.png
(falls back to ./entry.png when /output is not writable).
"""
import math
import os
import random
import struct
import zlib

S = 2                      # supersampling factor
W = H = 1024 * S
buf = bytearray(W * H * 3)


def C(hexs):
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


# palette
NAVY = C("#101b3c"); SPACE = C("#0a1230"); WALL = C("#22304f")
WALL2 = C("#2b3d63"); METAL = C("#9fb4c7"); METAL_D = C("#5f7488")
EARTH = C("#2e7fd9"); EARTH_D = C("#1d5cab"); LAND = C("#4fbf7a")
LAND2 = C("#8fd66a"); CLOUD = C("#ffffff")
ORANGE = C("#e8893a"); ORANGE_D = C("#c96a24"); CREAM = C("#fff3e0")
PINK = C("#f6a8b8"); NOSE = C("#33222a"); EYE = C("#2a1a20")
SUIT = C("#f4f6f8"); SUIT_SH = C("#cfd9e2"); RED = C("#d93a3a")
TEAL = C("#1fb6a6"); GOLD = C("#f7c948"); NOODLE = C("#ffd873")
NOODLE_D = C("#e8a93d"); BROTH = C("#f59e42"); CUP = C("#e84b3c")
BROWN = C("#8a5a33"); DARK = C("#402a1e")


CLIP = None  # optional (cx, cy, r) in supersampled coords


def span(y, x0, x1, col, alpha=255):
    """Fill one horizontal span (supersampled coords)."""
    if y < 0 or y >= H:
        return
    if CLIP is not None:
        cx, cy, r = CLIP
        dy = y - cy
        if abs(dy) >= r:
            return
        dx = math.sqrt(r * r - dy * dy)
        x0 = max(x0, cx - dx); x1 = min(x1, cx + dx)
    x0 = max(0, int(x0)); x1 = min(W - 1, int(x1))
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        buf[i:i + n * 3] = bytes(col) * n
    else:
        a = alpha / 255.0; ia = 1 - a
        r, g, b = col
        for k in range(i, i + n * 3, 3):
            buf[k] = int(buf[k] * ia + r * a)
            buf[k + 1] = int(buf[k + 1] * ia + g * a)
            buf[k + 2] = int(buf[k + 2] * ia + b * a)


def ellipse(cx, cy, rx, ry, col, alpha=255, rot=0.0):
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    if rot == 0.0:
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y - cy) / ry
            if abs(t) >= 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            span(y, cx - dx, cx + dx, col, alpha)
    else:
        ca, sa = math.cos(rot), math.sin(rot)
        ext = math.sqrt((rx * ca) ** 2 + (ry * sa) ** 2)
        exty = math.sqrt((rx * sa) ** 2 + (ry * ca) ** 2)
        for y in range(int(cy - exty), int(cy + exty) + 1):
            # intersect rotated ellipse with scanline via sampling ends
            xs = []
            for x in range(int(cx - ext), int(cx + ext) + 1, 2):
                dx, dy = x - cx, y - cy
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                if u * u + v * v <= 1:
                    xs.append(x)
            if xs:
                span(y, xs[0], xs[-1], col, alpha)


def circle(cx, cy, r, col, alpha=255):
    ellipse(cx, cy, r, r, col, alpha)


def polygon(pts, col, alpha=255):
    p = [(x * S, y * S) for x, y in pts]
    ys = [q[1] for q in p]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(len(p)):
            x1, y1 = p[i]; x2, y2 = p[(i + 1) % len(p)]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(y, xs[i], xs[i + 1], col, alpha)


def rrect(x, y, w, h, r, col, alpha=255):
    polygon([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
              (x + w - r, y + h), (x + r, y + h), (x, y + h - r), (x, y + r)],
             col, alpha)
    for cx, cy in [(x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)]:
        circle(cx, cy, r, col, alpha)


def thick_line(pts, width, col, alpha=255):
    """Polyline with round joints, drawn as offset quads + joint discs."""
    r = width / 2
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L * r, dx / L * r
        polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                 (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, alpha)
    for x, y in pts:
        circle(x, y, r, col, alpha)


def bez(p0, p1, p2, n=40):
    pts = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        pts.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return pts


def curve(p0, p1, p2, width, col, alpha=255):
    thick_line(bez(p0, p1, p2), width, col, alpha)


def ring(cx, cy, r, width, col, a0=0, a1=360, alpha=255):
    pts = []
    steps = max(8, int(abs(a1 - a0) / 3))
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    thick_line(pts, width, col, alpha)


def heart(cx, cy, s, col):
    circle(cx - s * 0.45, cy - s * 0.25, s * 0.55, col)
    circle(cx + s * 0.45, cy - s * 0.25, s * 0.55, col)
    polygon([(cx - s * 0.95, cy - s * 0.05), (cx + s * 0.95, cy - s * 0.05),
             (cx, cy + s * 1.05)], col)


# ---------------------------------------------------------------- scene
def background():
    # spacecraft wall: vertical gradient
    for y in range(1024):
        t = y / 1024
        col = tuple(int(WALL[i] * (1 - t) + NAVY[i] * t) for i in range(3))
        for yy in range(y * S, (y + 1) * S):
            span(yy, 0, W - 1, col)
    # wall panels + rivets
    for x in (60, 880):
        rrect(x, 70, 90, 880, 18, WALL2)
        for y in range(120, 930, 110):
            circle(x + 45, y, 9, METAL_D)
            circle(x + 42, y - 3, 3, METAL)
    # blinking panel lights
    for i, col in enumerate([RED, GOLD, TEAL, GOLD]):
        circle(105, 180 + i * 46, 11, col)
        circle(101, 176 + i * 46, 4, CLOUD)
    # porthole: metal ring, then space inside
    circle(512, 440, 405, METAL_D)
    circle(512, 440, 388, METAL)
    circle(512, 440, 362, SPACE)
    for i in range(16):  # bolts around the ring
        a = i * math.pi / 8
        bx, by = 512 + 375 * math.cos(a), 440 + 375 * math.sin(a)
        circle(bx, by, 10, METAL_D)
        circle(bx - 3, by - 3, 3, CLOUD)
    # stars inside the porthole
    rng = random.Random(7)
    for _ in range(170):
        a = rng.uniform(0, 2 * math.pi); rr = 355 * math.sqrt(rng.random())
        x, y = 512 + rr * math.cos(a), 440 + rr * math.sin(a)
        r = rng.choice([1.6, 2.2, 3.0, 4.0])
        circle(x, y, r, CLOUD, alpha=rng.choice([140, 200, 255]))
    for x, y in [(300, 210), (760, 180), (700, 330), (250, 420)]:
        thick_line([(x - 14, y), (x + 14, y)], 4, CLOUD, alpha=200)
        thick_line([(x, y - 14), (x, y + 14)], 4, CLOUD, alpha=200)
    # Earth filling the bottom of the window (clipped to the porthole)
    global CLIP
    CLIP = (512 * S, 440 * S, 362 * S)
    circle(512, 1005, 405, EARTH)
    ellipse(512, 1010, 405, 390, EARTH_D, alpha=60)
    for cx, cy, rx, ry, col in [
            (300, 690, 115, 50, LAND), (455, 655, 88, 42, LAND2),
            (655, 685, 125, 54, LAND), (560, 760, 98, 40, LAND2),
            (355, 775, 78, 34, LAND), (720, 770, 70, 32, LAND2)]:
        ellipse(cx, cy, rx, ry, col)
    for cx, cy, rx in [(345, 650, 88), (615, 635, 108), (475, 725, 80),
                       (705, 740, 68), (285, 735, 58)]:
        ellipse(cx, cy, rx, 19, CLOUD, alpha=225)
        ellipse(cx + 30, cy - 14, rx * 0.55, 15, CLOUD, alpha=225)
    # atmosphere rim light along Earth's limb
    ring(512, 1005, 399, 10, C("#9fd8ff"), a0=205, a1=335, alpha=200)
    # Earth itself, big and unmistakable in the upper-right of the window
    circle(752, 242, 128, EARTH)
    ellipse(700, 205, 62, 34, LAND, rot=-0.4)
    ellipse(795, 285, 70, 36, LAND2, rot=0.3)
    ellipse(760, 240, 44, 24, LAND)
    for cx, cy, rx in [(715, 255, 58), (800, 200, 52), (745, 320, 64)]:
        ellipse(cx, cy, rx, 15, CLOUD, alpha=230)
    ring(752, 242, 124, 8, C("#9fd8ff"), a0=120, a1=300, alpha=190)
    CLIP = None
    # redraw the inner metal edge so the window frame stays crisp
    ring(512, 440, 364, 8, METAL)


def corgi():
    # tail wagging out behind the suit
    ellipse(238, 700, 62, 34, ORANGE, rot=-0.6)
    ellipse(205, 722, 34, 22, CREAM, rot=-0.6)
    # backpack
    rrect(212, 520, 120, 210, 34, TEAL)
    rrect(232, 545, 80, 60, 16, C("#159a8c"))
    circle(272, 660, 20, GOLD)
    circle(272, 660, 11, C("#fff0b3"))
    # floating legs (short corgi legs in suit trousers + boots)
    ellipse(365, 840, 88, 46, SUIT, rot=0.5)          # left leg kicked out
    ellipse(312, 882, 56, 36, RED, rot=0.5)           # boot
    ellipse(300, 868, 48, 13, C("#ffffff"), rot=0.5)
    ellipse(580, 855, 84, 44, SUIT, rot=-0.35)        # right leg
    ellipse(642, 882, 56, 36, RED, rot=-0.35)
    ellipse(654, 868, 48, 13, C("#ffffff"), rot=-0.35)
    # torso: plump white suit, slightly tilted as it floats
    ellipse(465, 665, 185, 175, SUIT, rot=-0.12)
    ellipse(465, 720, 150, 120, SUIT_SH, alpha=90, rot=-0.12)
    ellipse(465, 680, 118, 128, CREAM, rot=-0.12)     # belly panel
    # chest control pack with buttons
    rrect(400, 585, 130, 92, 20, METAL)
    rrect(412, 597, 106, 40, 10, NAVY)
    for i, col in enumerate([TEAL, GOLD, RED]):
        circle(435 + i * 30, 617, 9, col)
    for i, col in enumerate([RED, TEAL, GOLD, TEAL]):
        circle(428 + i * 26, 657, 8, col)
    # mission patch
    circle(565, 590, 30, NAVY)
    circle(565, 590, 30, GOLD, alpha=0)
    ring(565, 590, 27, 5, GOLD)
    heart(565, 588, 13, RED)
    # left arm waving / paddling in zero-g
    curve((330, 620), (225, 575), (205, 470), 74, SUIT)
    curve((330, 620), (225, 575), (205, 470), 74, SUIT_SH, alpha=0)
    circle(205, 462, 42, SUIT)                        # glove
    circle(205, 462, 30, ORANGE)                      # paw showing
    for dx in (-18, 0, 18):
        ellipse(205 + dx, 438, 9, 13, ORANGE_D)
    ellipse(205, 472, 15, 11, PINK)                   # paw pad
    # right arm reaching to the ramen cup
    curve((590, 640), (700, 660), (735, 590), 74, SUIT)
    # ---- head ----
    # pointy corgi ears
    polygon([(330, 330), (300, 150), (430, 235)], ORANGE)
    polygon([(345, 305), (328, 195), (408, 248)], PINK)
    polygon([(560, 235), (640, 140), (625, 340)], ORANGE)
    polygon([(572, 248), (622, 192), (606, 308)], PINK)
    # face
    ellipse(472, 375, 168, 152, ORANGE)
    ellipse(472, 300, 120, 70, ORANGE_D, alpha=70)    # top shading
    # white blaze + muzzle
    polygon([(445, 245), (500, 245), (515, 420), (430, 420)], CREAM)
    ellipse(472, 455, 108, 74, CREAM)
    ellipse(385, 445, 52, 40, CREAM)
    ellipse(560, 445, 52, 40, CREAM)
    # happy closed-ish eyes: big shiny ovals with lids raised
    for cx in (395, 550):
        ellipse(cx, 365, 27, 34, EYE)
        circle(cx - 9, 350, 10, CLOUD)
        circle(cx + 9, 380, 5, CLOUD)
    # raised brows (delight)
    curve((362, 318), (395, 300), (428, 316), 10, ORANGE_D)
    curve((518, 316), (550, 300), (583, 318), 10, ORANGE_D)
    # blush
    ellipse(345, 430, 30, 17, PINK, alpha=190)
    ellipse(600, 430, 30, 17, PINK, alpha=190)
    # nose + open slurping mouth
    ellipse(472, 432, 30, 21, NOSE)
    ellipse(461, 424, 10, 6, CLOUD, alpha=200)
    ellipse(472, 492, 44, 34, C("#7a2e35"))           # open mouth
    ellipse(472, 510, 30, 17, PINK)                   # tongue
    # helmet bubble over the head
    circle(472, 360, 215, C("#bfe6ff"), alpha=42)
    ring(472, 360, 215, 7, C("#dff3ff"), alpha=210)
    curve((335, 240), (405, 185), (495, 178), 11, CLOUD, alpha=150)
    curve((302, 305), (292, 380), (318, 455), 9, CLOUD, alpha=110)
    # helmet neck ring: a slim metal collar under the chin
    ellipse(472, 568, 108, 26, METAL_D)
    ellipse(472, 563, 108, 23, METAL)
    ellipse(472, 561, 80, 16, SUIT_SH)
    for bx in (405, 472, 540):
        circle(bx, 572, 6, METAL_D)


def ramen():
    # chopsticks from paw (drawn under paw, over cup)
    thick_line([(748, 575), (905, 430)], 13, BROWN)
    thick_line([(762, 600), (925, 485)], 13, C("#a06a3a"))
    # cup body (instant ramen pot), tilted as it floats
    polygon([(640, 640), (855, 640), (822, 820), (675, 820)], CUP)
    polygon([(640, 640), (855, 640), (845, 700), (652, 700)], C("#f26a55"))
    ellipse(748, 640, 108, 30, C("#fff6ea"))          # rim
    ellipse(748, 640, 92, 23, BROTH)                  # broth surface
    # label stripe + noodle swirl logo on the cup
    polygon([(660, 725), (838, 725), (830, 775), (668, 775)], C("#fff6ea"))
    ring(748, 750, 17, 7, CUP)
    ring(748, 750, 8, 6, GOLD)
    # noodle mound in the cup
    for cx, cy, rx in [(700, 632, 42), (748, 622, 48), (798, 632, 40)]:
        ellipse(cx, cy, rx, 20, NOODLE)
    for i in range(5):
        curve((672 + i * 8, 630), (748, 600 + i * 7), (826 - i * 8, 630),
              7, NOODLE_D if i % 2 else NOODLE)
    # narutomaki + egg halves bobbing in the broth
    circle(688, 640, 17, CLOUD); ring(688, 640, 9, 6, PINK)
    ellipse(812, 642, 20, 15, CLOUD); circle(812, 642, 9, GOLD)
    # lifted noodle bundle: strands from cup up to the mouth
    for i, dx in enumerate(range(-34, 38, 12)):
        col = NOODLE if i % 2 else NOODLE_D
        curve((748 + dx, 625), (625 + dx, 515), (478 + dx // 4, 490),
              8, col)
    # one heroic strand escaping into zero gravity, curling away
    pts = []
    for i in range(61):
        t = i / 60
        pts.append((800 + 130 * t + 26 * math.sin(t * 9),
                    600 - 190 * t + 30 * math.cos(t * 7)))
    thick_line(pts, 8, NOODLE)
    thick_line(pts[::3], 3, NOODLE_D)
    # paw gripping the chopsticks
    circle(742, 588, 40, SUIT)
    circle(742, 588, 29, ORANGE)
    for dx in (-16, 2, 18):
        ellipse(742 + dx, 566, 9, 13, ORANGE_D)
    # floating broth droplets with highlights
    for cx, cy, r in [(620, 430, 17), (665, 355, 12), (880, 560, 15),
                      (905, 660, 11), (585, 300, 10), (850, 300, 13),
                      (180, 640, 12), (150, 330, 10)]:
        circle(cx, cy, r, BROTH)
        circle(cx - r // 3, cy - r // 3, max(3, r // 3), C("#ffe3b3"))
    # steam curls (they drift sideways in space, of course)
    for x0, y0 in [(700, 585), (790, 580)]:
        pts = [(x0 + 22 * math.sin(i / 6), y0 - i * 7) for i in range(13)]
        thick_line(pts, 7, CLOUD, alpha=130)
    # hearts of pure noodle joy
    heart(150, 205, 26, RED)
    heart(880, 215, 20, PINK)
    heart(845, 130, 14, RED)


def foreground():
    # tether cord curling from the backpack
    pts = []
    for i in range(81):
        t = i / 80
        pts.append((250 - 130 * t + 40 * math.sin(t * 10),
                    700 + 230 * t))
    thick_line(pts, 9, GOLD)
    thick_line(pts[::4], 4, C("#c9930a"))
    # a stray floating noodle near the boot, for comedy
    pts = [(430 + 16 * math.sin(i / 5), 930 - i * 4) for i in range(16)]
    thick_line(pts, 7, NOODLE)
    circle(505, 905, 12, BROTH)
    circle(501, 901, 4, C("#ffe3b3"))


def write_png(path):
    # box downsample 2x -> 1024x1024
    out = bytearray(1024 * 1024 * 3)
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + x * 6; i1 = r1 + x * 6; j = o + x * 3
            out[j] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[j + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4]) >> 2
            out[j + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5]) >> 2
    raw = bytearray()
    for y in range(1024):
        raw.append(0)
        raw += out[y * 3072:(y + 1) * 3072]
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    background()
    corgi()
    ramen()
    foreground()
    target = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        n = write_png(target)
    except OSError:
        target = os.path.join(os.getcwd(), "entry.png")
        n = write_png(target)
    print(f"wrote {target} 1024x1024 {n} bytes")


if __name__ == "__main__":
    main()
