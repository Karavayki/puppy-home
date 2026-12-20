"""2D helpers: sprite bank, procedural particle sprites, text, icons."""
import math
import os

import pygame

from . import bake

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def font(size):
    for p in FONT_PATHS:
        if os.path.exists(p):
            return pygame.font.Font(p, size)
    return pygame.font.Font(None, int(size * 1.3))


def rle(surf):
    """Run-length encode a per-pixel-alpha sprite: ~6x faster blits on the Pi.
    (Pixel access decodes it, so only use on surfaces that are just blitted.)"""
    s = surf.convert_alpha() if surf.get_bitsize() == 32 else surf
    s.set_alpha(255, pygame.RLEACCEL)
    return s


def from_rgba(arr):
    h, w = arr.shape[:2]
    surf = pygame.image.frombuffer(arr.tobytes(), (w, h), "RGBA")
    return surf.convert_alpha()


class SpriteBank:
    """All baked sprites as pygame surfaces, optionally colour graded per level."""

    def __init__(self, baked):
        self.raw = {}
        self.anchor = {}
        self.meta = {}
        for task, (img, anchor, meta) in baked.items():
            self.raw[task] = from_rgba(img)
            self.anchor[task] = anchor
            self.meta[task] = meta
        self.graded = {}
        self.grade_key = None
        self.set_grade((1.0, 1.0, 1.0))

    def set_grade(self, grade):
        """Colour grade for the current time of day. Sprites are graded lazily, the
        first time each is drawn, so changing level costs nothing up front."""
        key = tuple(round(g, 3) for g in grade)
        if key == self.grade_key:
            return
        self.grade_key = key
        self.identity = all(abs(g - 1) < 0.02 for g in grade)
        self.mul = tuple(min(255, int(255 * g)) for g in grade) + (255,)
        self.add = tuple(max(0, int(255 * (g - 1)) // 3) for g in grade) + (0,)
        self.boost = any(g > 1 for g in grade)
        self.graded = {}

    def _graded(self, key):
        s = self.graded.get(key)
        if s is None:
            s = self.raw[key].copy()
            if not self.identity:
                if self.boost:
                    s.fill(self.add, special_flags=pygame.BLEND_RGB_ADD)
                s.fill(self.mul, special_flags=pygame.BLEND_RGBA_MULT)
            s = rle(s)
            self.graded[key] = s
        return s

    def get(self, name, pose, frame, d):
        key = (name, pose, frame, d)
        return self._graded(key), self.anchor[key]

    def prop(self, name, variant):
        key = (name, "static", variant, 0)
        return self._graded(key), self.anchor[key]

    def frames(self, name, pose):
        return (bake.POSES_PUPPY if name == "puppy" else bake.POSES_CAT)[pose]


# ---------------------------------------------------------------------------
def soft_ellipse(w, h, alpha=110, color=(20, 24, 30)):
    """Blurred ellipse (shadow) using a downscale/upscale blur."""
    small = pygame.Surface((32, 32), pygame.SRCALPHA)
    pygame.draw.ellipse(small, color + (alpha,), (6, 8, 20, 16))
    tiny = pygame.transform.smoothscale(small, (10, 10))
    return pygame.transform.smoothscale(tiny, (w, h))


def radial(radius, inner=(255, 255, 255, 255), outer=(255, 255, 255, 0), steps=24, power=1.6):
    s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for i in range(steps, 0, -1):
        t = i / steps
        k = t ** power
        col = tuple(int(inner[j] * (1 - k) + outer[j] * k) for j in range(4))
        pygame.draw.circle(s, col, (radius, radius), max(1, int(radius * t)))
    return s


def light_mask(radius):
    """Alpha mask for BLEND_RGBA_MIN: transparent centre, opaque rim."""
    s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    s.fill((255, 255, 255, 255))
    steps = 30
    for i in range(steps, 0, -1):
        t = i / steps
        a = int(255 * min(1.0, t ** 2.2 * 1.05))
        pygame.draw.circle(s, (255, 255, 255, a), (radius, radius), int(radius * t))
    return s


def heart(size, color=(240, 70, 90), shine=True):
    ss = 4
    S = size * ss
    s = pygame.Surface((S, S), pygame.SRCALPHA)
    r = S * 0.27
    pygame.draw.circle(s, color, (int(S * 0.3), int(S * 0.36)), int(r))
    pygame.draw.circle(s, color, (int(S * 0.7), int(S * 0.36)), int(r))
    pygame.draw.polygon(s, color, [(S * 0.05, S * 0.45), (S * 0.95, S * 0.45), (S * 0.5, S * 0.92)])
    if shine:
        pygame.draw.circle(s, (255, 255, 255, 170), (int(S * 0.3), int(S * 0.3)), int(r * 0.35))
    out = pygame.transform.smoothscale(s, (size, size))
    return out


def outline_sprite(surf, color=(40, 26, 30), px=2):
    w, h = surf.get_size()
    mask = pygame.mask.from_surface(surf)
    sil = mask.to_surface(setcolor=color + (255,), unsetcolor=(0, 0, 0, 0))
    out = pygame.Surface((w + 2 * px, h + 2 * px), pygame.SRCALPHA)
    for dx in range(-px, px + 1):
        for dy in range(-px, px + 1):
            if dx * dx + dy * dy <= px * px + 1:
                out.blit(sil, (px + dx, px + dy))
    out.blit(surf, (px, px))
    return out


def star(size, color=(255, 226, 90)):
    ss = 4
    S = size * ss
    s = pygame.Surface((S, S), pygame.SRCALPHA)
    c = S / 2
    pts = []
    for i in range(10):
        r = c * (0.95 if i % 2 == 0 else 0.42)
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((c + math.cos(a) * r, c + math.sin(a) * r))
    pygame.draw.polygon(s, color, pts)
    return pygame.transform.smoothscale(s, (size, size))


def sparkle(size):
    s = radial(size, (255, 250, 220, 255), (255, 220, 120, 0), power=1.0)
    c = size
    pygame.draw.line(s, (255, 255, 240, 230), (c, 2), (c, 2 * size - 2), 2)
    pygame.draw.line(s, (255, 255, 240, 230), (2, c), (2 * size - 2, c), 2)
    return s


def leaf(size, color):
    ss = 4
    S = size * ss
    s = pygame.Surface((S, S // 2), pygame.SRCALPHA)
    pygame.draw.ellipse(s, color, (0, 0, S, S // 2))
    pygame.draw.line(s, tuple(max(0, v - 50) for v in color), (2, S // 4), (S - 2, S // 4), ss)
    return pygame.transform.smoothscale(s, (size, size // 2))


def bubble(symbol, fnt, fg, bg=(255, 255, 255)):
    txt = fnt.render(symbol, True, fg)
    w, h = txt.get_width() + 16, txt.get_height() + 8
    ss = 3
    s = pygame.Surface((w * ss, (h + 8) * ss), pygame.SRCALPHA)
    pygame.draw.rect(s, (50, 34, 40), (0, 0, w * ss, h * ss), border_radius=10 * ss)
    pygame.draw.rect(s, bg, (2 * ss, 2 * ss, (w - 4) * ss, (h - 4) * ss), border_radius=8 * ss)
    cx = w * ss // 2
    pygame.draw.polygon(s, (50, 34, 40), [(cx - 7 * ss, h * ss - 2), (cx + 7 * ss, h * ss - 2), (cx, (h + 8) * ss)])
    pygame.draw.polygon(s, bg, [(cx - 4 * ss, h * ss - 3 * ss), (cx + 4 * ss, h * ss - 3 * ss), (cx, (h + 4) * ss)])
    s = pygame.transform.smoothscale(s, (w, h + 8))
    s.blit(txt, txt.get_rect(center=(w // 2, h // 2)))
    return s


def sun_icon(size, sunset=False):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    col = (255, 170, 70) if sunset else (255, 214, 80)
    for i in range(8):
        a = i * math.pi / 4
        pygame.draw.line(s, col, (c + math.cos(a) * size * 0.3, c + math.sin(a) * size * 0.3),
                         (c + math.cos(a) * size * 0.47, c + math.sin(a) * size * 0.47), 3)
    pygame.draw.circle(s, col, (c, c), int(size * 0.24))
    pygame.draw.circle(s, (255, 245, 200), (c - 2, c - 2), int(size * 0.1))
    return s


def moon_icon(size):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    pygame.draw.circle(s, (240, 236, 200), (c, c), int(size * 0.38))
    pygame.draw.circle(s, (0, 0, 0, 0), (c + int(size * 0.18), c - int(size * 0.12)), int(size * 0.34))
    pygame.draw.circle(s, (255, 255, 255), (int(size * 0.8), int(size * 0.2)), 2)
    return s


def paw_icon(size, color=(255, 255, 255)):
    ss = 4
    S = size * ss
    s = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.ellipse(s, color, (S * 0.25, S * 0.45, S * 0.5, S * 0.42))
    for x, y in ((0.18, 0.3), (0.38, 0.15), (0.62, 0.15), (0.82, 0.3)):
        pygame.draw.ellipse(s, color, (S * (x - 0.1), S * (y - 0.1), S * 0.2, S * 0.24))
    return pygame.transform.smoothscale(s, (size, size))


class Text:
    """Cached outlined text."""

    def __init__(self):
        self.fonts = {}
        self.cache = {}

    def f(self, size):
        if size not in self.fonts:
            self.fonts[size] = font(size)
        return self.fonts[size]

    def render(self, s, size, color=(255, 255, 255), outline=(46, 30, 40), ow=2, shadow=True):
        key = (s, size, color, outline, ow, shadow)
        if key in self.cache:
            return self.cache[key]
        fnt = self.f(size)
        base = fnt.render(s, True, color)
        if outline is None:
            out = base
        else:
            ol = fnt.render(s, True, outline)
            w, h = base.get_width() + ow * 2, base.get_height() + ow * 2 + (3 if shadow else 0)
            out = pygame.Surface((w, h), pygame.SRCALPHA)
            if shadow:
                sh = fnt.render(s, True, (0, 0, 0))
                sh.set_alpha(90)
                for dx in range(-ow, ow + 1):
                    out.blit(sh, (ow + dx, ow + 3))
            for dx in range(-ow, ow + 1):
                for dy in range(-ow, ow + 1):
                    if dx * dx + dy * dy <= ow * ow + 1:
                        out.blit(ol, (ow + dx, ow + dy))
            out.blit(base, (ow, ow))
        if len(self.cache) > 600:
            self.cache.clear()
        self.cache[key] = out
        return out

    def blit(self, surf, s, size, pos, anchor="center", **kw):
        img = self.render(s, size, **kw)
        r = img.get_rect(**{anchor: pos})
        surf.blit(img, r)
        return r
