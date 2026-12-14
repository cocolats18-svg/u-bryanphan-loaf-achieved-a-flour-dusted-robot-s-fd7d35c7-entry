#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted robot hoists its first sourdough.

Pure-stdlib rasterizer: span-filled shapes with edge antialiasing,
drawn deterministically into a 1024x1024 PNG. No Pillow, no assets.
"""
import math
import os
import struct
import zlib

W = H = 1024


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(round(lerp(c1[i], c2[i], t))) for i in range(3))


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def _blend_px(self, x, y, color, alpha):
        if 0 <= x < W and 0 <= y < H and alpha > 0:
            i = (y * W + x) * 3
            if alpha >= 1.0:
                self.px[i:i + 3] = bytes(color)
            else:
                ia = 1.0 - alpha
                self.px[i] = int(color[0] * alpha + self.px[i] * ia)
                self.px[i + 1] = int(color[1] * alpha + self.px[i + 1] * ia)
                self.px[i + 2] = int(color[2] * alpha + self.px[i + 2] * ia)

    def span(self, y, x0, x1, color, alpha=1.0):
        """Fill integer span [x0, x1] on row y, with fractional edge AA
        handled by callers via fspan."""
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        if alpha >= 1.0:
            i = (y * W + x0) * 3
            self.px[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)
        else:
            for x in range(x0, x1 + 1):
                self._blend_px(x, y, color, alpha)

    def fspan(self, y, fx0, fx1, color, alpha=1.0):
        """Fill span with float edges, blending the two edge pixels."""
        if y < 0 or y >= H or fx1 < 0 or fx0 > W - 1:
            return
        ix0 = int(math.ceil(fx0))
        ix1 = int(math.floor(fx1))
        if ix1 >= ix0:
            self.span(y, ix0, ix1, color, alpha)
        # left edge pixel
        lx = int(math.floor(fx0))
        if lx < ix0:
            cov = (lx + 1) - fx0
            if 0 < cov < 1:
                self._blend_px(lx, y, color, alpha * cov)
        rx = int(math.ceil(fx1))
        if rx > ix1:
            cov = fx1 - (rx - 1) if rx - 1 >= ix1 else fx1 - math.floor(fx1)
            cov = fx1 - math.floor(fx1)
            if 0 < cov < 1:
                self._blend_px(rx, y, color, alpha * cov)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(int(y0), int(y1) + 1):
            self.span(y, int(x0), int(x1), color, alpha)

    def vgrad(self, y0, y1, top, bottom):
        for y in range(max(0, y0), min(H - 1, y1) + 1):
            t = (y - y0) / max(1, (y1 - y0))
            self.span(y, 0, W - 1, mix(top, bottom, t))

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, grad=None):
        y0 = int(math.floor(cy - ry))
        y1 = int(math.ceil(cy + ry))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            c = color
            if grad:
                c = mix(grad[0], grad[1], (y - (cy - ry)) / (2 * ry))
            self.fspan(y, cx - dx, cx + dx, c, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, pts, color, alpha=1.0, grad=None):
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(H - 1, int(math.ceil(max(ys))))
        n = len(pts)
        span_y = max(1.0, max(ys) - min(ys))
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            nodes = []
            for i in range(n):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % n]
                if (y_a <= yc < y_b) or (y_b <= yc < y_a):
                    t = (yc - y_a) / (y_b - y_a)
                    nodes.append(x_a + t * (x_b - x_a))
            nodes.sort()
            c = color
            if grad:
                c = mix(grad[0], grad[1], (y - min(ys)) / span_y)
            for i in range(0, len(nodes) - 1, 2):
                self.fspan(y, nodes[i], nodes[i + 1], c, alpha)

    def capsule(self, x0, y0, x1, y1, r, color, alpha=1.0):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * r, dx / length * r
        self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                      (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color, alpha)
        self.circle(x0, y0, r, color, alpha)
        self.circle(x1, y1, r, color, alpha)

    def stroke(self, pts, r, color, alpha=1.0):
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                         r, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 3))
        pts = []
        for i in range(steps + 1):
            a = lerp(a0, a1, i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.stroke(pts, r, color, alpha)


def rounded_rect_pts(x0, y0, x1, y1, r, seg=10):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -math.pi / 2), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, math.pi / 2), (x0 + r, y0 + r, math.pi)):
        for i in range(seg + 1):
            a = a0 + (math.pi / 2) * i / seg
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def smooth_closed(pts, samples=14):
    """Catmull-Rom through closed control points."""
    out = []
    n = len(pts)
    for i in range(n):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        for j in range(samples):
            t = j / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t +
                       (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 +
                       (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    return out


def smooth_open(pts, samples=16):
    ext = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for j in range(samples):
            t = j / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t +
                       (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 +
                       (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    out.append(pts[-1])
    return out


class Rng:
    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFF

    def next(self):
        self.s = (self.s * 1664525 + 1013904223) & 0xFFFFFFFF
        return self.s / 4294967296.0

    def range(self, a, b):
        return a + (b - a) * self.next()


# palette
CREAM = (255, 244, 222)
INK = (58, 44, 38)
TEAL = (46, 138, 134)
TEAL_D = (32, 102, 102)
CORAL = (224, 92, 74)
AMBER = (255, 196, 86)


def draw(cv):
    rng = Rng(20261214)

    # ---- warm kitchen wall + arched morning window (halo behind hero) ----
    cv.vgrad(0, H - 1, (250, 222, 178), (238, 183, 128))
    # faint wall tiles
    for ty in range(60, 820, 92):
        cv.rect(0, ty, W - 1, ty + 2, (240, 203, 152), 0.55)
    for tx in range(46, W, 92):
        cv.rect(tx, 0, tx + 2, 820, (240, 203, 152), 0.35)

    # arch: outer frame then glowing pane
    def arch_pts(x0, x1, ytop, ybot):
        cx = (x0 + x1) / 2
        r = (x1 - x0) / 2
        pts = [(x0, ybot), (x0, ytop + r)]
        for i in range(1, 40):
            a = math.pi - math.pi * i / 40
            pts.append((cx + r * math.cos(a), ytop + r - r * math.sin(a)))
        pts += [(x1, ytop + r), (x1, ybot)]
        return pts

    cv.polygon(arch_pts(196, 828, 44, 836), (166, 106, 66))
    cv.polygon(arch_pts(224, 800, 66, 836), None,
               grad=((255, 240, 198), (255, 214, 150)))
    # sun disc + rays inside window
    cv.circle(512, 330, 250, (255, 248, 220), 0.5)
    cv.circle(512, 330, 180, (255, 250, 228), 0.55)
    for ang in (-0.9, -0.45, 0.45, 0.9):
        x2 = 512 + 430 * math.sin(ang)
        cv.polygon([(512, 330), (x2 - 46, 836), (x2 + 46, 836)],
                   (255, 244, 205), 0.20)
    # window mullions (soft, behind subject)
    cv.rect(506, 80, 518, 836, (196, 140, 92), 0.45)
    cv.rect(228, 452, 796, 464, (196, 140, 92), 0.35)

    # hanging pan (left) + plant (right): quiet kitchen hints
    cv.capsule(96, 120, 96, 176, 7, (120, 84, 60))
    cv.circle(96, 238, 62, (92, 96, 104))
    cv.circle(96, 238, 48, (124, 130, 138))
    cv.ellipse(82, 220, 20, 13, (190, 196, 202), 0.8)
    cv.polygon([(896, 300), (972, 300), (958, 372), (910, 372)], (196, 104, 72))
    cv.rect(890, 284, 978, 304, (172, 86, 58))
    for dx, dy, r in ((-34, -52, 30), (0, -78, 36), (36, -50, 30),
                      (-14, -30, 28), (18, -26, 26)):
        cv.circle(934 + dx, 284 + dy, r, (96, 156, 92))
        cv.circle(934 + dx - 8, 284 + dy - 9, r * 0.45, (132, 188, 116), 0.9)

    # ---- counter ----
    cv.polygon([(0, 826), (W, 826), (W, H), (0, H)], None,
               grad=((196, 132, 80), (150, 94, 54)))
    cv.rect(0, 812, W - 1, 838, (222, 164, 104))
    cv.rect(0, 812, W - 1, 820, (240, 192, 132))
    for gy in (896, 952, 1002):
        cv.rect(0, gy, W - 1, gy + 3, (132, 82, 46), 0.45)
    for gx, gy, gl in ((90, 872, 180), (700, 876, 220), (180, 930, 260),
                       (620, 978, 300), (60, 982, 200)):
        cv.capsule(gx, gy, gx + gl, gy + 4, 2, (170, 112, 64), 0.5)
    # soft hero shadow on counter
    for i in range(6):
        cv.ellipse(512, 884, 300 - i * 26, 44 - i * 5, (110, 66, 36), 0.10)

    # ---- arms (behind board, in front of window) ----
    # left arm: shoulder -> elbow out -> hand under board left
    cv.capsule(392, 648, 300, 520, 34, TEAL_D)
    cv.capsule(392, 648, 300, 520, 27, TEAL)
    cv.capsule(300, 520, 338, 392, 30, TEAL_D)
    cv.capsule(300, 520, 338, 392, 23, TEAL)
    cv.circle(300, 520, 34, (240, 170, 84))          # elbow joint
    cv.circle(300, 520, 20, (255, 205, 120))
    # right arm, straining a touch higher (loaf leans that way)
    cv.capsule(632, 648, 726, 512, 34, TEAL_D)
    cv.capsule(632, 648, 726, 512, 27, TEAL)
    cv.capsule(726, 512, 688, 372, 30, TEAL_D)
    cv.capsule(726, 512, 688, 372, 23, TEAL)
    cv.circle(726, 512, 34, (240, 170, 84))
    cv.circle(726, 512, 20, (255, 205, 120))

    # ---- robot body ----
    cv.ellipse(512, 712, 158, 152, TEAL_D)                       # torso shell
    cv.ellipse(512, 704, 150, 146, None, grad=((86, 178, 168), TEAL))
    cv.ellipse(458, 624, 62, 40, (170, 226, 214), 0.55)         # sheen
    # little legs + shoes peeking under body
    cv.capsule(452, 838, 446, 872, 20, TEAL_D)
    cv.capsule(572, 838, 578, 872, 20, TEAL_D)
    cv.ellipse(438, 880, 52, 20, CORAL)
    cv.ellipse(586, 880, 52, 20, CORAL)
    cv.ellipse(438, 872, 52, 12, (242, 122, 102))
    cv.ellipse(586, 872, 52, 12, (242, 122, 102))

    # apron: coral bib + skirt, white flour will read on it
    apron = smooth_closed([(430, 612), (594, 612), (626, 742), (640, 846),
                           (512, 866), (384, 846), (398, 742)], 10)
    cv.polygon(apron, None, grad=((238, 116, 92), (206, 76, 62)))
    cv.stroke(smooth_open([(430, 612), (512, 640), (594, 612)]), 7,
              (255, 226, 196))
    # apron pocket + heart stitch
    cv.polygon(rounded_rect_pts(466, 778, 558, 840, 14), (216, 84, 68))
    cv.stroke(rounded_rect_pts(466, 778, 558, 840, 14) + [(466, 792)], 3,
              (255, 214, 188), 0.9)
    cv.circle(486, 706, 27, (255, 232, 204))     # heart: two lobes + point
    cv.circle(538, 706, 27, (255, 232, 204))
    cv.polygon(smooth_closed([(462, 712), (562, 712), (512, 764)], 8),
               (255, 232, 204))

    # ---- head ----
    cv.circle(348, 512, 34, (240, 170, 84))          # ear knobs
    cv.circle(676, 512, 34, (240, 170, 84))
    cv.circle(348, 512, 18, CORAL)
    cv.circle(676, 512, 18, CORAL)
    head = rounded_rect_pts(344, 392, 680, 640, 118, 14)
    cv.polygon(head, None, grad=((255, 250, 238), (238, 220, 196)))
    cv.stroke(head + [head[0]], 5, (214, 188, 158), 0.8)
    # face plate
    face = rounded_rect_pts(386, 438, 638, 606, 84, 14)
    cv.polygon(face, None, grad=((52, 74, 84), (34, 50, 62)))
    cv.ellipse(458, 472, 74, 30, (120, 160, 170), 0.35)   # glass sheen

    # eyes: left big glowing, looking up at loaf; right squinting with pride
    cv.ellipse(462, 516, 27, 34, (255, 222, 140))
    cv.ellipse(462, 506, 15, 20, (255, 244, 205))
    cv.circle(452, 492, 7, (255, 255, 255))
    cv.arc(566, 524, 34, 26, math.pi * 1.08, math.pi * 1.92, 9,
           (255, 222, 140))                              # happy squint ^ 
    # raised proud brows
    cv.arc(462, 486, 36, 22, math.pi * 1.15, math.pi * 1.85, 6, (255, 236, 196), 0.9)
    cv.arc(566, 492, 36, 22, math.pi * 1.15, math.pi * 1.85, 6, (255, 236, 196), 0.9)
    # open delighted mouth
    mouth = smooth_closed([(478, 562), (546, 562), (536, 598), (512, 606),
                           (488, 598)], 8)
    cv.polygon(mouth, (255, 214, 140))
    cv.polygon(smooth_closed([(492, 586), (532, 586), (524, 600),
                              (500, 600)], 6), (240, 130, 110))
    # rosy cheeks
    cv.ellipse(424, 562, 26, 15, (255, 150, 130), 0.75)
    cv.ellipse(604, 562, 26, 15, (255, 150, 130), 0.75)

    # ---- board, tilted, loaf about to slide right ----
    board = [(224, 392), (812, 312), (826, 350), (238, 430)]
    cv.polygon(board, None, grad=((230, 180, 114), (192, 138, 80)))
    cv.stroke(board + [board[0]], 4, (156, 106, 60), 0.85)
    cv.stroke([(232, 396), (808, 318)], 5, (248, 212, 156))
    cv.stroke([(262, 416), (796, 344)], 3, (170, 120, 70), 0.7)
    cv.circle(268, 402, 11, (150, 102, 58))              # handle hole

    # ---- THE LOAF: tall dome, peak off-centre, right side sagging ----
    loaf_ctrl = [(326, 372), (296, 296), (330, 198), (420, 124), (536, 112),
                 (636, 156), (702, 238), (732, 332), (750, 424), (714, 472),
                 (674, 440), (662, 374), (544, 344), (424, 360)]
    loaf = smooth_closed(loaf_ctrl, 16)
    cv.polygon(loaf, None, grad=((242, 182, 100), (172, 100, 50)))
    cv.stroke(loaf + [loaf[0]], 5, (140, 80, 40), 0.55)  # crust outline
    # toasted shading along the base
    cv.polygon(smooth_closed([(340, 356), (544, 336), (662, 366),
                              (668, 404), (560, 378), (400, 384)], 10),
               (150, 82, 40), 0.32)
    cv.ellipse(438, 188, 112, 54, (255, 216, 144), 0.45)  # top sheen
    # main score: one confident diagonal slash, opened pale crumb,
    # with a dark crust "ear" lip along its upper edge
    slash = smooth_open([(378, 288), (478, 210), (584, 162), (648, 158)])
    cv.stroke(smooth_open([(386, 268), (484, 192), (586, 146), (646, 142)]),
              9, (132, 72, 34), 0.9)
    cv.stroke(slash, 19, (146, 84, 42))
    cv.stroke(slash, 13, (252, 230, 188))
    cv.stroke(smooth_open([(392, 276), (486, 202), (584, 156), (636, 152)]),
              4, (255, 246, 224))
    # small leaf scores parallel under the slash
    for sx, sy in ((446, 318), (528, 300), (604, 292)):
        cv.capsule(sx, sy, sx + 42, sy - 24, 6, (160, 96, 48), 0.8)
        cv.capsule(sx, sy, sx + 42, sy - 24, 3, (250, 226, 182), 0.9)

    # mitten hands gripping the board's front edge (drawn over board)
    for hx, hy in ((322, 408), (700, 360)):
        cv.circle(hx, hy, 33, (255, 240, 218))
        cv.stroke([(hx - 30, hy + 14), (hx - 12, hy + 30), (hx + 14, hy + 30),
                   (hx + 30, hy + 12)], 4, (214, 188, 158), 0.9)
        for fx in (-19, 0, 19):
            cv.circle(hx + fx, hy - 24, 12, (255, 240, 218))
            cv.arc(hx + fx, hy - 24, 12, 12, math.pi, math.pi * 2, 3,
                   (214, 188, 158), 0.9)

    # ---- flour: the robot lost the fight ----
    flour = (255, 252, 246)

    def blob(cx, cy, rx, ry, alpha, seed):
        """Irregular dusting patch: wobbled ellipse, never a clean oval."""
        wob = (1.0, 0.88, 1.08, 0.92, 1.04, 0.84, 1.1, 0.95, 1.02, 0.9,
               1.06, 0.94)
        pts = []
        for i in range(12):
            a = math.pi / 6 * i + seed * 0.4
            f = wob[(i + seed) % 12]
            pts.append((cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)))
        cv.polygon(smooth_closed(pts, 6), flour, alpha)

    # dusting patches on head shell + face plate
    blob(404, 426, 48, 22, 0.9, 1)
    blob(616, 422, 42, 19, 0.85, 3)
    blob(512, 406, 58, 13, 0.6, 5)
    blob(412, 582, 28, 15, 0.8, 2)
    blob(624, 514, 22, 34, 0.6, 4)
    blob(468, 460, 34, 12, 0.45, 6)
    blob(446, 410, 44, 16, 0.9, 0)      # flour splat on top of head
    # apron dusting + handprint
    blob(438, 664, 48, 23, 0.38, 2)
    blob(592, 706, 42, 26, 0.36, 5)
    blob(512, 838, 78, 16, 0.45, 1)
    blob(422, 788, 32, 19, 0.38, 7)
    cv.ellipse(578, 640, 20, 24, flour, 0.95)            # palm print
    for fx, fy in ((556, 612), (572, 604), (588, 606), (600, 616)):
        cv.capsule(578, 632, fx, fy, 6, flour, 0.95)
    # flour dusted over the loaf's dome
    blob(446, 146, 78, 22, 0.5, 3)
    blob(584, 162, 58, 19, 0.45, 6)
    blob(358, 214, 36, 16, 0.45, 1)
    # speckles everywhere on robot + loaf + air
    for _ in range(250):
        x = rng.range(250, 790)
        y = rng.range(110, 870)
        r = rng.range(1.4, 4.4)
        cv.circle(x, y, r, flour, rng.range(0.35, 0.95))
    # flour puffs drifting at the sides, soft and broken-up
    for cx, cy, s in ((246, 486, 0.85), (790, 470, 0.8), (282, 652, 0.6),
                      (748, 640, 0.65)):
        for dx, dy, r in ((-34, 6, 28), (0, -12, 37), (36, 8, 28), (0, 14, 31)):
            cv.circle(cx + dx * s, cy + dy * s, r * s, flour, 0.32)
        for dx, dy, r in ((-18, -4, 20), (16, -16, 22)):
            cv.circle(cx + dx * s, cy + dy * s, r * s, flour, 0.5)

    # tipped flour sack, spilling (left of counter)
    sack = smooth_closed([(96, 838), (104, 752), (150, 724), (204, 738),
                          (222, 800), (210, 852)], 10)
    cv.polygon(sack, None, grad=((232, 214, 182), (206, 184, 148)))
    cv.polygon(smooth_closed([(118, 748), (196, 742), (206, 776),
                              (128, 784)], 8), (196, 164, 120))
    cv.ellipse(160, 806, 34, 26, (178, 140, 96))         # sack label patch
    cv.stroke(smooth_open([(160, 824), (160, 790)]), 4, (255, 240, 210))
    for gy in (792, 804, 816):
        cv.capsule(160, gy, 146, gy - 10, 4, (255, 240, 210))
        cv.capsule(160, gy, 174, gy - 10, 4, (255, 240, 210))
    cv.ellipse(258, 856, 74, 22, flour, 0.95)            # spilled pile
    cv.ellipse(258, 846, 44, 16, flour, 0.95)
    # rolling pin (right)
    cv.capsule(766, 862, 884, 842, 21, (222, 176, 116))
    cv.capsule(766, 862, 884, 842, 21, flour, 0.25)
    cv.capsule(732, 868, 770, 861, 10, (170, 116, 68))
    cv.capsule(880, 843, 918, 836, 10, (170, 116, 68))
    # scattered flour on counter
    for _ in range(90):
        cv.circle(rng.range(60, 970), rng.range(836, 920),
                  rng.range(1.5, 4.5), flour, rng.range(0.3, 0.8))

    # gold sparkles of triumph around loaf
    def sparkle(cx, cy, s):
        pts = []
        for i in range(8):
            a = math.pi / 4 * i - math.pi / 2
            r = s if i % 2 == 0 else s * 0.32
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        cv.polygon(pts, (255, 206, 92))
        cv.circle(cx, cy, s * 0.18, (255, 244, 205))

    for cx, cy, s in ((238, 168, 30), (806, 196, 34), (856, 330, 24),
                      (176, 320, 22), (700, 92, 24), (330, 84, 20)):
        sparkle(cx, cy, s)
    # wobble arcs by the sagging right edge: it might slide!
    cv.arc(806, 420, 44, 60, -0.7, 0.7, 6, (176, 106, 66), 0.8)
    cv.arc(838, 420, 44, 60, -0.7, 0.7, 6, (176, 106, 66), 0.55)


def write_png(cv, path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += cv.px[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    out = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out, exist_ok=True)
    cv = Canvas()
    draw(cv)
    write_png(cv, os.path.join(out, "entry.png"))


if __name__ == "__main__":
    main()
