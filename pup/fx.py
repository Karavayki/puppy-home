"""Particles and lighting. Particles live in world-surface pixel coordinates."""
import math
import random

import pygame

from . import gfx


class Particle:
    __slots__ = ("kind", "x", "y", "vx", "vy", "life", "max", "size", "rot", "vr", "color", "img")

    def __init__(self, kind, x, y, vx=0.0, vy=0.0, life=1.0, size=1.0, color=None, img=None, rot=0.0, vr=0.0):
        self.kind, self.x, self.y, self.vx, self.vy = kind, x, y, vx, vy
        self.life = self.max = life
        self.size, self.color, self.img, self.rot, self.vr = size, color, img, rot, vr


class FX:
    MAX = 420

    def __init__(self, text):
        self.p = []
        self.text = text
        self.dust = [gfx.radial(r, (236, 222, 190, 170), (236, 222, 190, 0), power=1.2) for r in range(3, 15)]
        self.smoke = [gfx.radial(r, (210, 210, 214, 120), (210, 210, 214, 0), power=1.1) for r in range(4, 22, 2)]
        self.glow = gfx.radial(16, (255, 240, 150, 255), (255, 200, 80, 0), power=1.3)
        self.glow_small = gfx.radial(7, (220, 255, 140, 255), (180, 255, 90, 0), power=1.2)
        self.spark = gfx.sparkle(9)
        self.heart = gfx.heart(18)
        self.star = gfx.star(14)
        self.leaves = [gfx.leaf(14, c) for c in ((214, 140, 50), (186, 96, 40), (150, 176, 60), (232, 186, 70))]
        self.leaf_rot = [[pygame.transform.rotate(l, a) for a in range(0, 360, 30)] for l in self.leaves]
        self.ripple = None

    def add(self, *a, **k):
        if len(self.p) < self.MAX:
            self.p.append(Particle(*a, **k))

    # -- emitters ------------------------------------------------------
    def puff(self, x, y, n=1, spread=6):
        for _ in range(n):
            self.add("dust", x + random.uniform(-spread, spread), y + random.uniform(-3, 3),
                     random.uniform(-14, 14), random.uniform(-16, -4), life=random.uniform(0.35, 0.6))

    def sparkles(self, x, y, n=10, speed=80):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            s = random.uniform(0.3, 1) * speed
            self.add("spark", x, y, math.cos(a) * s, math.sin(a) * s * 0.6 - 30, life=random.uniform(0.4, 0.8))

    def hearts(self, x, y, n=8):
        for _ in range(n):
            self.add("heart", x + random.uniform(-20, 20), y + random.uniform(-10, 10),
                     random.uniform(-25, 25), random.uniform(-90, -50), life=random.uniform(1.0, 1.6))

    def confetti(self, x, y, n=60):
        cols = [(255, 90, 110), (255, 210, 70), (120, 210, 255), (150, 240, 130), (220, 150, 255)]
        for _ in range(n):
            a = random.uniform(-math.pi, 0)
            s = random.uniform(120, 300)
            self.add("confetti", x, y, math.cos(a) * s, math.sin(a) * s, life=random.uniform(1.4, 2.4),
                     color=random.choice(cols), rot=random.uniform(0, 6), vr=random.uniform(-12, 12),
                     size=random.uniform(3, 6))

    def text_pop(self, x, y, s, color=(255, 236, 120), size=22):
        img = self.text.render(s, size, color)
        self.add("text", x, y, 0, -46, life=1.0, img=img)

    def stars_burst(self, x, y, n=6):
        for i in range(n):
            a = i / n * math.tau
            self.add("star", x, y, math.cos(a) * 90, math.sin(a) * 50 - 20, life=0.6)

    def zzz(self, x, y):
        img = self.text.render("z", 16, (230, 236, 255), outline=(40, 50, 90), ow=1, shadow=False)
        self.add("text", x, y, random.uniform(8, 16), -20, life=1.6, img=img)

    def rustle(self, x, y):
        for _ in range(3):
            self.add("blade", x + random.uniform(-10, 10), y + random.uniform(-6, 2), random.uniform(-30, 30),
                     random.uniform(-60, -30), life=0.45, color=random.choice([(90, 160, 60), (120, 186, 70)]),
                     rot=random.uniform(0, 6), vr=random.uniform(-10, 10))

    def chimney(self, x, y):
        self.add("smoke", x + random.uniform(-2, 2), y, random.uniform(4, 12), random.uniform(-26, -18),
                 life=random.uniform(2.0, 3.0))

    def leaf(self, x, y):
        k = random.randrange(len(self.leaves))
        self.add("leaf", x, y, random.uniform(20, 50), random.uniform(8, 22), life=random.uniform(6, 10),
                 size=k, rot=random.uniform(0, 12), vr=random.uniform(1.5, 4))

    def firefly(self, x, y):
        self.add("firefly", x, y, random.uniform(-10, 10), random.uniform(-8, 8), life=random.uniform(4, 8),
                 rot=random.uniform(0, 6))

    def zap(self, x, y):
        for _ in range(5):
            self.add("bolt", x, y, life=random.uniform(0.18, 0.35), rot=random.uniform(0, 6.3),
                     size=random.uniform(14, 30))
        for _ in range(10):
            a = random.uniform(0, math.tau)
            s = random.uniform(40, 140)
            self.add("spark", x, y, math.cos(a) * s, math.sin(a) * s * 0.6 - 40, life=random.uniform(0.2, 0.5))

    def ripple_at(self, x, y):
        self.add("ripple", x, y, life=1.4)

    # -- update / draw -------------------------------------------------
    def update(self, dt):
        alive = []
        for q in self.p:
            q.life -= dt
            if q.life <= 0:
                continue
            k = q.kind
            if k == "confetti":
                q.vy += 340 * dt
                q.vx *= 1 - 1.6 * dt
                q.vy *= 1 - 1.2 * dt
            elif k in ("spark", "star"):
                q.vy += 120 * dt
                q.vx *= 1 - 2 * dt
            elif k == "heart":
                q.vx = math.sin(q.life * 6) * 20
            elif k == "leaf":
                q.vx += math.sin(q.life * 1.7 + q.rot) * 20 * dt
            elif k == "firefly":
                q.vx += math.sin(q.life * 2 + q.rot) * 30 * dt
                q.vy += math.cos(q.life * 1.6 + q.rot) * 30 * dt
                q.vx *= 0.98
                q.vy *= 0.98
            elif k == "blade":
                q.vy += 200 * dt
            q.x += q.vx * dt
            q.y += q.vy * dt
            q.rot += q.vr * dt
            alive.append(q)
        self.p = alive

    def draw(self, surf, cam, kinds_below=False):
        cx, cy = cam
        for q in self.p:
            k = q.kind
            if kinds_below != (k in ("dust", "ripple", "blade")):
                continue
            x, y = q.x - cx, q.y - cy
            t = q.life / q.max
            if k == "dust":
                i = min(len(self.dust) - 1, int((1 - t) * len(self.dust)))
                img = self.dust[i]
                img.set_alpha(int(255 * t))
                surf.blit(img, (x - img.get_width() / 2, y - img.get_height() / 2))
            elif k == "smoke":
                i = min(len(self.smoke) - 1, int((1 - t) * len(self.smoke)))
                img = self.smoke[i]
                img.set_alpha(int(200 * min(1, t * 1.5)))
                surf.blit(img, (x - img.get_width() / 2, y - img.get_height() / 2))
            elif k == "spark":
                surf.blit(self.spark, (x - 9, y - 9), special_flags=pygame.BLEND_ADD)
            elif k == "heart":
                self.heart.set_alpha(int(255 * min(1, t * 2)))
                surf.blit(self.heart, (x - 9, y - 9))
            elif k == "star":
                surf.blit(self.star, (x - 7, y - 7))
            elif k == "confetti":
                s = q.size
                c, sn = math.cos(q.rot) * s, abs(math.sin(q.rot * 1.3)) * s * 0.6 + 1
                pygame.draw.polygon(surf, q.color, [(x - c, y - sn), (x + c, y - sn), (x + c, y + sn), (x - c, y + sn)])
            elif k == "text":
                q.img.set_alpha(int(255 * min(1, t * 2.5)))
                surf.blit(q.img, (x - q.img.get_width() / 2, y - q.img.get_height() / 2))
            elif k == "leaf":
                frames = self.leaf_rot[q.size]
                img = frames[int(q.rot) % len(frames)]
                surf.blit(img, (x - 7, y - 7))
            elif k == "blade":
                ex, ey = x + math.cos(q.rot) * 4, y + math.sin(q.rot) * 4
                pygame.draw.line(surf, q.color, (x, y), (ex, ey), 2)
            elif k == "bolt":
                pts = [(x, y)]
                a = q.rot
                L = q.size
                for i in range(1, 5):
                    r = L * i / 4
                    pts.append((x + math.cos(a) * r + random.uniform(-5, 5), y + math.sin(a) * r * 0.7 + random.uniform(-5, 5)))
                pygame.draw.lines(surf, (120, 200, 255), False, pts, 3)
                pygame.draw.lines(surf, (240, 250, 255), False, pts, 1)
            elif k == "ripple":
                r = (1 - t) * 18 + 3
                pygame.draw.ellipse(surf, (200, 236, 255), (x - r, y - r / 2.2, 2 * r, r / 1.1), 1)

    def draw_glow(self, surf, cam):
        """Additive lights (fireflies) drawn after the night overlay."""
        cx, cy = cam
        for q in self.p:
            if q.kind == "firefly":
                pulse = 0.5 + 0.5 * math.sin(q.life * 5 + q.rot)
                if pulse > 0.25:
                    img = self.glow_small
                    surf.blit(img, (q.x - cx - 7, q.y - cy - 7), special_flags=pygame.BLEND_ADD)


class Lighting:
    """Night lighting without any full-screen pass: the level's lawn and sprites are
    pre-darkened when it loads, and light pools are added as small additive glows."""

    def __init__(self, size, phase):
        self.size = size
        self.phase = phase
        self.on = phase["light"] > 0
        self.base = True if self.on else None
        self.masks = {}

    def mask(self, r, color):
        key = (int(r), color)
        if key not in self.masks:
            rr = key[0]
            s = pygame.Surface((rr * 2, rr * 2)).convert()
            s.fill((0, 0, 0))
            steps = 28
            for i in range(steps, 0, -1):
                t = i / steps
                k = (1 - t) ** 1.7
                pygame.draw.circle(s, tuple(int(c * k) for c in color), (rr, rr), max(1, int(rr * t)))
            self.masks[key] = s
        return self.masks[key]

    def draw(self, surf, lights):
        """lights: list of (screen_x, screen_y, radius, rgb) added on top of the scene."""
        if not self.on:
            return
        sw, sh = self.size
        for x, y, r, col in lights:
            if x + r < 0 or y + r < 0 or x - r > sw or y - r > sh:
                continue
            surf.blit(self.mask(r, col), (x - r, y - r), special_flags=pygame.BLEND_RGB_ADD)
