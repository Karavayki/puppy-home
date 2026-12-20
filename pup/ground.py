"""Streaming ground: the wrapped lawn is cut into chunks that are painted on demand.

The world's screen-space period is SUP_W x SUP_H pixels (too big to keep as one
surface for large worlds), so it is split into an NCX x NCY grid of chunks.
Each chunk paints its own patch of lawn (periodic value noise) plus every
ground decoration / prop whose footprint touches it. Only chunks near the
view are kept (LRU), and at most a couple are painted per frame.
"""
import random
import time
from collections import OrderedDict

import numpy as np
import pygame

from .world import N, SUP_H, SUP_W, TH, TW, lattice_images, to_screen

NCX = NCY = N // 6
CW, CH = SUP_W // NCX, SUP_H // NCY
assert CW * NCX == SUP_W and CH * NCY == SUP_H


class Ground:
    def __init__(self, level, sprites, shadow_sprite, cache_size=64):
        self.level = level
        self.ph = level.phase
        self.cache = OrderedDict()
        self.cache_size = cache_size
        g = np.random.default_rng
        self.noise = {seed: g(seed).random((cells, cells)).astype(np.float32)
                      for seed, cells in ((11, N // 3), (12, N), (13, N * 3), (14, N // 6), (15, N // 7))}
        self.tg = np.zeros((N, N), bool)
        for (c, r) in level.tall_grass:
            self.tg[c, r] = True
        self.buckets = {}
        self._collect(sprites, shadow_sprite)
        self._fields()
        self.tg_cells = {}
        for (c, r) in level.tall_grass:
            sx, sy = (c - r) * (TW / 2), (c + r) * (TH / 2)
            for ox, oy in lattice_images(sx % SUP_W, sy % SUP_H, SUP_W, SUP_H, TW):
                # store the unwrapped tile coords that land at (ox, oy)
                cc = (ox / (TW / 2) + oy / (TH / 2)) / 2
                rr = (oy / (TH / 2) - ox / (TW / 2)) / 2
                for gx in range(max(0, int((ox - TW / 2) // CW)), min(NCX - 1, int((ox + TW / 2) // CW)) + 1):
                    for gy in range(max(0, int(oy // CH)), min(NCY - 1, int((oy + TH) // CH)) + 1):
                        self.tg_cells.setdefault((gx, gy), []).append((cc, rr))
        grade = np.array(self.ph["grade"], np.float32)
        self.base = np.array([116, 192, 80], np.float32) * grade
        self.warmc = np.array([196, 190, 96], np.float32) * grade
        self.painted = 0
        self.sync_paints = 0
        self.jobs = OrderedDict()        # key -> generator painting that chunk a slice at a time

    def close(self):
        self.jobs.clear()

    def _fields(self):
        """Lawn brightness and warmth sampled twice per tile, once per level."""
        R = 2
        g = (np.arange(N * R + 1, dtype=np.float32) / R)
        wy, wx = np.meshgrid(g, g)          # [x index, y index]
        wx, wy = wx.T, wy.T                 # rows = world y, cols = world x
        n1, n2, n3 = self._noise(wx, wy, 11), self._noise(wx, wy, 12), self._noise(wx, wy, 13)
        meadow = self._noise(wx, wy, 14)
        self.K = (0.84 + 0.18 * n1 + 0.08 * n2 + 0.06 * n3 + 0.1 * (meadow - 0.5)).astype(np.float32)
        self.Wm = np.clip((self._noise(wx, wy, 15) - 0.55) * 3, 0, 1).astype(np.float32)
        self.R = R

    def _sample(self, F, wx, wy):
        u, v = wx * self.R, wy * self.R
        x0, y0 = u.astype(np.int32), v.astype(np.int32)
        fx, fy = u - x0, v - y0
        a = F[y0, x0] * (1 - fx) + F[y0, x0 + 1] * fx
        b = F[y0 + 1, x0] * (1 - fx) + F[y0 + 1, x0 + 1] * fx
        return a * (1 - fy) + b * fy

    # ---------------------------------------------------------------- ops
    def _add(self, order, sx, sy, l, u, r, d, fn):
        sx %= SUP_W
        sy %= SUP_H
        for ox, oy in lattice_images(sx, sy, SUP_W, SUP_H, max(l, u, r, d) + 2):
            x0, x1 = int((ox - l) // CW), int((ox + r) // CW)
            y0, y1 = int((oy - u) // CH), int((oy + d) // CH)
            for cx in range(max(0, x0), min(NCX - 1, x1) + 1):
                for cy in range(max(0, y0), min(NCY - 1, y1) + 1):
                    self.buckets.setdefault((cx, cy), []).append((order, oy, ox, fn))

    def _collect(self, sprites, shadow_sprite):
        lv, ph = self.level, self.ph

        def gcol(c):
            return tuple(int(min(255, v * g)) for v, g in zip(c, ph["grade"]))
        prng = random.Random(lv.number * 31 + 7)
        water, light = gcol((70, 140, 190)), gcol((140, 200, 230))
        for (c, r) in lv.pond:
            sx, sy = to_screen(c + 0.5, r + 0.5)

            def pond(s, ox, oy):
                pts = [(ox, oy - TH / 2 - 1), (ox + TW / 2 + 1, oy), (ox, oy + TH / 2 + 1), (ox - TW / 2 - 1, oy)]
                pygame.draw.polygon(s, water, pts)
            self._add(0, sx, sy, 50, 26, 50, 26, pond)
        for (c, r) in lv.pond:
            for (dc, dr), (p0, p1) in (((-1, 0), ((0, 0), (0, 1))), ((1, 0), ((1, 0), (1, 1))),
                                       ((0, -1), ((0, 0), (1, 0))), ((0, 1), ((0, 1), (1, 1)))):
                if ((c + dc) % N, (r + dr) % N) in lv.pond:
                    continue
                for k in range(7):
                    t = (k + 0.5) / 7
                    px = c + p0[0] + (p1[0] - p0[0]) * t
                    py = r + p0[1] + (p1[1] - p0[1]) * t
                    g = prng.randint(150, 196)
                    c1, c2 = gcol((g - 40, g - 44, g - 50)), gcol((g, g - 4, g - 12))

                    def stone(s, ox, oy, c1=c1, c2=c2):
                        pygame.draw.ellipse(s, c1, (ox - 6, oy - 2, 12, 7))
                        pygame.draw.ellipse(s, c2, (ox - 5, oy - 4, 10, 6))
                    self._add(1, *to_screen(px, py), 7, 5, 7, 6, stone)
            for _ in range(2):
                fx, fy = c + prng.uniform(0.25, 0.75), r + prng.uniform(0.25, 0.75)
                lily = prng.random() < 0.5
                leaf, pink = gcol((70, 150, 70)), gcol((255, 170, 200))

                def deco(s, ox, oy, lily=lily, leaf=leaf, pink=pink):
                    if lily:
                        pygame.draw.ellipse(s, leaf, (ox - 8, oy - 4, 16, 8))
                        pygame.draw.polygon(s, water, [(ox, oy), (ox + 8, oy - 3), (ox + 8, oy + 2)])
                        pygame.draw.circle(s, pink, (int(ox - 2), int(oy - 2)), 3)
                    else:
                        pygame.draw.ellipse(s, light, (ox - 9, oy - 2, 18, 4), 1)
                self._add(1, *to_screen(fx, fy), 10, 5, 10, 5, deco)
        for (c, r) in lv.stones:
            for k in range(2):
                fx = c + 0.3 + 0.4 * k + prng.uniform(-0.08, 0.08)
                fy = r + 0.5 + prng.uniform(-0.15, 0.15)
                g = prng.randint(176, 206)
                c1, c2 = gcol((g - 60, g - 64, g - 70)), gcol((g, g - 6, g - 16))

                def st(s, ox, oy, c1=c1, c2=c2):
                    pygame.draw.ellipse(s, c1, (ox - 13, oy - 5, 26, 12))
                    pygame.draw.ellipse(s, c2, (ox - 12, oy - 7, 24, 11))
                self._add(1, *to_screen(fx, fy), 14, 8, 14, 8, st)
        free = [(c, r) for c in range(N) for r in range(N) if (c, r) not in lv.blocked]
        petals = [gcol(c) for c in ((255, 255, 255), (255, 200, 220), (255, 236, 110), (200, 170, 255), (255, 160, 120))]
        yellow, clover = gcol((255, 200, 60)), gcol((70, 130, 50))
        for _ in range(N * N // 3):
            c, r = prng.choice(free)
            fx, fy = c + prng.random(), r + prng.random()
            kind = prng.random()
            if kind < 0.42:
                petal = prng.choice(petals)
                n = 1 if prng.random() < 0.7 else prng.randint(3, 6)
                spots = [(prng.uniform(-10, 10), prng.uniform(-5, 5)) for _ in range(n)] if n > 1 else [(0, 0)]

                def flower(s, ox, oy, petal=petal, spots=spots):
                    for jx, jy in spots:
                        x, y = int(ox + jx), int(oy + jy)
                        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                            pygame.draw.circle(s, petal, (x + dx, y + dy), 2)
                        pygame.draw.circle(s, yellow, (x, y), 1)
                self._add(1, *to_screen(fx, fy), 14, 9, 14, 9, flower)
            elif kind < 0.82:
                def clov(s, ox, oy):
                    pygame.draw.line(s, clover, (ox, oy), (ox - 3, oy - 7), 2)
                    pygame.draw.line(s, clover, (ox, oy), (ox + 1, oy - 8), 2)
                    pygame.draw.line(s, clover, (ox, oy), (ox + 4, oy - 6), 2)
                self._add(1, *to_screen(fx, fy), 5, 9, 6, 2, clov)
            else:
                g = prng.randint(140, 190)
                col = gcol((g, g - 6, g - 14))

                def peb(s, ox, oy, col=col):
                    pygame.draw.ellipse(s, col, (ox - 3, oy - 2, 6, 4))
                self._add(1, *to_screen(fx, fy), 4, 3, 4, 3, peb)
        # props: shadow (order 2), then the sprite (order 3, sorted by screen y)
        sdx, sdy = ph["shadow"]
        shadows = {}
        for kind, w, h in (("bush", 96, 48), ("tree", 104, 52), ("rock", 80, 40), ("house", 230, 100)):
            shadows[kind] = pygame.transform.smoothscale(shadow_sprite, (w, h))
        props = [((c + 0.5, r + 0.5), kv) for (c, r), kv in lv.obstacles.items()]
        props.append((lv.house_pos, ("house", 0)))
        for (x, y), kv in props:
            spr, (ax, ay) = sprites.prop(*kv)
            k = {"tree": 2.4, "house": 3.0}.get(kv[0], 1.0)
            sh = shadows[kv[0]]
            shx, shy = sdx * k, 4 + sdy * k
            hw, hh = sh.get_width() / 2, sh.get_height() / 2

            def shadow(s, ox, oy, sh=sh, shx=shx, shy=shy, hw=hw, hh=hh):
                s.blit(sh, (ox + shx - hw, oy + shy - hh))
            sx, sy = to_screen(x, y)
            self._add(2, sx, sy, hw - min(shx, 0), hh - min(shy, 0), hw + max(shx, 0), hh + max(shy, 0), shadow)
            w, h = spr.get_size()

            def prop(s, ox, oy, spr=spr, ax=ax, ay=ay):
                s.blit(spr, (ox - ax, oy - ay))
            self._add(3, sx, sy, ax, ay, w - ax, h - ay, prop)
        for ops in self.buckets.values():
            ops.sort(key=lambda o: (o[0], o[1]))

    # ---------------------------------------------------------------- lawn
    def _noise(self, wx, wy, seed):
        g = self.noise[seed]
        cells = g.shape[0]
        u, v = wx / N * cells, wy / N * cells
        x0, y0 = np.floor(u).astype(np.int32), np.floor(v).astype(np.int32)
        fx, fy = u - x0, v - y0
        fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
        x0 %= cells
        y0 %= cells
        x1, y1 = (x0 + 1) % cells, (y0 + 1) % cells
        top = g[y0, x0] * (1 - fx) + g[y0, x1] * fx
        bot = g[y1, x0] * (1 - fx) + g[y1, x1] * fx
        return top * (1 - fy) + bot * fy

    def _smooth_rows(self, X0, Y0, r0, r1):
        """Smooth lawn colour (noise brightness + warm patches) at 1/8 resolution."""
        qw = CW // 8
        ys, xs = np.mgrid[r0:r1, 0:qw].astype(np.float32)
        sx, sy = X0 + xs * 8 + 4, Y0 + ys * 8 + 4
        a, b = sx / (TW / 2), sy / (TH / 2)
        wx, wy = np.mod((a + b) / 2, N), np.mod((b - a) / 2, N)
        k = self._sample(self.K, wx, wy)[..., None]
        warm = self._sample(self.Wm, wx, wy)[..., None]
        grass = k * (self.base * (1 - warm * 0.25) + self.warmc * warm * 0.25)
        return np.clip(grass, 0, 255).astype(np.uint8)

    def _stripe_mask(self):
        """Per-tile light/dark stripes as a multiply mask. The pattern repeats every
        chunk (chunks are 6 x 6 tiles), so it is rendered once."""
        if getattr(self, "_stripes", None) is None:
            ys, xs = np.mgrid[0:CH, 0:CW].astype(np.float32)
            a, b = (xs + 0.5) / (TW / 2), (ys + 0.5) / (TH / 2)
            cw = np.floor((a + b) / 2).astype(np.int32)
            v = np.where(cw % 2 == 0, 1.035, 0.97) / 1.035 * 255
            m = np.repeat(v.astype(np.uint8)[..., None], 3, axis=2)
            surf = pygame.surfarray.make_surface(np.ascontiguousarray(m.transpose(1, 0, 2)))
            self._stripes = surf.convert() if pygame.display.get_surface() else surf
            self._stripe_gain = 1.035
            d = pygame.Surface((TW, TH))
            d.fill((255, 255, 255))
            pygame.draw.polygon(d, (204, 224, 184), [(TW / 2, 0), (TW, TH / 2), (TW / 2, TH), (0, TH / 2)])
            self._tg_diamond = d.convert() if pygame.display.get_surface() else d
        return self._stripes

    def _painter(self, key):
        """Generator: paints chunk `key` in small slices; the last yield is the surface."""
        cx, cy = key
        X0, Y0 = cx * CW, cy * CH
        eh = CH // 8
        img = np.empty((eh, CW // 8, 3), np.uint8)
        img[:] = self._smooth_rows(X0, Y0, 0, eh)
        # the mask darkens by up to 1/1.035, so brighten the smooth layer to match
        img = np.clip(img.astype(np.float32) * 1.035, 0, 255).astype(np.uint8)
        q = pygame.surfarray.make_surface(np.ascontiguousarray(img.transpose(1, 0, 2)))
        surf = pygame.transform.smoothscale(pygame.transform.smoothscale(q, (CW // 4, CH // 4)), (CW, CH))
        if pygame.display.get_surface() is not None:
            surf = surf.convert()          # display pixel format: much faster blits
        yield None
        surf.blit(self._stripe_mask(), (0, 0), special_flags=pygame.BLEND_MULT)
        # tall grass: darker, yellower ground under the tufts
        for (c, r) in self.tg_cells.get(key, ()):
            sx, sy = (c - r) * (TW / 2) - X0, (c + r) * (TH / 2) - Y0
            surf.blit(self._tg_diamond, (sx - TW / 2, sy), special_flags=pygame.BLEND_MULT)
        yield None
        for i, (_, oy, ox, fn) in enumerate(self.buckets.get(key, ())):
            fn(surf, ox - X0, oy - Y0)
            if i % 30 == 29:
                yield None
        self.painted += 1
        yield surf

    def _paint(self, key):
        for s in self._painter(key):
            pass
        return s

    def _store(self, key, s):
        self.cache[key] = s
        while len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)

    def chunk(self, key):
        s = self.cache.get(key)
        if s is not None:
            self.cache.move_to_end(key)
            return s
        job = self.jobs.pop(key, None)       # finish a half-done one, or paint it all now
        s = None
        for s in (job or self._painter(key)):
            pass
        self.sync_paints += 1
        self._store(key, s)
        return s

    def prewarm(self, cam, size):
        """Paint the chunks of the first view up front (during level load)."""
        W, H = size
        for gy in range(cam[1] // CH, (cam[1] + H - 1) // CH + 1):
            for gx in range(cam[0] // CW, (cam[0] + W - 1) // CW + 1):
                self.chunk((gx % NCX, gy % NCY))

    # ---------------------------------------------------------------- draw
    def draw(self, scr, cam, budget=0.0015):
        """Blit the chunks under the view; paint at most `prefetch` neighbours ahead."""
        W, H = scr.get_size()
        gx0, gy0 = cam[0] // CW, cam[1] // CH
        gx1, gy1 = (cam[0] + W - 1) // CW, (cam[1] + H - 1) // CH
        for gy in range(gy0, gy1 + 1):
            for gx in range(gx0, gx1 + 1):
                s = self.chunk((gx % NCX, gy % NCY))
                scr.blit(s, (gx * CW - cam[0], gy * CH - cam[1]))
        # paint the ring around the view a slice at a time, within a small time budget
        for gy in range(gy0 - 1, gy1 + 2):
            for gx in range(gx0 - 1, gx1 + 2):
                key = (gx % NCX, gy % NCY)
                if key not in self.cache and key not in self.jobs:
                    self.jobs[key] = self._painter(key)
        t0 = time.perf_counter()
        while self.jobs and time.perf_counter() - t0 < budget:
            key, job = next(iter(self.jobs.items()))
            r = next(job)
            if r is not None:
                del self.jobs[key]
                self._store(key, r)
        if len(self.jobs) > 24:                  # view jumped far away: forget stale work
            for k in list(self.jobs)[:-24]:
                del self.jobs[k]
