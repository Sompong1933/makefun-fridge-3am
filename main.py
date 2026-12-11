#!/usr/bin/env python3
"""The Fridge at 3 A.M. — one image, one joke.

A cake has lost a slice. A trail of cream footprints crosses the shelf to a
pickle frozen in the milk carton's flashlight beam: frosting beard, fork in
one hand, the missing slice on a plate in the other, while every other food
on the shelf points at him. Pure standard library: the scene is rasterised
by hand (scanline shapes, 2x supersampling) and written as a 1024x1024 PNG.
"""

import math
import os
import struct
import sys
import zlib

S = 2                      # supersample factor
W = H = 1024 * S


def C(hexs):
    return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def span(self, y, x0, x1, col, alpha=1.0):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        row = y * self.w * 3
        if alpha >= 1.0:
            self.px[row + x0 * 3:row + (x1 + 1) * 3] = bytes(col) * (x1 - x0 + 1)
        else:
            ia = 1.0 - alpha
            for x in range(x0, x1 + 1):
                i = row + x * 3
                self.px[i] = int(self.px[i] * ia + col[0] * alpha)
                self.px[i + 1] = int(self.px[i + 1] * ia + col[1] * alpha)
                self.px[i + 2] = int(self.px[i + 2] * ia + col[2] * alpha)

    def rect(self, x, y, w, h, col, alpha=1.0):
        for yy in range(int(y), int(y + h)):
            self.span(yy, x, x + w - 1, col, alpha)

    def vgrad(self, x, y, w, h, top, bot):
        for i in range(int(h)):
            t = i / max(1, h - 1)
            col = tuple(int(top[k] + (bot[k] - top[k]) * t) for k in range(3))
            self.span(int(y) + i, x, x + w - 1, col)

    def ellipse(self, cx, cy, rx, ry, col, alpha=1.0):
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span(yy, cx - dx, cx + dx, col, alpha)

    def rrect(self, x, y, w, h, r, col, alpha=1.0):
        r = min(r, w / 2, h / 2)
        for yy in range(int(y), int(y + h)):
            if yy < y + r:
                dy = (y + r) - yy
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            elif yy > y + h - r:
                dy = yy - (y + h - r)
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            else:
                inset = 0
            self.span(yy, x + inset, x + w - 1 - inset, col, alpha)

    def poly(self, pts, col, alpha=1.0):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    nodes.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(yy, nodes[i], nodes[i + 1], col, alpha)

    def line(self, x0, y0, x1, y1, width, col, alpha=1.0):
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) / (width * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                         width / 2, width / 2, col, alpha)

    def arc(self, cx, cy, r, a0, a1, width, col, alpha=1.0):
        steps = max(4, int(abs(a1 - a0) * r / (width * 0.35)))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.ellipse(cx + r * math.cos(a), cy + r * math.sin(a),
                         width / 2, width / 2, col, alpha)

    def outline_ellipse(self, cx, cy, rx, ry, width, col, alpha=1.0):
        steps = max(24, int(2 * math.pi * max(rx, ry) / (width * 0.35)))
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            self.ellipse(cx + rx * math.cos(a), cy + ry * math.sin(a),
                         width / 2, width / 2, col, alpha)


def P(v):
    """Scene coordinates are authored at 1024; scale to canvas."""
    return v * S


class Pen:
    """Thin wrapper so the scene below reads in 1024-space."""

    def __init__(self, cv):
        self.cv = cv

    def rect(self, x, y, w, h, col, a=1.0):
        self.cv.rect(P(x), P(y), P(w), P(h), col, a)

    def vgrad(self, x, y, w, h, top, bot):
        self.cv.vgrad(P(x), P(y), P(w), P(h), top, bot)

    def ell(self, cx, cy, rx, ry, col, a=1.0):
        self.cv.ellipse(P(cx), P(cy), P(rx), P(ry), col, a)

    def rr(self, x, y, w, h, r, col, a=1.0):
        self.cv.rrect(P(x), P(y), P(w), P(h), P(r), col, a)

    def poly(self, pts, col, a=1.0):
        self.cv.poly([(P(x), P(y)) for x, y in pts], col, a)

    def line(self, x0, y0, x1, y1, w, col, a=1.0):
        self.cv.line(P(x0), P(y0), P(x1), P(y1), P(w), col, a)

    def arc(self, cx, cy, r, a0, a1, w, col, a=1.0):
        self.cv.arc(P(cx), P(cy), P(r), a0, a1, P(w), col, a)

    def ring(self, cx, cy, rx, ry, w, col, a=1.0):
        self.cv.outline_ellipse(P(cx), P(cy), P(rx), P(ry), P(w), col, a)


INK = C("1d2438")
WHITE = C("ffffff")
CREAM = C("fff3d6")


def eye(p, cx, cy, r, look_x=0.35, look_y=0.0, lid=0.0):
    p.ell(cx, cy, r, r * 1.12, WHITE)
    p.ring(cx, cy, r, r * 1.12, 3.5, INK)
    p.ell(cx + look_x * r, cy + look_y * r, r * 0.42, r * 0.42, INK)
    p.ell(cx + look_x * r - r * 0.14, cy + look_y * r - r * 0.16,
          r * 0.13, r * 0.13, WHITE)
    if lid > 0:
        p.ell(cx, cy - r * 1.12 + lid * r, r, lid * r, C("f2c894"))


def gasp(p, cx, cy, r):
    p.ell(cx, cy, r, r * 1.25, C("5b2333"))
    p.ring(cx, cy, r, r * 1.25, 3.5, INK)
    p.ell(cx, cy + r * 0.55, r * 0.55, r * 0.4, C("e56b8c"))


def arm_point(p, x0, y0, x1, y1, col):
    p.line(x0, y0, x1, y1, 19, INK, 0.28)
    p.line(x0, y0, x1, y1, 14, col)
    p.ell(x1, y1, 11, 11, col)                       # hand
    p.line(x1, y1, x1 + 30, y1 - 5, 10, INK, 0.28)
    p.line(x1, y1, x1 + 30, y1 - 5, 7, col)          # pointing finger


def draw():
    cv = Canvas(W, H)
    p = Pen(cv)

    # ---- dark kitchen around the fridge ---------------------------------
    p.vgrad(0, 0, 1024, 1024, C("131a38"), C("05070f"))
    for sx, sy, sr in [(60, 90, 3), (150, 40, 2), (950, 70, 3), (890, 30, 2),
                       (40, 420, 2), (985, 380, 2), (70, 880, 2), (960, 900, 3)]:
        p.ell(sx, sy, sr, sr, C("cfd8ff"), 0.7)
    p.ell(512, 512, 470, 470, C("2c4a73"), 0.35)     # light spill

    # ---- fridge shell ----------------------------------------------------
    p.rr(64, 40, 896, 944, 36, C("8fa9ba"))          # outer frame
    p.rr(64, 40, 896, 944, 36, C("000000"), 0.0)
    p.rr(92, 68, 840, 888, 24, C("b9d4e2"))          # inner wall
    p.vgrad(120, 96, 784, 832, C("e8f4f8"), C("a9c6d6"))
    # wall shading at the sides
    p.rect(92, 68, 34, 888, C("7fa3b8"), 0.55)
    p.rect(898, 68, 34, 888, C("7fa3b8"), 0.55)

    # bulb + glow
    p.ell(512, 118, 150, 90, C("fff2b8"), 0.45)
    p.ell(512, 118, 84, 52, C("fff7cf"), 0.6)
    p.rr(472, 84, 80, 20, 8, C("5b7183"))
    p.ell(512, 126, 34, 26, C("fffbe8"))
    p.ring(512, 126, 34, 26, 4, C("d9b84a"))

    # clock: 3:00 sharp
    p.ell(842, 178, 56, 56, WHITE)
    p.ring(842, 178, 56, 56, 7, C("33506b"))
    for k in range(12):
        a = k * math.pi / 6
        p.line(842 + 42 * math.cos(a), 178 + 42 * math.sin(a),
               842 + 50 * math.cos(a), 178 + 50 * math.sin(a), 4, C("33506b"))
    p.line(842, 178, 842, 140, 7, INK)               # minute hand up
    p.line(842, 178, 876, 178, 9, C("e23b3b"))       # hour hand on 3
    p.ell(842, 178, 7, 7, INK)

    # ---- top shelf: sleepy jars -----------------------------------------
    def jar(x, y, w, h, body, lid_col, sleepy=True):
        p.rr(x, y, w, h, 14, body)
        p.rr(x - 4, y - 16, w + 8, 22, 8, lid_col)
        p.rect(x + 8, y + 14, 10, h - 40, WHITE, 0.35)
        if sleepy:
            p.arc(x + w * 0.34, y + h * 0.48, 9, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
            p.arc(x + w * 0.66, y + h * 0.48, 9, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
            p.ell(x + w * 0.5, y + h * 0.68, 6, 8, C("5b2333"))

    jar(150, 196, 84, 104, C("e2543e"), C("f2c14e"))          # jam
    jar(262, 212, 70, 88, C("7fb069"), C("33506b"))           # pesto
    # soda cans
    for i, col in enumerate([C("3e7cb1"), C("e23b3b")]):
        x = 368 + i * 66
        p.rr(x, 206, 54, 94, 10, col)
        p.rect(x, 206, 54, 14, C("cfd8dc"))
        p.arc(x + 18, 252, 8, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
        p.arc(x + 37, 252, 8, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    # yogurt with a tiny party hat, wide awake
    p.poly([(540, 300), (556, 222), (612, 222), (628, 300)], C("f7f3e8"))
    p.rr(548, 206, 72, 20, 8, C("e56b8c"))
    p.poly([(584, 206), (606, 158), (628, 206)], C("f2c14e"))
    p.ell(606, 156, 10, 10, C("e23b3b"))
    eye(p, 572, 256, 11, 0.4)
    eye(p, 600, 256, 11, 0.4)
    p.arc(586, 276, 10, 0.1 * math.pi, 0.9 * math.pi, 4, INK)
    jar(664, 204, 78, 96, C("f2a541"), C("8a4b2a"))           # honey-ish
    # shelf slab
    p.rect(120, 300, 784, 16, C("eef7fa"))
    p.rect(120, 316, 784, 10, C("7fa3b8"), 0.6)

    SHELF = 684                                       # main shelf surface

    # light cone from the bulb onto the main shelf
    p.poly([(512, 140), (180, SHELF), (880, SHELF)], C("fff2b8"), 0.16)

    # shadows on the shelf
    for cx, rx in [(182, 74), (392, 150), (566, 62), (652, 44), (722, 40), (838, 66)]:
        p.ell(cx, SHELF + 6, rx, 13, C("33506b"), 0.30)

    # ---- milk carton, standing guard with a flashlight -------------------
    mx = 182
    p.poly([(mx - 58, 470), (mx - 58, SHELF), (mx + 58, SHELF), (mx + 58, 470)],
           C("f4f9fc"))
    p.poly([(mx - 58, 470), (mx, 414), (mx + 58, 470)], C("3e7cb1"))   # gable
    p.poly([(mx - 58, 470), (mx + 58, 470), (mx + 58, 520), (mx - 58, 520)],
           C("3e7cb1"))
    p.ell(mx, 626, 26, 24, C("bcd9ea"))               # label blob
    p.ell(mx - 10, 622, 8, 10, C("3e7cb1"))
    p.ell(mx + 12, 634, 10, 8, C("3e7cb1"))
    # stern guard face, eyes locked right
    eye(p, mx - 24, 548, 15, 0.55, 0.1)
    eye(p, mx + 24, 548, 15, 0.55, 0.1)
    p.line(mx - 40, 522, mx - 10, 532, 7, INK)        # angry brows
    p.line(mx + 40, 522, mx + 10, 532, 7, INK)
    p.line(mx - 16, 584, mx + 16, 584, 6, INK)        # flat mouth
    # little feet
    p.ell(mx - 30, SHELF + 2, 24, 10, C("33506b"))
    p.ell(mx + 30, SHELF + 2, 24, 10, C("33506b"))
    # arm + flashlight (beam drawn later, over the accusers)
    p.line(mx + 52, 580, mx + 82, 614, 15, C("f4f9fc"))
    p.ell(mx + 84, 616, 12, 12, C("f4f9fc"))

    # ---- the cake, one slice gone, pretending nothing happened -----------
    cx0, cx1, cy0 = 286, 486, 486
    p.ell(386, SHELF - 4, 148, 26, C("cfd8dc"))       # plate
    p.ell(386, SHELF - 10, 132, 20, C("eef3f6"))
    p.rr(cx0, cy0, cx1 - cx0, SHELF - cy0 - 12, 18, C("f6c6d9"))   # sponge pink
    p.rect(cx0, 566, cx1 - cx0, 26, CREAM)            # cream layer
    p.rect(cx0, 622, cx1 - cx0, 22, C("e56b8c"))      # jam layer
    # frosting cap with drips
    p.rr(cx0 - 6, cy0 - 26, cx1 - cx0 + 12, 52, 24, C("fff7fa"))
    for dx, dl in [(16, 34), (58, 52), (104, 30), (150, 48), (196, 32)]:
        p.ell(cx0 + dx, cy0 + 18 + dl / 2, 17, dl / 2 + 12, C("fff7fa"))
    # cherries
    for chx in (312, 372):
        p.line(chx, cy0 - 34, chx + 12, cy0 - 58, 4, C("4a7c59"))
        p.ell(chx, cy0 - 26, 17, 17, C("d7263d"))
        p.ell(chx - 6, cy0 - 33, 5, 5, WHITE, 0.85)
    # the missing slice: right end cut away, layered cut face exposed
    cut = cx1 - 64
    p.rect(cut, cy0 - 34, cx1 - cut + 16, SHELF - cy0 + 26, C("c9dde8"))
    p.rect(cut - 4, cy0 + 30, 10, SHELF - cy0 - 42, C("f9e2ec"))
    p.rect(cut - 4, 566, 10, 26, CREAM)
    p.rect(cut - 4, 622, 10, 22, C("e56b8c"))
    p.line(cut - 6, cy0 - 28, cut - 6, SHELF - 12, 5, C("e8a7c3"))
    # drag marks + a smear of frosting where the slice left
    p.ell(cx1 + 26, SHELF - 16, 34, 9, C("fff7fa"), 0.9)
    p.ell(cx1 + 58, SHELF - 12, 20, 7, C("fff7fa"), 0.8)
    # crumbs where the slice was dragged out
    for bx, by, br in [(500, 668, 7), (524, 676, 5), (488, 678, 5), (542, 668, 4)]:
        p.ell(bx, by, br, br * 0.8, C("f6c6d9"))
    # cake face: sideways glance, whistling-innocent mouth
    eye(p, 348, 540, 17, 0.6, 0.05)
    eye(p, 404, 540, 17, 0.6, 0.05)
    p.arc(376, 520, 30, 1.15 * math.pi, 1.6 * math.pi, 6, INK)   # raised brow
    p.ell(376, 592, 9, 12, C("5b2333"))               # "o" whistle
    p.ell(312, 580, 16, 10, C("f2a7bb"), 0.8)         # blush
    p.ell(440, 580, 16, 10, C("f2a7bb"), 0.8)
    # cake points accusingly too (from under the notch)
    arm_point(p, 420, 612, 478, 600, C("f6c6d9"))

    # ---- accusers: cheese, egg, carrot — all pointing right --------------
    # cheese wedge
    p.poly([(498, SHELF), (498, 578), (606, SHELF)], C("f2c14e"))
    p.poly([(498, 578), (606, SHELF), (498, SHELF)], C("f7cf6b"))
    for hx, hy, hr in [(536, 646, 13), (570, 666, 10), (524, 614, 8)]:
        p.ell(hx, hy, hr, hr, C("d99a26"))
    eye(p, 530, 612, 14, 0.6, 0.1)
    gasp(p, 558, 648, 10)
    arm_point(p, 578, 628, 612, 612, C("f2c14e"))
    p.ell(526, SHELF + 2, 20, 9, C("b97e1e"))

    # egg
    p.ell(656, 622, 42, 58, C("fffaf0"))
    p.ring(656, 622, 42, 58, 4, C("d9c9a8"))
    eye(p, 640, 606, 12, 0.6, 0.1)
    eye(p, 670, 606, 12, 0.6, 0.1)
    gasp(p, 656, 640, 9)
    p.ell(628, 632, 10, 7, C("f2a7bb"), 0.8)
    arm_point(p, 690, 610, 722, 592, C("fffaf0"))
    p.line(642, SHELF - 6, 640, SHELF + 6, 7, C("e8a13a"))
    p.line(670, SHELF - 6, 672, SHELF + 6, 7, C("e8a13a"))

    # carrot leaning in, greens up
    for gx, gy in [(706, 478), (728, 466), (750, 480)]:
        p.line(728, 524, gx, gy, 11, C("4a7c59"))
        p.ell(gx, gy, 12, 16, C("5da271"))
    p.poly([(700, 524), (756, 524), (728, SHELF)], C("f07f3c"))
    for ly in (610, 640):
        p.line(714, ly, 742, ly + 4, 6, C("c85a24"))
    eye(p, 716, 556, 11, 0.6, 0.1)
    eye(p, 742, 556, 11, 0.6, 0.1)
    gasp(p, 729, 584, 8)
    arm_point(p, 750, 596, 788, 584, C("f07f3c"))

    # shelf slab (footprints sit on its front edge)
    p.rect(120, SHELF + 14, 784, 16, C("eef7fa"))
    p.rect(120, SHELF + 30, 784, 10, C("7fa3b8"), 0.6)

    # ---- cream footprints on the shelf front: cake -> pickle -------------
    for fx, fy in [(516, 694), (566, 704), (616, 694), (666, 704),
                   (716, 694), (762, 702)]:
        p.ell(fx, fy, 16, 8, WHITE, 0.97)
        p.ring(fx, fy, 16, 8, 2.5, C("b9d4e2"))
        for t in (-9, 0, 9):
            p.ell(fx + 15, fy + t * 0.55, 4.5, 4.5, WHITE, 0.97)

    # ---- the guilty pickle, caught in the beam ---------------------------
    # flashlight beam first (under him, over the accusers' hands)
    p.poly([(mx + 96, 604), (mx + 96, 630), (884, 692), (772, 478)],
           C("ffe98a"), 0.20)
    p.ell(838, SHELF + 4, 78, 16, C("ffe98a"), 0.55)  # pool of light
    # flashlight body
    p.poly([(mx + 74, 600), (mx + 104, 604), (mx + 104, 630), (mx + 74, 628)],
           C("33506b"))
    p.ell(mx + 104, 617, 8, 14, C("ffe98a"))

    px = 838
    # legs frozen mid-tip-toe
    p.line(px - 18, 640, px - 30, SHELF + 4, 13, C("3e7c4f"))
    p.line(px + 18, 640, px + 34, SHELF - 14, 13, C("3e7c4f"))
    p.ell(px - 34, SHELF + 6, 20, 9, C("2c5c3a"))
    p.ell(px + 40, SHELF - 12, 20, 9, C("2c5c3a"))
    # body
    p.rr(px - 44, 452, 88, 204, 44, C("57a773"))
    p.rr(px - 44, 452, 34, 204, 17, C("6fbc8a"), 0.8)
    for bx, by in [(-24, 520), (18, 556), (-14, 604), (24, 636), (-28, 652)]:
        p.ell(px + bx, by, 6, 8, C("3e7c4f"))
    # frosting dollop on his head + frosting beard/mustache (the evidence)
    p.ell(px, 448, 40, 22, C("fff7fa"))
    p.ell(px - 24, 462, 20, 16, C("fff7fa"))
    p.ell(px + 26, 460, 18, 15, C("fff7fa"))
    p.ell(px, 430, 15, 15, C("d7263d"))               # stolen cherry on top
    p.ell(px - 5, 424, 4, 4, WHITE, 0.85)
    # wide guilty eyes, pupils darting left
    eye(p, px - 20, 508, 16, -0.55, -0.15)
    eye(p, px + 20, 508, 16, -0.55, -0.15)
    p.arc(px - 20, 492, 17, 1.15 * math.pi, 1.85 * math.pi, 6, INK)
    p.arc(px + 20, 492, 17, 1.15 * math.pi, 1.85 * math.pi, 6, INK)
    # frosting beard around a small wobbly mouth
    for bx, by, br in [(-30, 548, 17), (-12, 560, 19), (8, 562, 19),
                       (28, 550, 16), (0, 546, 18)]:
        p.ell(px + bx, by, br, br * 0.85, C("fff7fa"))
    p.arc(px, 540, 12, 0.15 * math.pi, 0.85 * math.pi, 5, C("5b2333"))
    # sweat drops flying
    for sx, sy in [(px - 66, 486), (px + 68, 470), (px + 60, 522)]:
        p.poly([(sx, sy - 16), (sx - 9, sy + 8), (sx + 9, sy + 8)], C("7fd4f7"))
        p.ell(sx, sy + 8, 9, 9, C("7fd4f7"))
    # left hand: plate with the missing slice
    p.line(px - 40, 600, px - 92, 644, 13, C("57a773"))
    p.ell(px - 96, 646, 12, 12, C("57a773"))
    p.ell(px - 100, 640, 46, 12, C("cfd8dc"))
    p.poly([(px - 140, 636), (px - 68, 636), (px - 104, 590)], C("f6c6d9"))
    p.poly([(px - 140, 636), (px - 68, 636), (px - 80, 614), (px - 128, 614)],
           CREAM)
    p.ell(px - 104, 594, 28, 12, C("fff7fa"))         # frosting on the slice
    p.ell(px - 104, 582, 12, 12, C("d7263d"))
    # right hand: the fork, raised like he was just about to dig in
    p.line(px + 40, 580, px + 86, 528, 13, C("57a773"))
    p.ell(px + 88, 526, 12, 12, C("57a773"))
    p.line(px + 88, 526, px + 112, 472, 8, C("b9c6cf"))
    for t in (-12, 0, 12):
        p.line(px + 112 + t * 0.4, 472, px + 118 + t, 442, 6, C("b9c6cf"))

    # ---- bottom drawer: eggs asleep through it all -----------------------
    p.rr(140, 744, 744, 176, 20, C("9fc3d6"), 0.55)
    p.rr(140, 744, 744, 176, 20, C("7fa3b8"), 0.0)
    p.rr(430, 758, 164, 18, 9, C("7fa3b8"))           # drawer handle
    # egg carton
    p.poly([(196, 896), (212, 828), (428, 828), (444, 896)], C("c9a876"))
    for i in range(3):
        ex = 252 + i * 68
        p.ell(ex, 816, 30, 38, C("fffaf0"))
        p.arc(ex - 11, 812, 8, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
        p.arc(ex + 11, 812, 8, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
        p.ell(ex, 830, 5, 6, C("5b2333"))
    # Zzz drifting up
    for zx, zy, zs in [(478, 834, 13), (510, 802, 18), (546, 766, 24)]:
        p.line(zx - zs / 2, zy - zs / 2, zx + zs / 2, zy - zs / 2, 6, C("33506b"))
        p.line(zx + zs / 2, zy - zs / 2, zx - zs / 2, zy + zs / 2, 6, C("33506b"))
        p.line(zx - zs / 2, zy + zs / 2, zx + zs / 2, zy + zs / 2, 6, C("33506b"))
    # lettuce + cans snoozing on the right
    for lx, ly, lr in [(640, 852, 52), (692, 836, 44), (668, 884, 48)]:
        p.ell(lx, ly, lr, lr * 0.8, C("7fb069"))
    p.arc(640, 852, 20, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    p.arc(692, 846, 16, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    p.rr(772, 800, 52, 96, 10, C("8e6cc8"))
    p.rect(772, 800, 52, 14, C("cfd8dc"))
    p.arc(790, 848, 8, 0.15 * math.pi, 0.85 * math.pi, 4, INK)
    p.arc(808, 848, 8, 0.15 * math.pi, 0.85 * math.pi, 4, INK)

    # fridge door edge hint on the right (ajar, light escaping)
    p.rect(932, 68, 10, 888, C("ffe98a"), 0.5)

    return cv


def downsample(cv):
    """2x box downsample to 1024x1024."""
    w, h = cv.w // S, cv.h // S
    out = bytearray(w * h * 3)
    src = cv.px
    sw = cv.w
    for y in range(h):
        r0 = (2 * y) * sw * 3
        r1 = (2 * y + 1) * sw * 3
        orow = y * w * 3
        for x in range(w):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            o = orow + 3 * x
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
    return w, h, out


def write_png(path, w, h, rgb):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    w, h, rgb = downsample(draw())
    n = write_png(os.path.join(out_dir, "entry.png"), w, h, rgb)
    print(f"wrote {os.path.join(out_dir, 'entry.png')} {w}x{h} {n} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
