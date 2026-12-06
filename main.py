#!/usr/bin/env python3
"""The Sunday Globe - one-page newspaper front page for 6 December 2026.

Pure standard library. All news is baked into this file; all glyphs come
from the embedded bitmap font data in fontdata.py (rendered once on the
build machine), so the program needs no network, no font files and no
third-party packages at grade time.

Writes /output/entry.png (1024x1024, PNG, under 1 MiB).
"""

import base64
import os
import struct
import zlib

from fontdata import FONTS

W, H = 1024, 1024

# ---------------------------------------------------------------- palette
PAPER = (247, 242, 231)
INK = (26, 26, 26)
RED = (163, 22, 33)
NAVY = (31, 58, 95)
GOLD = (201, 162, 39)
GREY = (110, 106, 96)
RULE = (190, 182, 164)
WHITE = (250, 248, 242)

# ---------------------------------------------------------------- fonts
_FONTS = {}


def _load_fonts():
    for key, spec in FONTS.items():
        glyphs = {}
        for ch, g in spec["glyphs"].items():
            raw = base64.b64decode(g["b"]) if "b" in g else b""
            glyphs[ch] = (g["a"], g.get("x", 0), g.get("y", 0),
                          g.get("w", 0), g.get("h", 0), raw)
        _FONTS[key] = (spec["ascent"], spec["descent"], glyphs)


_load_fonts()


def text_width(font, s):
    _, _, glyphs = _FONTS[font]
    total = 0
    for ch in s:
        g = glyphs.get(ch)
        if g is None:
            g = glyphs.get("?", (0, 0, 0, 0, 0, b""))
        total += g[0]
    return total


def wrap(font, s, width):
    """Greedy word wrap; returns a list of lines."""
    lines = []
    for chunk in s.split("\n"):
        words = chunk.split(" ")
        cur = ""
        for word in words:
            trial = word if not cur else cur + " " + word
            if text_width(font, trial) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur or not lines:
            lines.append(cur)
    return lines


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w=W, h=H, bg=PAPER):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)
        self.clip = (0, 0, w, h)
        self.fill_rect(0, 0, w, h, bg)

    def set_clip(self, x, y, w, h):
        self.clip = (x, y, x + w, y + h)

    def clear_clip(self):
        self.clip = (0, 0, self.w, self.h)

    def _idx(self, x, y):
        return (y * self.w + x) * 3

    def set(self, x, y, c):
        cx0, cy0, cx1, cy1 = self.clip
        if cx0 <= x < cx1 and cy0 <= y < cy1:
            i = self._idx(x, y)
            self.px[i], self.px[i + 1], self.px[i + 2] = c

    def blend(self, x, y, c, alpha):
        """Blend colour c over the pixel with alpha 0..15."""
        if alpha <= 0:
            return
        cx0, cy0, cx1, cy1 = self.clip
        if not (cx0 <= x < cx1 and cy0 <= y < cy1):
            return
        if alpha >= 15:
            self.set(x, y, c)
            return
        i = self._idx(x, y)
        a = alpha / 15.0
        self.px[i] = int(c[0] * a + self.px[i] * (1 - a))
        self.px[i + 1] = int(c[1] * a + self.px[i + 1] * (1 - a))
        self.px[i + 2] = int(c[2] * a + self.px[i + 2] * (1 - a))

    def fill_rect(self, x, y, w, h, c):
        cx0, cy0, cx1, cy1 = self.clip
        x0, y0 = max(cx0, x), max(cy0, y)
        x1, y1 = min(cx1, x + w), min(cy1, y + h)
        for yy in range(y0, y1):
            i = self._idx(x0, yy)
            for xx in range(x0, x1):
                self.px[i], self.px[i + 1], self.px[i + 2] = c
                i += 3

    def hline(self, x, y, w, c, thick=1):
        self.fill_rect(x, y, w, thick, c)

    def vline(self, x, y, h, c, thick=1):
        self.fill_rect(x, y, thick, h, c)

    def vgrad(self, x, y, w, h, c1, c2):
        for yy in range(h):
            t = yy / max(1, h - 1)
            c = tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3))
            self.fill_rect(x, y + yy, w, 1, c)

    def circle(self, cx, cy, r, c):
        for yy in range(cy - r, cy + r + 1):
            dy = yy - cy
            dx = int((r * r - dy * dy) ** 0.5) if r * r - dy * dy >= 0 else 0
            self.fill_rect(cx - dx, yy, dx * 2 + 1, 1, c)

    def ellipse(self, cx, cy, rx, ry, c):
        for yy in range(cy - ry, cy + ry + 1):
            dy = (yy - cy) / ry
            dx = int(rx * (1 - dy * dy) ** 0.5) if 1 - dy * dy >= 0 else 0
            self.fill_rect(cx - dx, yy, dx * 2 + 1, 1, c)

    def polygon(self, pts, c):
        """Scanline fill for a simple polygon."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for yy in range(max(0, min(ys)), min(self.h, max(ys) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    t = (yy - y0) / (y1 - y0)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                x0 = max(0, int(xs[k]))
                x1 = min(self.w, int(xs[k + 1]) + 1)
                if x1 > x0:
                    self.fill_rect(x0, yy, x1 - x0, 1, c)

    def line(self, x0, y0, x1, y1, c, thick=1):
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        r = max(0, thick // 2)
        while True:
            self.circle(x0, y0, r, c)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    # ------------------------------------------------------------ text
    def draw_text(self, x, baseline, font, s, c, align="l"):
        ascent, _, glyphs = _FONTS[font]
        width = text_width(font, s)
        if align == "c":
            x -= width // 2
        elif align == "r":
            x -= width
        cx = x
        for ch in s:
            g = glyphs.get(ch)
            if g is None:
                g = glyphs["?"]
            adv, gx, gy, gw, gh, raw = g
            if raw:
                top = baseline - ascent + gy
                for row in range(gh):
                    for col in range(gw):
                        byte = raw[(row * gw + col) // 2]
                        nib = (byte >> 4) if (row * gw + col) % 2 == 0 else (byte & 0x0F)
                        if nib:
                            self.blend(cx + gx + col, top + row, c, nib)
            cx += adv
        return width

    def draw_para(self, x, y_top, w, font, s, c, leading):
        """Draw wrapped paragraph; y_top is the top of the first line's
        ascent. Returns the y just below the last line's descent."""
        ascent, descent, _ = _FONTS[font]
        y = y_top
        for line in wrap(font, s, w):
            self.draw_text(x, y + ascent, font, line, c)
            y += leading
        return y - leading + ascent + descent


# ---------------------------------------------------------------- scenes
def scene_hormuz(cv, x, y, w, h):
    """Dusk over the Strait of Hormuz: jet silhouette, drone boat."""
    cv.vgrad(x, y, w, int(h * 0.62), (43, 58, 103), (232, 130, 63))
    cv.fill_rect(x, y + int(h * 0.62), w, h - int(h * 0.62), (22, 50, 74))
    # sun low on the horizon
    cv.circle(x + int(w * 0.72), y + int(h * 0.52), 26, (247, 200, 115))
    # distant coastline
    cv.polygon([(x, y + int(h * 0.62)), (x + int(w * 0.30), y + int(h * 0.50)),
                (x + int(w * 0.55), y + int(h * 0.62))], (30, 34, 48))
    # jet silhouette (side view, nose left)
    jx, jy = x + int(w * 0.16), y + int(h * 0.30)
    cv.polygon([(jx, jy), (jx + 150, jy - 4), (jx + 185, jy + 2),
                (jx + 150, jy + 8), (jx + 30, jy + 10)], (22, 22, 26))
    cv.polygon([(jx + 95, jy - 2), (jx + 125, jy - 34), (jx + 140, jy - 30),
                (jx + 128, jy + 2)], (22, 22, 26))
    cv.polygon([(jx + 100, jy + 6), (jx + 128, jy + 34), (jx + 142, jy + 30),
                (jx + 130, jy + 8)], (22, 22, 26))
    cv.polygon([(jx + 150, jy - 4), (jx + 168, jy - 22), (jx + 176, jy - 20),
                (jx + 164, jy - 2)], (22, 22, 26))
    # sea glints
    for gy, gl in ((int(h * 0.68), 150), (int(h * 0.76), 110),
                   (int(h * 0.86), 180)):
        cv.fill_rect(x + 24, y + gy, gl, 2, (120, 160, 190))
    # drone boat: white hull, mast, wake
    bx, by = x + int(w * 0.62), y + int(h * 0.78)
    cv.polygon([(bx, by), (bx + 78, by), (bx + 66, by + 12), (bx + 8, by + 12)],
               (232, 230, 224))
    cv.fill_rect(bx + 38, by - 22, 3, 22, (200, 200, 196))
    cv.circle(bx + 39, by - 24, 4, (200, 60, 50))
    cv.fill_rect(bx - 14, by + 14, 104, 2, (200, 220, 235))
    cv.fill_rect(bx - 6, by + 19, 84, 2, (170, 200, 220))


def scene_gambia(cv, x, y, w, h):
    """Ballot drum in Gambian flag stripes, marbles, warm sand."""
    cv.fill_rect(x, y, w, h, (232, 201, 138))
    cv.circle(x + int(w * 0.82), y + 26, 20, (247, 200, 115))
    # drum: body with flag stripes (red, blue, green, white fimbriation)
    dx, dw = x + int(w * 0.30), int(w * 0.40)
    top, dh = y + 18, h - 40
    stripes = [(200, 40, 50), (250, 248, 242), (20, 80, 160),
               (250, 248, 242), (20, 120, 60)]
    sh = dh // len(stripes)
    for i, col in enumerate(stripes):
        cv.fill_rect(dx, top + i * sh, dw, sh, col)
    cv.ellipse(dx + dw // 2, top, dw // 2, 8, (120, 90, 60))
    cv.ellipse(dx + dw // 2, top + dh, dw // 2, 8, (90, 66, 44))
    # marbles dropping in and resting
    for mx, my, mc in ((dx + dw // 2 - 4, top - 16, (30, 90, 160)),
                       (dx + dw // 2 + 22, top - 30, (200, 40, 50)),
                       (dx + 14, top + dh + 12, (240, 240, 235)),
                       (dx + dw - 22, top + dh + 12, (20, 120, 60))):
        cv.circle(mx, my, 7, mc)
        cv.circle(mx - 2, my - 2, 2, (255, 255, 255))
    # ballot box at the side
    cv.fill_rect(x + 14, y + h - 34, 56, 30, (150, 110, 60))
    cv.fill_rect(x + 20, y + h - 40, 44, 6, (120, 86, 44))
    cv.fill_rect(x + 34, y + h - 52, 16, 12, (250, 248, 242))


def scene_tunnel(cv, x, y, w, h):
    """Tunnel mouth at night, truck, flames, smoke."""
    cv.fill_rect(x, y, w, h, (52, 52, 52))
    cx = x + w // 2
    # tunnel wall and arched mouth
    cv.fill_rect(x, y, w, h, (96, 96, 96))
    cv.circle(cx, y + h, int(w * 0.44), (24, 24, 24))
    cv.circle(cx, y + h, int(w * 0.34), (12, 12, 12))
    # road
    cv.polygon([(x + 30, y + h), (cx - 26, y + int(h * 0.62)),
                (cx + 26, y + int(h * 0.62)), (x + w - 30, y + h)],
               (70, 70, 70))
    cv.fill_rect(cx - 2, y + int(h * 0.72), 4, int(h * 0.26), (220, 200, 90))
    # truck silhouette inside the arch
    tx, ty = cx - 58, y + int(h * 0.58)
    cv.fill_rect(tx, ty, 84, 30, (16, 16, 16))
    cv.fill_rect(tx + 84, ty + 10, 32, 20, (16, 16, 16))
    cv.circle(tx + 22, ty + 32, 7, (8, 8, 8))
    cv.circle(tx + 92, ty + 32, 7, (8, 8, 8))
    # flames licking from the truck
    cv.polygon([(tx + 10, ty), (tx + 26, ty - 34), (tx + 40, ty - 8),
                (tx + 54, ty - 28), (tx + 70, ty)], (232, 120, 30))
    cv.polygon([(tx + 22, ty), (tx + 32, ty - 20), (tx + 44, ty - 4),
                (tx + 52, ty - 16), (tx + 58, ty)], (247, 200, 60))
    # smoke curling up
    for sx, sy, sr in ((cx - 30, y + 22, 12), (cx - 8, y + 12, 15),
                       (cx + 18, y + 20, 11)):
        cv.circle(sx, sy, sr, (150, 150, 150))


def scene_waltz(cv, x, y, w, h):
    """White House podium, US flag, microphone."""
    cv.fill_rect(x, y, w, h, NAVY)
    # US flag, left
    fx, fy, fw, fh = x + 16, y + 10, 92, 52
    for i in range(7):
        col = (178, 34, 52) if i % 2 == 0 else (250, 248, 242)
        cv.fill_rect(fx, fy + i * (fh // 7), fw, fh // 7 + 1, col)
    cv.fill_rect(fx, fy, 38, 28, (31, 58, 95))
    for r in range(3):
        for c in range(4):
            cv.circle(fx + 6 + c * 9, fy + 6 + r * 9, 2, WHITE)
    # White House colonnade silhouette
    wx = x + w - 128
    cv.fill_rect(wx, y + 16, 112, 34, (232, 228, 220))
    for i in range(5):
        cv.fill_rect(wx + 8 + i * 21, y + 22, 8, 28, (200, 196, 188))
    cv.polygon([(wx - 6, y + 16), (wx + 56, y - 2), (wx + 118, y + 16)],
               (232, 228, 220))
    # podium with seal
    px = x + w // 2 - 34
    cv.fill_rect(px, y + h - 34, 68, 34, (120, 86, 44))
    cv.fill_rect(px - 6, y + h - 40, 80, 6, (150, 110, 60))
    cv.circle(x + w // 2, y + h - 20, 11, GOLD)
    cv.circle(x + w // 2, y + h - 20, 7, NAVY)
    # microphone
    cv.line(x + w // 2 - 22, y + h - 40, x + w // 2 - 10, y + h - 58,
            INK, 3)
    cv.circle(x + w // 2 - 9, y + h - 60, 5, INK)


def scene_nvidia(cv, x, y, w, h):
    """Green chip on dark board, circuit traces, rising arrow."""
    cv.fill_rect(x, y, w, h, (13, 40, 24))
    cx, cy = x + w // 2 - 10, y + h // 2
    # circuit traces
    for ty in (y + 12, y + h - 12):
        cv.hline(x + 8, ty, w - 16, (60, 140, 80), 2)
    for tx in (x + 10, x + w - 10):
        cv.vline(tx, y + 8, h - 16, (60, 140, 80), 2)
    # chip
    cv.fill_rect(cx - 30, cy - 26, 60, 52, (16, 22, 18))
    for i in range(5):
        cv.fill_rect(cx - 38, cy - 22 + i * 10, 8, 4, GOLD)
        cv.fill_rect(cx + 30, cy - 22 + i * 10, 8, 4, GOLD)
    cv.fill_rect(cx - 30, cy - 30, 60, 4, GOLD)
    cv.fill_rect(cx - 30, cy + 26, 60, 4, GOLD)
    cv.fill_rect(cx - 18, cy - 14, 36, 28, (118, 185, 0))
    cv.fill_rect(cx - 18, cy - 14, 36, 4, (150, 220, 60))
    # rising arrow chart
    ax = x + w - 66
    cv.line(ax, y + h - 16, ax + 14, y + h - 34, (118, 185, 0), 3)
    cv.line(ax + 14, y + h - 34, ax + 28, y + h - 44, (118, 185, 0), 3)
    cv.line(ax + 28, y + h - 44, ax + 44, y + h - 62, (118, 185, 0), 3)
    cv.polygon([(ax + 44, y + h - 62), (ax + 32, y + h - 60),
                (ax + 42, y + h - 48)], (118, 185, 0))


def scene_mine(cv, x, y, w, h):
    """Open-pit mine: mountains, headframe tower, truck."""
    cv.vgrad(x, y, w, h, (222, 214, 190), (196, 170, 130))
    cv.circle(x + int(w * 0.80), y + 16, 14, (247, 200, 115))
    # mountains
    cv.polygon([(x, y + h), (x + int(w * 0.34), y + int(h * 0.30)),
                (x + int(w * 0.62), y + h)], (140, 110, 80))
    cv.polygon([(x + int(w * 0.42), y + h), (x + int(w * 0.72), y + int(h * 0.42)),
                (x + w, y + h)], (120, 94, 66))
    # headframe (A-frame tower with wheel)
    hx = x + int(w * 0.22)
    base = y + h - 8
    cv.line(hx - 26, base, hx + 6, y + 12, (40, 36, 30), 5)
    cv.line(hx + 34, base, hx + 6, y + 12, (40, 36, 30), 5)
    cv.line(hx - 18, base - 22, hx + 26, base - 22, (40, 36, 30), 4)
    cv.circle(hx + 6, y + 14, 9, (40, 36, 30))
    cv.circle(hx + 6, y + 14, 4, (200, 190, 170))
    # conveyor down to the pit
    cv.line(hx + 30, base - 26, x + w - 20, y + h - 22, (70, 60, 48), 4)
    # haul truck
    tx, ty = x + w - 78, y + h - 30
    cv.fill_rect(tx, ty, 46, 16, (200, 150, 40))
    cv.fill_rect(tx + 34, ty - 10, 16, 10, (200, 150, 40))
    cv.circle(tx + 12, ty + 17, 5, INK)
    cv.circle(tx + 38, ty + 17, 5, INK)


def scene_chess(cv, x, y, w, h):
    """Small chessboard with a white pawn and a black king."""
    sq = w // 8
    for r in range(8):
        for c in range(8):
            col = (238, 226, 200) if (r + c) % 2 == 0 else (90, 70, 50)
            cv.fill_rect(x + c * sq, y + r * sq, sq, sq, col)
    # white pawn on e4
    px, py = x + 4 * sq + sq // 2, y + 4 * sq + sq // 2
    cv.circle(px, py - 2, 3, WHITE)
    cv.polygon([(px - 4, py + 4), (px + 4, py + 4), (px + 2, py - 1),
                (px - 2, py - 1)], WHITE)
    # black king on d5
    kx, ky = x + 3 * sq + sq // 2, y + 3 * sq + sq // 2
    cv.circle(kx, ky - 1, 3, INK)
    cv.fill_rect(kx - 1, ky - 7, 2, 5, INK)
    cv.fill_rect(kx - 3, ky - 5, 6, 2, INK)
    cv.polygon([(kx - 4, ky + 4), (kx + 4, ky + 4), (kx + 2, ky),
                (kx - 2, ky)], INK)


# ---------------------------------------------------------------- page
def rule(cv, y, thick=1):
    cv.hline(28, y, 968, INK, thick)


def source_line(cv, x, baseline, text, width=968):
    cv.draw_text(x, baseline, "sansb13", text, RED)


def build():
    cv = Canvas()
    # --- masthead
    cv.hline(28, 14, 968, INK, 2)
    cv.draw_text(28, 34, "sansb13", "VOL. XII — No. 340", INK)
    cv.draw_text(996, 34, "sansb13", "WORLD EDITION", INK, align="r")
    cv.draw_text(512, 94, "serif58", "THE SUNDAY GLOBE", INK, align="c")
    cv.draw_text(512, 114, "sans13", "THE WORLD'S NEWS, ON ONE PAGE",
                 GREY, align="c")
    cv.draw_text(28, 134, "sansb13", "SUNDAY 6 DECEMBER 2026", INK)
    cv.draw_text(996, 134, "sansb13", "ONE PAGE • ONE DAY", INK, align="r")
    cv.hline(28, 142, 968, INK, 3)
    cv.hline(28, 147, 968, INK, 1)

    # --- lead story
    cv.draw_text(28, 172, "sansb13", "LEAD STORY — MIDDLE EAST", RED)
    cv.set_clip(28, 182, 430, 264)
    scene_hormuz(cv, 28, 182, 430, 264)
    cv.clear_clip()
    tx, tw = 480, 516
    y = cv.draw_para(tx, 182, tw, "serif30",
                     "US jet down over Strait of Hormuz; drone boat saves pilot",
                     INK, 36)
    y = cv.draw_para(tx, y + 12, tw, "sans16",
                     "A United States F-16 fighter went down near the Strait "
                     "of Hormuz and its pilot was rescued by an unmanned "
                     "American drone boat, officials said. The cause is under "
                     "investigation, with early reports pointing to a possible "
                     "missile strike.", INK, 22)
    # pull quote with red bar
    qy = y + 16
    cv.fill_rect(tx, qy, 4, 20, RED)
    cv.draw_para(tx + 14, qy, tw - 14, "sans16",
                 "\u201cThey have him 100%.\u201d — President Trump",
                 INK, 22)
    source_line(cv, tx, 446,
                "SOURCES: THE WALL STREET JOURNAL • AP — 6 DECEMBER 2026")
    rule(cv, 460)

    # --- row two: Gambia + China tunnel
    def row2_card(x, w, scene, kicker, headline, body, source):
        cv.set_clip(x, 470, w, 84)
        scene(cv, x, 470, w, 84)
        cv.clear_clip()
        cv.draw_text(x, 570, "sansb13", kicker, RED)
        y = cv.draw_para(x, 576, w, "serif22", headline, INK, 26)
        y = cv.draw_para(x, y + 6, w, "sans14", body, INK, 19)
        source_line(cv, x, 684, source)

    row2_card(28, 474, scene_gambia, "AFRICA — ELECTION",
              "Gambia votes as Barrow chases a third term",
              "Gambians voted on Saturday, dropping marbles into drums. "
              "Incumbent Adama Barrow, 61, is favoured to win a third term.",
              "REUTERS • AP — 6 DECEMBER 2026")
    row2_card(522, 474, scene_tunnel, "ASIA — DISASTER",
              "Tunnel truck fire kills 26 in Fujian",
              "A fire that began on a lorry inside the Jikeng tunnel in "
              "Fujian killed 26 people trapped inside, state media reported.",
              "SOUTH CHINA MORNING POST • XINHUA — 6 DECEMBER 2026")
    cv.vline(512, 470, 214, RULE, 1)
    rule(cv, 694)

    # --- row three: Waltz, Nvidia, Pakistan mine
    def row3_card(x, w, scene, kicker, headline, body, source):
        cv.set_clip(x, 708, w, 68)
        scene(cv, x, 708, w, 68)
        cv.clear_clip()
        cv.draw_text(x, 790, "sansb13", kicker, RED)
        y = cv.draw_para(x, 796, w, "serif20", headline, INK, 22)
        y = cv.draw_para(x, y + 4, w, "sans14", body, INK, 17)
        source_line(cv, x, 892, source)

    row3_card(28, 309, scene_waltz, "WASHINGTON",
              "Trump picks Waltz as press secretary",
              "Trump chose Mike Waltz, his UN ambassador, as press "
              "secretary.",
              "ASSOCIATED PRESS — 6 DEC 2026")
    row3_card(358, 309, scene_nvidia, "TECH — MARKETS",
              "Nvidia delays filing, flags weak controls",
              "Nvidia delayed its quarterly filing and flagged weak "
              "financial controls.",
              "REUTERS — 6 DECEMBER 2026")
    row3_card(688, 308, scene_mine, "SOUTH ASIA — SECURITY",
              "Gunmen seize hostages at Pakistan mine",
              "Five killed and foreigners taken hostage in an attack on "
              "Barrick's Reko Diq mine.",
              "REUTERS • AP — 6 DECEMBER 2026")
    cv.vline(347, 708, 184, RULE, 1)
    cv.vline(677, 708, 184, RULE, 1)
    rule(cv, 900)

    # --- bottom band: sport + in brief
    cv.draw_text(28, 918, "sansb13", "SPORT", RED)
    scene_chess(cv, 28, 924, 48, 48)
    cv.draw_text(88, 940, "serif20", "Gukesh draws again to stay level", INK)
    cv.draw_text(88, 958, "sans14",
                 "World champion Gukesh drew game eight with Sindarov.",
                 INK)
    source_line(cv, 88, 976, "THE HINDU • REUTERS — 6 DEC 2026")

    cv.draw_text(522, 918, "sansb13", "IN BRIEF", RED)
    cv.draw_text(522, 934, "sans14",
                 "PM Modi attends the police chiefs' conference in Tirupati.",
                 INK)
    source_line(cv, 522, 952,
                "PRESS INFORMATION BUREAU — 6 DECEMBER 2026")
    cv.draw_text(522, 970, "sans14",
                 "Henna joins UNESCO's heritage list; India's total hits 17.",
                 INK)
    source_line(cv, 522, 988, "UNESCO • THE DAILY JAGRAN — 6 DEC 2026")
    cv.vline(512, 906, 86, RULE, 1)

    # --- footer
    rule(cv, 996)
    cv.draw_text(512, 1016, "sans13",
                 "The Sunday Globe — Sunday 6 December 2026 — Every story "
                 "names its source and date", GREY, align="c")
    return cv


# ---------------------------------------------------------------- png out
def write_png(cv, path):
    raw = bytearray()
    for yy in range(cv.h):
        raw.append(0)  # filter: none
        raw += cv.px[yy * cv.w * 3:(yy + 1) * cv.w * 3]

    def chunk(typ, data):
        out = struct.pack(">I", len(data)) + typ + data
        out += struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def clear_output_dir(path):
    """Create /output if missing; empty it file by file. Never remove
    the directory itself: the grader mounts it as a volume, so deleting
    the mount point would fail the run (EBUSY)."""
    os.makedirs(path, exist_ok=True)
    for name in os.listdir(path):
        p = os.path.join(path, name)
        if os.path.isdir(p) and not os.path.islink(p):
            clear_output_dir(p)
            os.rmdir(p)
        else:
            os.unlink(p)


def main():
    outdir = "/output"
    clear_output_dir(outdir)
    cv = build()
    size = write_png(cv, os.path.join(outdir, "entry.png"))
    assert cv.w <= 1024 and cv.h <= 1024, "image over the size cap"
    assert size <= 1_048_576, "PNG over the 1 MiB cap: %d bytes" % size
    print("wrote /output/entry.png %dx%d %d bytes" % (cv.w, cv.h, size))


if __name__ == "__main__":
    main()
