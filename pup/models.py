"""Shape descriptions of the puppy, the cats and the garden props.

Every function returns a list of primitives in model space: origin on the
ground under the character, +x forward, +z up, units = map tiles.
"""
import math

import numpy as np

from .render3d import Ellipsoid, Mat, box, prism, rot_x, rot_y, rot_z, scale, tetra, transform, wave_noise


def mix(a, b, t):
    t = np.clip(t, 0, 1)[:, None]
    return a * (1 - t) + b * t


def C(*rgb):
    return np.array(rgb, dtype=np.float64) / 255.0


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


# ===========================================================================
# Puppy
# ===========================================================================
FUR = C(236, 176, 98)
FUR_DEEP = C(204, 132, 64)
CREAM = C(255, 238, 206)
EAR = C(160, 92, 46)
PINK = C(255, 150, 160)


def _puppy_body_pat(p, l, n):
    base = mix(np.broadcast_to(FUR, (len(p), 3)), FUR_DEEP, smooth(0.2, 0.36, p[:, 2]) * 0.5)
    belly = smooth(0.0, -0.6, n[:, 2]) + smooth(0.08, 0.2, p[:, 0]) * smooth(0.25, 0.12, p[:, 2])
    return mix(base, CREAM, belly)


def _puppy_head_pat(p, l, n):
    base = np.broadcast_to(FUR, (len(p), 3)).copy()
    # cream blaze down the face and lower muzzle area
    blaze = smooth(0.035, 0.0, np.abs(l[:, 1])) * smooth(0.55, 0.85, l[:, 0]) * smooth(0.6, 0.2, l[:, 2])
    lower = smooth(0.1, -0.5, l[:, 2]) * smooth(0.0, 0.6, l[:, 0])
    col = mix(base, CREAM, np.maximum(blaze, lower))
    # rosy cheeks
    cheek = smooth(0.32, 0.16, np.hypot(l[:, 0] - 0.62, np.abs(l[:, 1]) - 0.55) + np.abs(l[:, 2] + 0.18))
    col = mix(col, PINK, cheek * 0.7)
    # top of head a bit deeper
    return mix(col, FUR_DEEP, smooth(0.6, 0.95, l[:, 2]) * 0.45)


def _eye_pat(p, l, n):
    # big shiny eye: dark brown iris ring, black pupil (local +x is forward)
    f = l[:, 0]
    col = np.broadcast_to(C(30, 18, 14), (len(p), 3)).copy()
    iris = smooth(0.35, 0.6, f) * smooth(0.97, 0.85, f)
    col = mix(col, C(98, 58, 32), iris * 0.8)
    return col


M_FUR_BODY = Mat((236, 176, 98), pattern=_puppy_body_pat, fur=0.035, rim=0.25)
M_FUR_HEAD = Mat((236, 176, 98), pattern=_puppy_head_pat, fur=0.025, rim=0.25)
M_FUR = Mat((236, 176, 98), fur=0.035, rim=0.22)
M_CREAM = Mat((255, 238, 206), fur=0.05, rim=0.2)
M_EAR = Mat((160, 92, 46), fur=0.06, rim=0.2)
M_NOSE = Mat((34, 24, 26), spec=0.9, power=40, fur=0, rim=0.1)
M_EYE = Mat((30, 18, 14), spec=1.1, power=60, fur=0, rim=0.0, pattern=_eye_pat)
M_SPARK = Mat((255, 255, 255), emissive=1.0, fur=0, outline=False)
M_COLLAR = Mat((222, 40, 52), spec=0.35, power=20, fur=0, rim=0.15)
M_TAG = Mat((255, 204, 64), spec=1.2, power=30, fur=0, rim=0.3, emissive=0.15)
M_TONGUE = Mat((255, 112, 130), spec=0.4, power=20, fur=0)
M_LID = Mat((140, 84, 40), fur=0.0)
M_PAW = Mat((255, 236, 210), fur=0.04, rim=0.2)


def puppy(pose="idle", phase=0.0, blink=False, mouth=False, tilt=0.0):
    """pose: idle | run | sit | happy | hurt | bark"""
    prims = []
    s = 1.35                       # overall size multiplier (chibi but chunky)
    bob = 0.0
    leg_sw = [0.0, 0.0, 0.0, 0.0]
    tail_wag = math.sin(phase * 2 * math.pi * 2) * 0.7
    ear_flop = 0.0
    head_pitch = 0.0
    body_pitch = 0.0
    sit = pose == "sit"
    if pose == "run":
        a = phase * 2 * math.pi
        bob = abs(math.sin(a)) * 0.035
        leg_sw = [math.sin(a) * 0.75, math.sin(a + math.pi) * 0.75,
                  math.sin(a + math.pi) * 0.75, math.sin(a) * 0.75]
        ear_flop = math.sin(a * 2) * 0.35 + 0.25
        tail_wag = math.sin(a * 2) * 0.9
        body_pitch = -math.sin(a) * 0.06
    elif pose == "idle":
        a = phase * 2 * math.pi
        bob = math.sin(a) * 0.006
        ear_flop = math.sin(a) * 0.05
    elif pose == "happy":
        a = phase * 2 * math.pi
        bob = abs(math.sin(a)) * 0.09
        ear_flop = 0.6 * abs(math.sin(a))
        tail_wag = math.sin(a * 3) * 1.0
        leg_sw = [0.5, -0.5, 0.5, -0.5] if bob > 0.04 else [0, 0, 0, 0]
    elif pose == "bark":
        head_pitch = -0.18
        ear_flop = 0.45
        bob = 0.02
    elif pose == "hurt":
        ear_flop = -0.5
        head_pitch = 0.15
    if sit:
        body_pitch = -0.55

    # --- body (pivot near hips so sitting tilts it up) ---
    body = []
    body.append(Ellipsoid((0.0, 0, 0.19), (0.155, 0.12, 0.115), M_FUR_BODY))
    body.append(Ellipsoid((0.085, 0, 0.215), (0.10, 0.105, 0.11), M_FUR_BODY))     # chest
    # collar ring + tag
    body.append(Ellipsoid((0.125, 0, 0.29), (0.07, 0.105, 0.03), M_COLLAR, rot_y(-0.5)))
    body.append(Ellipsoid((0.19, 0, 0.245), (0.024, 0.024, 0.024), M_TAG))
    # tail: short fluffy curl (many overlapping balls -> smooth taper)
    tail = []
    nt = 9
    for k in range(nt):
        t = k / (nt - 1)
        ang = tail_wag * (0.3 + t)
        curl = 0.9 + t * 1.6
        tx = -0.13 - 0.11 * math.sin(curl * 0.8) * t - 0.02
        tz = 0.25 + 0.17 * t - 0.05 * t * t
        ty = math.sin(ang) * 0.07 * t
        r = 0.045 - 0.017 * t
        mat = M_CREAM if t > 0.8 else M_FUR
        tail.append(Ellipsoid((tx, ty, tz), (r, r, r), mat))
    body += tail
    pivot = np.array([-0.1, 0, 0.12])
    rb = rot_y(body_pitch)
    body = transform(transform(body, np.eye(3), -pivot), rb, pivot)

    # --- legs ---
    legs = []
    hips = [(0.08, 0.07), (0.08, -0.07), (-0.08, 0.07), (-0.08, -0.07)]
    for i, (hx, hy) in enumerate(hips):
        sw = leg_sw[i]
        if sit and hx < 0:
            # folded back legs: big haunch balls on the ground
            legs.append(Ellipsoid((hx - 0.01, hy * 1.25, 0.075), (0.085, 0.05, 0.07), M_FUR))
            legs.append(Ellipsoid((hx + 0.07, hy * 1.2, 0.025), (0.055, 0.04, 0.025), M_PAW))
            continue
        top = np.array([hx, hy, 0.14 + bob])
        if sit and hx > 0:
            top = np.array([hx + 0.02, hy, 0.15])
        foot = top + rot_y(sw) @ np.array([0, 0, -0.12])
        foot[2] = max(foot[2], 0.03)
        mid = (top + foot) / 2
        legs.append(Ellipsoid(mid, (0.042, 0.042, 0.075), M_FUR, rot_y(sw)))
        legs.append(Ellipsoid((foot[0] + 0.012, foot[1], foot[2]), (0.048, 0.042, 0.03), M_PAW))

    # --- head ---
    head = []
    hc = np.array([0.19, 0, 0.43])
    head.append(Ellipsoid((0, 0, 0), (0.15, 0.155, 0.135), M_FUR_HEAD))
    # cheeks / muzzle
    head.append(Ellipsoid((0.112, 0, -0.05), (0.072, 0.088, 0.058), M_CREAM))
    head.append(Ellipsoid((0.176, 0, -0.024), (0.03, 0.038, 0.024), M_NOSE))
    if mouth or pose in ("happy", "bark"):
        head.append(Ellipsoid((0.15, 0, -0.095), (0.035, 0.028, 0.03), Mat((120, 40, 50), fur=0)))
        head.append(Ellipsoid((0.16, 0, -0.11), (0.032, 0.026, 0.014), M_TONGUE))
    # eyes
    for side in (1, -1):
        ec = np.array([0.112, 0.068 * side, 0.025])
        if blink or pose in ("happy", "hurt"):
            # closed: happy arcs (thin dark lid)
            head.append(Ellipsoid(ec + [0.01, 0, 0.0], (0.012, 0.035, 0.008), Mat((52, 30, 24), fur=0),
                                  rot_x(0.25 * side)))
        else:
            head.append(Ellipsoid(ec, (0.036, 0.043, 0.05), M_EYE, rot_z(0.25 * side)))
            head.append(Ellipsoid(ec + [0.03, -0.006 * side, 0.02], (0.014, 0.014, 0.014), M_SPARK))
            head.append(Ellipsoid(ec + [0.034, 0.012 * side, -0.016], (0.007, 0.007, 0.007), M_SPARK))
    # floppy ears hanging from the sides
    for side in (1, -1):
        rot = rot_x(side * (0.35 + ear_flop)) @ rot_y(0.15)
        ear = Ellipsoid((0, 0, -0.07), (0.055, 0.022, 0.095), M_EAR)
        ear_p = transform([ear], rot, (-0.03, 0.125 * side, 0.06))
        head += ear_p
    # tiny tuft on top
    hr = rot_y(head_pitch) @ rot_x(tilt)
    head_pos = hc + np.array([0, 0, bob])
    if sit:
        head_pos = hc + np.array([-0.02, 0, 0.07])
    head = transform(head, hr, head_pos)

    prims = legs + body + head
    return scale(prims, s)


# ===========================================================================
# Cats
# ===========================================================================
class Coat:
    def __init__(self, name, base, dark=None, light=None, kind="plain", eye=(140, 200, 70)):
        self.name = name
        self.base = C(*base)
        self.dark = C(*(dark or base))
        self.light = C(*(light or base))
        self.kind = kind
        self.eye = eye

    def color(self, p, n, part):
        N = len(p)
        base = np.broadcast_to(self.base, (N, 3)).copy()
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        noise = wave_noise(p, 14.0)
        under = smooth(-0.1, -0.7, n[:, 2])
        if self.kind == "tabby":
            ring = np.sin(x * 62 + noise * 3.0 + y * 8 + (z * 20 if part == "leg" else 0))
            if part == "tail":
                ring = np.sin(np.hypot(x + 0.2, z - 0.2) * 95)
            if part == "head":
                ring = np.sin(y * 90 + noise * 1.5) * smooth(0.3, 0.9, n[:, 2])
            stripe = smooth(0.45, 0.85, ring) * (1 - under)
            base = mix(base, self.dark, stripe * 0.75)
            base = mix(base, self.light, under * 0.9)
            if part == "muzzle":
                base = np.broadcast_to(self.light, (N, 3)).copy()
        elif self.kind == "tuxedo":
            white = np.zeros(N)
            if part in ("body",):
                white = smooth(0.06, 0.16, x) * smooth(0.34, 0.24, z) + under * 0.9
            if part == "leg":
                white = smooth(0.11, 0.06, z)
            if part == "muzzle":
                white = np.ones(N)
            if part == "head":
                white = smooth(0.4, 0.75, n[:, 0]) * smooth(0.2, -0.4, n[:, 2]) * 0.0
            base = mix(base, self.light, white)
        elif self.kind == "calico":
            orange = smooth(0.15, 0.35, wave_noise(p * 1.3 + 3.0, 11.0))
            black = smooth(0.25, 0.45, wave_noise(p * 1.1 - 5.0, 13.0))
            col = mix(base, C(226, 140, 64), orange * (1 - under))
            col = mix(col, C(46, 40, 42), black * (1 - under) * (1 - orange * 0.7))
            base = col if part != "muzzle" else base
        elif self.kind == "points":
            pts = np.zeros(N)
            if part in ("leg",):
                pts = smooth(0.18, 0.06, z)
            if part in ("tail", "ear"):
                pts = np.ones(N)
            if part in ("muzzle",):
                pts = np.ones(N) * 0.9
            if part == "head":
                pts = smooth(0.2, 0.9, n[:, 0]) * 0.75
            base = mix(base, self.dark, pts)
            base = mix(base, self.light, under * 0.6)
        else:
            base = mix(base, self.light, under * 0.4)
        return base

    def mats(self):
        def mk(part, fur=0.09):
            return Mat(tuple(self.base * 255), pattern=lambda p, l, n, part=part: self.color(p, n, part),
                       fur=fur, rim=0.28)
        eye_rgb = self.eye

        def eye_pat(p, l, n):
            f = l[:, 0]
            col = np.broadcast_to(C(*eye_rgb), (len(p), 3)).copy()
            col = mix(col, C(*eye_rgb) * 0.55, smooth(0.6, 1.0, np.hypot(l[:, 1], l[:, 2])))
            slit = smooth(0.32, 0.18, np.abs(l[:, 1])) * smooth(0.2, 0.6, f)
            return mix(col, C(10, 10, 12), slit)

        return dict(
            body=mk("body"), head=mk("head", 0.06), leg=mk("leg"), tail=mk("tail"),
            muzzle=mk("muzzle", 0.04), ear=mk("ear", 0.03),
            inner=Mat((236, 160, 160), fur=0.0, rim=0.1),
            eye=Mat(eye_rgb, spec=1.2, power=70, fur=0, rim=0, pattern=eye_pat, emissive=0.25),
            nose=Mat((214, 120, 130), spec=0.5, power=30, fur=0),
            lid=Mat(tuple(self.dark * 255 * 0.8), fur=0.0),
            spark=M_SPARK,
        )


COATS = [
    Coat("grey tabby", (150, 150, 156), dark=(78, 76, 82), light=(222, 220, 214), kind="tabby",
         eye=(150, 210, 80)),
    Coat("ginger tabby", (232, 146, 72), dark=(176, 92, 40), light=(250, 220, 176), kind="tabby",
         eye=(214, 180, 60)),
    Coat("tuxedo", (40, 40, 46), light=(244, 242, 236), kind="tuxedo", eye=(150, 210, 90)),
    Coat("calico", (244, 240, 232), light=(250, 248, 244), kind="calico", eye=(210, 170, 70)),
    Coat("siamese", (236, 222, 196), dark=(86, 62, 52), light=(250, 244, 230), kind="points",
         eye=(90, 160, 230)),
    Coat("black", (38, 36, 44), light=(70, 66, 76), kind="plain", eye=(240, 190, 40)),
]


def cat(coat_mats, pose="walk", phase=0.0, blink=False):
    """pose: walk | run | sit | sleep | alert | stunned"""
    m = coat_mats
    s = 1.18
    a = phase * 2 * math.pi
    prims = []
    body_z = 0.27
    stretch = 1.0
    arch = 0.0
    head_off = np.array([0.0, 0, 0])
    head_pitch = 0.0
    legs_mode = "walk"
    tail_mode = "up"
    puff = 1.0
    eyes_closed = blink
    if pose == "walk":
        body_z += abs(math.sin(a)) * 0.008
    elif pose == "run":
        stretch = 1.12
        body_z = 0.25 + math.sin(a) * 0.025
        legs_mode = "gallop"
        tail_mode = "back"
        head_off = np.array([0.02, 0, -0.03])
    elif pose == "alert":
        arch = 0.07
        body_z = 0.30
        tail_mode = "puff"
        puff = 1.6
        legs_mode = "stand"
        head_off = np.array([0.0, 0, -0.01])
    elif pose == "sit":
        legs_mode = "sit"
        tail_mode = "wrap"
    elif pose == "sleep":
        legs_mode = "loaf"
        tail_mode = "curl"
        eyes_closed = True
    elif pose == "stunned":
        legs_mode = "sit"
        tail_mode = "wrap"
        eyes_closed = True
        head_pitch = 0.2

    # ---- torso ----
    if legs_mode == "sit":
        prims.append(Ellipsoid((-0.06, 0, 0.13), (0.12, 0.10, 0.11), m["body"]))         # haunches
        prims.append(Ellipsoid((0.04, 0, 0.25), (0.09, 0.08, 0.14), m["body"], rot_y(0.45)))
        head_c = np.array([0.1, 0, 0.44])
    elif legs_mode == "loaf":
        prims.append(Ellipsoid((-0.02, 0, 0.11), (0.21, 0.11, 0.10), m["body"]))
        prims.append(Ellipsoid((0.12, 0, 0.12), (0.09, 0.09, 0.09), m["body"]))
        head_c = np.array([0.2, 0.02, 0.17])
        head_pitch = 0.35
    else:
        prims.append(Ellipsoid((0.0, 0, body_z + arch), (0.19 * stretch, 0.08, 0.08), m["body"]))
        prims.append(Ellipsoid((0.13 * stretch, 0, body_z + 0.01), (0.085, 0.078, 0.095), m["body"]))
        prims.append(Ellipsoid((-0.13 * stretch, 0, body_z), (0.085, 0.08, 0.088), m["body"]))
        # neck
        prims.append(Ellipsoid((0.2 * stretch, 0, body_z + 0.07), (0.05, 0.05, 0.07), m["body"], rot_y(-0.5)))
        head_c = np.array([0.25 * stretch, 0, body_z + 0.13]) + head_off

    # ---- legs ----
    if legs_mode in ("walk", "gallop", "stand"):
        hips = [(0.13, 0.05, 0.25), (0.13, -0.05, 0.75), (-0.13, 0.05, 0.0), (-0.13, -0.05, 0.5)]
        for hx, hy, off in hips:
            hx *= stretch
            if legs_mode == "walk":
                sw = math.sin(a + off * 2 * math.pi) * 0.42
                lift = max(0.0, math.cos(a + off * 2 * math.pi)) * 0.03
            elif legs_mode == "gallop":
                front = hx > 0
                sw = math.sin(a + (0 if front else math.pi) + hy * 4) * 0.8
                lift = max(0.0, math.cos(a + (0 if front else math.pi))) * 0.05
            else:
                sw, lift = 0.0, 0.0
            top = np.array([hx, hy, body_z + arch * 0.5 - 0.02])
            length = top[2] - 0.02
            foot = top + rot_y(sw) @ np.array([0, 0, -length])
            foot[2] = max(0.02 + lift, foot[2] + lift)
            mid = (top + foot) / 2
            prims.append(Ellipsoid(mid, (0.032, 0.03, length / 2 + 0.01), m["leg"], rot_y(sw)))
            prims.append(Ellipsoid((foot[0] + 0.012, foot[1], foot[2]), (0.036, 0.03, 0.02), m["leg"]))
    elif legs_mode == "sit":
        for hy in (0.045, -0.045):
            prims.append(Ellipsoid((0.11, hy, 0.12), (0.028, 0.028, 0.12), m["leg"], rot_y(-0.1)))
            prims.append(Ellipsoid((0.13, hy, 0.02), (0.036, 0.03, 0.02), m["leg"]))
        for hy in (0.1, -0.1):
            prims.append(Ellipsoid((-0.02, hy, 0.04), (0.08, 0.03, 0.035), m["leg"]))
    elif legs_mode == "loaf":
        for hy in (0.04, -0.04):
            prims.append(Ellipsoid((0.2, hy, 0.03), (0.04, 0.028, 0.025), m["leg"]))

    # ---- tail: smooth curve sampled densely so it reads as one tapered tail ----
    ctrl = _tail_curve(tail_mode, a, body_z, stretch)
    pts = _resample(ctrl, 22)
    for k, c in enumerate(pts):
        t = k / (len(pts) - 1)
        r = (0.03 - 0.012 * t) * puff * (1.0 if tail_mode != "puff" else 1 - 0.25 * t)
        prims.append(Ellipsoid(c, (r, r, r), m["tail"]))

    # ---- head ----
    head = []
    head.append(Ellipsoid((0, 0, 0), (0.08, 0.077, 0.068), m["head"]))
    head.append(Ellipsoid((0.058, 0, -0.025), (0.036, 0.05, 0.03), m["muzzle"]))
    head.append(Ellipsoid((0.093, 0, -0.012), (0.009, 0.013, 0.008), m["nose"]))
    for side in (1, -1):
        # ears: pointed pyramids
        base_c = np.array([-0.012, 0.045 * side, 0.05])
        pts = [base_c + [0.032, 0.0, 0], base_c + [-0.03, 0.022 * side, -0.005],
               base_c + [-0.025, -0.026 * side, 0.0], base_c + [-0.012, 0.02 * side, 0.085]]
        head.append(tetra(pts, m["ear"]))
        ib = base_c + [0.022, 0, 0.006]
        ipts = [ib + [0.004, 0, 0], ib + [-0.006, 0.012 * side, 0.0], ib + [-0.006, -0.014 * side, 0.002],
                ib + [-0.026, 0.016 * side, 0.065]]
        head.append(tetra(ipts, m["inner"]))
        ec = np.array([0.058, 0.034 * side, 0.016])
        if eyes_closed:
            head.append(Ellipsoid(ec + [0.004, 0, 0], (0.008, 0.024, 0.005), m["lid"], rot_x(-0.3 * side)))
        else:
            head.append(Ellipsoid(ec, (0.019, 0.029, 0.022), m["eye"], rot_z(0.35 * side)))
            head.append(Ellipsoid(ec + [0.015, 0.004 * side, 0.008], (0.005, 0.005, 0.005), m["spark"]))
    head = transform(head, rot_y(head_pitch), head_c)
    prims += head
    return scale(prims, s)


def _tail_curve(mode, a, body_z, stretch):
    root = np.array([-0.2 * stretch, 0.0, body_z + 0.02])
    sway = math.sin(a * 0.5) * 0.05
    if mode == "up":        # relaxed question-mark tail
        return [root, root + [-0.07, sway * 0.3, 0.1], root + [-0.08, sway * 0.6, 0.22],
                root + [-0.04, sway, 0.31], root + [0.02, sway, 0.33]]
    if mode == "back":      # streaming behind while running
        w = math.sin(a) * 0.03
        return [root, root + [-0.12, 0, 0.0 + w], root + [-0.24, 0, -0.02 - w], root + [-0.34, 0, 0.0 + w]]
    if mode == "puff":      # bottle-brush straight up
        return [root, root + [-0.03, 0, 0.12], root + [-0.035, 0, 0.24], root + [-0.02, 0, 0.34]]
    if mode == "wrap":      # sitting: tail lies around the feet
        root = np.array([-0.14, 0.0, 0.05])
        flick = math.sin(a) * 0.03
        return [root, root + [-0.04, 0.1, -0.02], root + [0.06, 0.16, -0.025],
                root + [0.18, 0.14, -0.025], root + [0.25, 0.1 + flick, -0.02]]
    # curl around a loaf
    root = np.array([-0.2, 0.0, 0.06])
    return [root, root + [-0.02, 0.1, -0.03], root + [0.12, 0.15, -0.035], root + [0.26, 0.13, -0.035],
            root + [0.33, 0.08, -0.035]]


def _resample(ctrl, n):
    """Catmull-Rom through control points, n evenly spaced samples."""
    P = [np.asarray(c, dtype=np.float64) for c in ctrl]
    P = [P[0]] + P + [P[-1]]
    dense = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for t in np.linspace(0, 1, 12, endpoint=False):
            t2, t3 = t * t, t * t * t
            dense.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                                + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    dense.append(P[-2])
    dense = np.array(dense)
    seg = np.linalg.norm(np.diff(dense, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    targets = np.linspace(0, cum[-1], n)
    return [np.array([np.interp(tt, cum, dense[:, j]) for j in range(3)]) for tt in targets]


# Eye positions (model space, before scaling by size) used for night eye-glow.
def cat_eye_points(pose):
    return [np.array([0.33, 0.034, 0.416]) * 1.18, np.array([0.33, -0.034, 0.416]) * 1.18]


# ===========================================================================
# Props
# ===========================================================================
def _leafy(base, dark, light):
    base, dark, light = C(*base), C(*dark), C(*light)

    def pat(p, l, n):
        nz = wave_noise(p, 30.0) * 0.6 + wave_noise(p * 2.1, 30.0) * 0.4
        col = mix(np.broadcast_to(base, (len(p), 3)), dark, smooth(0.1, -0.5, nz))
        col = mix(col, light, smooth(0.35, 0.8, nz) * smooth(-0.2, 0.6, n[:, 2]))
        return col
    return pat


def bush(seed):
    rng = np.random.default_rng(seed)
    hue = rng.integers(0, 3)
    base, dark, light = [((70, 150, 70), (34, 92, 50), (150, 210, 110)),
                         ((60, 138, 84), (28, 84, 58), (130, 200, 120)),
                         ((88, 156, 60), (44, 98, 40), (170, 214, 100))][hue]
    mat = Mat(base, pattern=_leafy(base, dark, light), fur=0.0, rim=0.25)
    prims = []
    for _ in range(6):
        r = rng.uniform(0.17, 0.25)
        x, y = rng.uniform(-0.16, 0.16, size=2)
        prims.append(Ellipsoid((x, y, r * 0.95 + rng.uniform(0, 0.08)), (r, r, r * 0.9), mat))
    prims.append(Ellipsoid((0, 0, 0.42), (0.2, 0.2, 0.17), mat))
    prims = scale(prims, 1.3)
    if rng.random() < 0.5:
        fl = Mat(tuple(rng.choice([(255, 120, 150), (255, 240, 120), (250, 250, 255), (200, 140, 255)])),
                 fur=0.0, rim=0.2, outline=False)
        for _ in range(7):
            th = rng.uniform(0, 2 * math.pi)
            ph = rng.uniform(0.2, 1.2)
            c = np.array([math.cos(th) * math.sin(ph) * 0.36, math.sin(th) * math.sin(ph) * 0.36,
                          0.4 + math.cos(ph) * 0.28])
            prims.append(Ellipsoid(c, (0.04, 0.04, 0.04), fl))
    return prims


def tree(seed):
    rng = np.random.default_rng(seed)
    bark = Mat((120, 82, 52), pattern=lambda p, l, n: mix(np.broadcast_to(C(122, 84, 54), (len(p), 3)),
                                                        C(84, 56, 36), smooth(0.2, 0.8, np.sin(p[:, 2] * 60 + wave_noise(p, 20) * 2))),
               fur=0.0, rim=0.15)
    base, dark, light = [((64, 140, 64), (30, 86, 44), (140, 200, 100)),
                         ((92, 150, 56), (46, 92, 36), (176, 214, 96))][int(rng.integers(0, 2))]
    leaf = Mat(base, pattern=_leafy(base, dark, light), fur=0.0, rim=0.3)
    prims = [Ellipsoid((0, 0, 0.32), (0.12, 0.12, 0.36), bark),
             Ellipsoid((0.0, 0.0, 0.05), (0.18, 0.18, 0.08), bark)]
    for _ in range(7):
        r = rng.uniform(0.26, 0.36)
        x, y = rng.uniform(-0.22, 0.22, size=2)
        z = rng.uniform(0.75, 1.1)
        prims.append(Ellipsoid((x, y, z), (r, r, r * 0.9), leaf))
    prims.append(Ellipsoid((0, 0, 1.22), (0.32, 0.32, 0.25), leaf))
    if rng.random() < 0.6:
        apple = Mat((230, 50, 50), spec=0.8, power=30, fur=0, outline=False)
        for _ in range(5):
            th = rng.uniform(0, 2 * math.pi)
            prims.append(Ellipsoid((math.cos(th) * 0.4, math.sin(th) * 0.4, rng.uniform(0.85, 1.25)),
                                   (0.04, 0.04, 0.04), apple))
    return prims


def rock(seed):
    rng = np.random.default_rng(seed)
    g = rng.integers(130, 170)

    def pat(p, l, n):
        nz = wave_noise(p, 16.0)
        col = mix(np.broadcast_to(C(g, g - 4, g - 10), (len(p), 3)), C(g - 50, g - 54, g - 58), smooth(0.0, -0.7, nz))
        moss = smooth(0.5, 0.9, n[:, 2]) * smooth(0.0, 0.5, wave_noise(p * 1.7, 9.0))
        return mix(col, C(110, 150, 70), moss * 0.8)
    mat = Mat((g, g, g), pattern=pat, fur=0.0, rim=0.2, spec=0.15, power=10)
    prims = [Ellipsoid((0, 0, 0.16), (0.3, 0.26, 0.2), mat, rot_z(rng.uniform(0, 3)))]
    prims.append(Ellipsoid((rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15), 0.28), (0.18, 0.16, 0.15), mat))
    prims.append(Ellipsoid((0.2, -0.18, 0.07), (0.1, 0.09, 0.07), mat))
    return prims


def bone():
    m = Mat((250, 244, 226), spec=0.4, power=20, fur=0.0, rim=0.35)
    prims = [Ellipsoid((0, 0, 0.08), (0.13, 0.035, 0.035), m)]
    for sx in (1, -1):
        for sy in (1, -1):
            prims.append(Ellipsoid((0.13 * sx, 0.04 * sy, 0.08), (0.045, 0.045, 0.045), m))
    return scale(prims, 1.5)


def house(door_open=False):
    """Cosy cottage on a 2x2 tile footprint centred at origin, door facing +x+y (toward viewer)."""
    wall = Mat((246, 228, 196), pattern=lambda p, l, n: mix(
        np.broadcast_to(C(248, 232, 200), (len(p), 3)), C(222, 200, 166),
        smooth(0.7, 1.0, np.abs(np.sin(p[:, 2] * 38)))), fur=0.0, rim=0.1)
    trim = Mat((150, 92, 60), fur=0.0, rim=0.1)

    def roof_pat(p, l, n):
        row = np.sin(p[:, 2] * 46)
        tile = np.abs(np.sin((p[:, 0] - p[:, 1]) * 30 + (row > 0) * 1.57))
        col = mix(np.broadcast_to(C(214, 82, 66), (len(p), 3)), C(160, 52, 46), smooth(0.6, 1.0, row))
        return mix(col, C(176, 60, 50), smooth(0.85, 1.0, tile))
    roof = Mat((210, 80, 64), pattern=roof_pat, fur=0.0, rim=0.2)
    glass = Mat((255, 214, 120), emissive=0.65, fur=0.0, spec=0.6, power=30)
    door = Mat((132, 78, 44), pattern=lambda p, l, n: mix(np.broadcast_to(C(140, 84, 48), (len(p), 3)), C(100, 58, 32),
                                                          smooth(0.8, 1.0, np.abs(np.sin((p[:, 0] - p[:, 1]) * 40)))),
               fur=0.0, rim=0.1)
    chimney = Mat((170, 96, 80), fur=0.0, rim=0.1)
    prims = []
    # stone base + walls (rotated 0: walls aligned to world axes)
    prims.append(box((0, 0, 0.06), (0.78, 0.78, 0.06), Mat((168, 160, 150), fur=0.0)))
    prims.append(box((0, 0, 0.5), (0.7, 0.7, 0.42), wall))
    # roof: gable along x axis
    hw, hl, ztop, zb = 0.86, 0.86, 1.42, 0.86
    prims.append(prism([(-hl, -hw, zb), (-hl, hw, zb), (-hl, 0, ztop),
                        (hl, -hw, zb), (hl, hw, zb), (hl, 0, ztop)], roof))
    prims.append(box((-0.35, -0.35, 1.25), (0.09, 0.09, 0.3), chimney))
    # door on +y face (faces screen-left-down) and +x face windows
    dx = 0.0
    if door_open:
        prims.append(box((dx, 0.705, 0.36), (0.16, 0.012, 0.26), Mat((40, 24, 20), fur=0)))
        prims.append(box((dx - 0.2, 0.83, 0.36), (0.012, 0.13, 0.26), door))
    else:
        prims.append(box((dx, 0.71, 0.36), (0.16, 0.02, 0.26), door))
        prims.append(Ellipsoid((dx + 0.11, 0.735, 0.36), (0.02, 0.02, 0.02), Mat((255, 210, 80), spec=1, fur=0)))
    prims.append(box((dx, 0.75, 0.64), (0.2, 0.06, 0.025), trim))
    # windows
    for wx in (-0.42, 0.42):
        prims.append(box((wx, 0.705, 0.52), (0.12, 0.012, 0.12), glass))
        prims.append(box((wx, 0.715, 0.52), (0.13, 0.008, 0.013), trim))
        prims.append(box((wx, 0.715, 0.52), (0.013, 0.008, 0.13), trim))
        prims.append(box((wx, 0.73, 0.38), (0.14, 0.04, 0.03), trim))
    for wy in (-0.3, 0.3):
        prims.append(box((0.705, wy, 0.52), (0.012, 0.12, 0.12), glass))
        prims.append(box((0.715, wy, 0.52), (0.008, 0.13, 0.013), trim))
        prims.append(box((0.715, wy, 0.52), (0.008, 0.013, 0.13), trim))
    # flower boxes
    fl = Mat((255, 110, 150), fur=0, outline=False)
    for wx in (-0.42, 0.42):
        for k in range(5):
            prims.append(Ellipsoid((wx - 0.1 + k * 0.05, 0.77, 0.43), (0.025, 0.025, 0.025),
                                   fl if k % 2 else Mat((255, 230, 90), fur=0, outline=False)))
    return prims


# ---------------------------------------------------------------------------
# pigs and troughs
# ---------------------------------------------------------------------------
def pig(pose="walk", phase=0.0):
    """pose: walk | stand | eat | sleep. A round pink farm pig, chunky and soft."""
    a = phase * 2 * math.pi

    def skin(p, l, n):
        nz = wave_noise(p * 2.0, 14.0)
        base = np.broadcast_to(C(240, 170, 165), (len(p), 3))
        col = mix(base, C(214, 132, 130), smooth(0.2, 0.9, nz) * 0.45)
        belly = smooth(0.0, -0.8, n[:, 2])
        col = mix(col, C(250, 200, 190), belly * 0.5)
        return mix(col, C(150, 110, 90), smooth(0.55, 0.95, wave_noise(p * 3.1 + 4, 8.0)) * 0.35)  # mud spots
    body = Mat((240, 170, 165), pattern=skin, fur=0.05, rim=0.35, spec=0.25, power=14)
    snout = Mat((236, 140, 140), fur=0.0, rim=0.2, spec=0.35, power=20)
    dark = Mat((60, 30, 34), fur=0.0, rim=0.1, spec=0.6, power=40)
    hoof = Mat((90, 64, 60), fur=0.0, rim=0.1, spec=0.3, power=20)
    prims = []
    bz = 0.27
    head_dz, head_pitch = 0.0, 0.0
    legs = "walk"
    eyes_closed = False
    if pose == "walk":
        bz += abs(math.sin(a)) * 0.015
    elif pose == "eat":
        head_dz, head_pitch = -0.13 - 0.02 * math.sin(a * 2), 0.6
        legs = "stand"
    elif pose == "stand":
        legs = "stand"
        head_dz = 0.01 * math.sin(a)
    elif pose == "sleep":
        legs = "flop"
        bz = 0.17 + 0.008 * math.sin(a)
        eyes_closed = True
    if legs == "flop":
        prims.append(Ellipsoid((0, 0.02, bz), (0.3, 0.2, 0.15), body, rot_x(0.35)))
        hc = np.array([0.3, 0.04, 0.14])
        for lx in (-0.16, 0.16):
            prims.append(Ellipsoid((lx, 0.2, 0.07), (0.05, 0.1, 0.04), body))
    else:
        prims.append(Ellipsoid((0, 0, bz), (0.3, 0.19, 0.18), body))
        prims.append(Ellipsoid((0.15, 0, bz + 0.02), (0.15, 0.17, 0.16), body))
        hc = np.array([0.32, 0, bz + 0.06 + head_dz])
        for i, (lx, ly) in enumerate(((0.17, 0.1), (0.17, -0.1), (-0.17, 0.1), (-0.17, -0.1))):
            sw = math.sin(a + (0 if i in (0, 3) else math.pi)) * 0.06 if legs == "walk" else 0.0
            prims.append(Ellipsoid((lx + sw, ly, 0.08), (0.05, 0.05, 0.08), body))
            prims.append(Ellipsoid((lx + sw * 1.3, ly, 0.02), (0.045, 0.045, 0.025), hoof))
    # head
    prims.append(Ellipsoid(hc, (0.13, 0.14, 0.12), body, rot_y(head_pitch * 0.5)))
    fwd = np.array([math.cos(head_pitch), 0, -math.sin(head_pitch)])
    sc = hc + fwd * 0.12 + np.array([0, 0, -0.015])
    prims.append(Ellipsoid(sc, (0.04, 0.065, 0.055), snout, rot_y(head_pitch)))
    for ny in (-0.022, 0.022):
        prims.append(Ellipsoid(sc + fwd * 0.035 + np.array([0, ny, 0]), (0.012, 0.012, 0.018), dark))
    for ey in (-0.06, 0.06):
        if eyes_closed:
            prims.append(Ellipsoid(hc + fwd * 0.08 + np.array([0, ey, 0.04]), (0.01, 0.025, 0.006), dark))
        else:
            prims.append(Ellipsoid(hc + fwd * 0.09 + np.array([0, ey, 0.045]), (0.02, 0.02, 0.022), dark))
        # floppy triangular ears
        prims.append(Ellipsoid(hc + np.array([0.02, ey * 1.5, 0.1]), (0.06, 0.04, 0.02), snout,
                               rot_y(0.7) @ rot_x(0.5 if ey > 0 else -0.5)))
    # curly tail
    for k in range(6):
        t = k / 5 * 4.0
        prims.append(Ellipsoid((-0.3 - 0.03 * math.cos(t), 0.03 * math.sin(t), bz + 0.05 + k * 0.012),
                               (0.018, 0.018, 0.018), body))
    return prims


def trough():
    """A wooden feeding trough full of slop."""
    def wood(p, l, n):
        g = wave_noise(p * np.array([1.0, 8.0, 8.0]), 18.0)
        return mix(np.broadcast_to(C(150, 100, 60), (len(p), 3)), C(100, 64, 38), smooth(-0.3, 0.6, g))
    w = Mat((150, 100, 60), pattern=wood, fur=0.0, rim=0.2, spec=0.15, power=10)

    def slop(p, l, n):
        g = wave_noise(p * 3.0, 20.0)
        col = mix(np.broadcast_to(C(170, 140, 70), (len(p), 3)), C(120, 150, 60), smooth(0.0, 0.8, g))
        return mix(col, C(230, 120, 60), smooth(0.6, 0.9, wave_noise(p * 5 + 2, 10.0)))
    s = Mat((170, 140, 70), pattern=slop, fur=0.0, rim=0.1, spec=0.7, power=30)
    prims = []
    prims.append(box((0, -0.2, 0.13), (0.44, 0.035, 0.12), w, rot_x(0.3)))
    prims.append(box((0, 0.2, 0.13), (0.44, 0.035, 0.12), w, rot_x(-0.3)))
    prims.append(box((0.44, 0, 0.13), (0.035, 0.24, 0.13), w))
    prims.append(box((-0.44, 0, 0.13), (0.035, 0.24, 0.13), w))
    prims.append(box((0, 0, 0.04), (0.42, 0.15, 0.035), w))
    prims.append(Ellipsoid((0, 0, 0.16), (0.4, 0.16, 0.05), s))
    for lx in (-0.36, 0.36):
        prims.append(box((lx, 0, 0.03), (0.05, 0.27, 0.03), w))
    return prims


# ---------------------------------------------------------------------------
# sheep
# ---------------------------------------------------------------------------
def sheep(pose="walk", phase=0.0):
    """pose: walk | graze | stand | boing. A round, cloud-fluffy, bright-grey sheep with curly horns."""
    a = phase * 2 * math.pi

    def wool_pat(p, l, n):
        nz = wave_noise(p * 3.0, 26.0)
        base = np.broadcast_to(C(238, 238, 236), (len(p), 3))
        col = mix(base, C(206, 206, 210), smooth(0.1, 0.9, nz) * 0.6)
        return mix(col, C(252, 250, 246), smooth(0.4, 0.95, n[:, 2]) * 0.5)
    wool = Mat((238, 238, 236), pattern=wool_pat, fur=0.6, rim=0.5, spec=0.05, power=6)
    face = Mat((92, 86, 90), fur=0.1, rim=0.3, spec=0.25, power=14)
    pink = Mat((236, 160, 168), fur=0.0, rim=0.2, spec=0.3, power=20)
    eye = Mat((20, 16, 20), fur=0.0, rim=0.1, spec=0.9, power=60)
    shine = Mat((255, 255, 255), fur=0.0, rim=0.0, spec=0.0, power=10, emissive=0.9)
    horn = Mat((214, 190, 150), fur=0.0, rim=0.3, spec=0.4, power=24)
    hoof = Mat((60, 52, 56), fur=0.0, rim=0.1, spec=0.3, power=20)
    prims = []
    bz = 0.32
    head_dz, head_dx = 0.0, 0.0
    legs = "walk"
    if pose == "walk":
        bz += abs(math.sin(a)) * 0.015
    elif pose == "graze":
        head_dz, head_dx = -0.2 - 0.015 * math.sin(a * 2), 0.04
        legs = "stand"
    elif pose == "stand":
        legs = "stand"
        head_dz = 0.012 * math.sin(a)
    elif pose == "boing":
        legs = "tuck"
        bz = 0.36 - 0.06 * math.cos(a)
    # cloud of wool: overlapping balls make a fluffy silhouette
    rng = np.random.default_rng(7)
    for i in range(16):
        u = rng.uniform(-1, 1, 3) * np.array([0.2, 0.13, 0.1])
        r = rng.uniform(0.1, 0.14)
        prims.append(Ellipsoid((u[0], u[1], bz + u[2]), (r, r, r * 0.95), wool))
    prims.append(Ellipsoid((0, 0, bz), (0.25, 0.19, 0.16), wool))
    # legs
    if legs == "tuck":
        for lx, ly in ((0.12, 0.09), (0.12, -0.09), (-0.12, 0.09), (-0.12, -0.09)):
            prims.append(Ellipsoid((lx, ly, bz - 0.15), (0.035, 0.035, 0.05), face))
    else:
        for i, (lx, ly) in enumerate(((0.13, 0.09), (0.13, -0.09), (-0.13, 0.09), (-0.13, -0.09))):
            sw = math.sin(a + (0 if i in (0, 3) else math.pi)) * 0.05 if legs == "walk" else 0.0
            prims.append(Ellipsoid((lx + sw, ly, 0.11), (0.03, 0.03, 0.11), face))
            prims.append(Ellipsoid((lx + sw * 1.2, ly, 0.025), (0.036, 0.036, 0.026), hoof))
    # head: dark little face peeking out of a wool hood
    hc = np.array([0.3 + head_dx, 0, bz + 0.1 + head_dz])
    prims.append(Ellipsoid(hc + np.array([-0.03, 0, 0.05]), (0.1, 0.11, 0.08), wool))           # topknot
    prims.append(Ellipsoid(hc, (0.11, 0.1, 0.105), face, rot_y(0.25)))
    prims.append(Ellipsoid(hc + np.array([0.09, 0, -0.04]), (0.06, 0.065, 0.055), face))      # muzzle
    prims.append(Ellipsoid(hc + np.array([0.14, 0, -0.035]), (0.014, 0.036, 0.014), pink))       # nose
    for ey in (-0.045, 0.045):
        e = hc + np.array([0.075, ey * 1.2, 0.035])
        prims.append(Ellipsoid(e, (0.03, 0.03, 0.034), eye))
        prims.append(Ellipsoid(e + np.array([0.017, ey * 0.1, 0.012]), (0.007, 0.007, 0.007), shine))
        # floppy ears
        prims.append(Ellipsoid(hc + np.array([-0.01, ey * 2.3, 0.02]), (0.05, 0.03, 0.018), face,
                               rot_x(0.5 if ey > 0 else -0.5)))
        prims.append(Ellipsoid(hc + np.array([-0.005, ey * 2.3, 0.024]), (0.032, 0.018, 0.01), pink,
                               rot_x(0.5 if ey > 0 else -0.5)))
        # curly horns: a little spiral of balls on each side
        side = 1 if ey > 0 else -1
        for k in range(7):
            t = k / 6 * 4.2
            rr = 0.065 * (1 - k / 9)
            cpos = hc + np.array([-0.03 + rr * math.cos(t), side * (0.1 + 0.02 * k / 6), 0.06 + rr * math.sin(t)])
            prims.append(Ellipsoid(cpos, (0.03 - k * 0.002,) * 3, horn))
    # cute pom-pom tail with a wag
    wag = 0.03 * math.sin(a * 2)
    prims.append(Ellipsoid((-0.27, wag, bz + 0.06), (0.06, 0.055, 0.06), wool))
    return prims
