"""Wrapping garden: generation, isometric projection, pathfinding and the baked lawn.

The world is an N x N torus: walking off one side brings you back on the other.
In isometric screen space that torus repeats on a rectangular lattice of
SUP_W x SUP_H pixels, so the whole (endless-looking) lawn is one baked
rectangle that the camera samples with at most four plain blits.
"""
import heapq
import math
import random
from collections import deque

import numpy as np
import pygame

N = 168                         # world is N x N tiles (wraps around)
AREA = (N / 42) ** 2             # how much bigger than the original 42x42 garden
TW, TH = 96, 48                 # tile size on screen
ZPX = 58.8                      # screen px per world unit of height
SUP_W, SUP_H = N * TW, N * TH   # screen-space period of the wrapped world


def to_screen(x, y, z=0.0):
    """Unwrapped world -> unwrapped screen space (origin at world 0,0)."""
    return (x - y) * (TW / 2), (x + y) * (TH / 2) - z * ZPX


def wd(a, b):
    """Shortest wrapped difference b - a on the torus, in (-N/2, N/2]."""
    d = (b - a) % N
    return d - N if d > N / 2 else d


def wdist(ax, ay, bx, by):
    return math.hypot(wd(ax, bx), wd(ay, by))


def cell_of(x, y):
    return int(math.floor(x)) % N, int(math.floor(y)) % N


def neighbors4(c, r):
    yield (c + 1) % N, r
    yield (c - 1) % N, r
    yield c, (r + 1) % N
    yield c, (r - 1) % N


def bfs_dist(blocked, start, limit=None):
    dist = {start: 0}
    q = deque([start])
    while q:
        cur = q.popleft()
        if limit is not None and dist[cur] >= limit:
            continue
        for nxt in neighbors4(*cur):
            if nxt not in dist and nxt not in blocked:
                dist[nxt] = dist[cur] + 1
                q.append(nxt)
    return dist


def _wman(a, b):
    dx = abs(a[0] - b[0])
    dy = abs(a[1] - b[1])
    return min(dx, N - dx) + min(dy, N - dy)


def find_path(blocked, start, goal, cost=None, max_nodes=4000):
    """A* on the wrapped grid. cost: optional dict cell->extra cost."""
    if start == goal:
        return []
    if goal in blocked:
        return None
    openh = [(0, 0, start)]
    came = {start: None}
    g = {start: 0}
    expanded = 0
    while openh:
        _, gc, cur = heapq.heappop(openh)
        if cur == goal:
            path = []
            while cur != start:
                path.append(cur)
                cur = came[cur]
            return path[::-1]
        if gc > g.get(cur, 1e9):
            continue
        expanded += 1
        if expanded > max_nodes:
            return None
        for nxt in neighbors4(*cur):
            if nxt in blocked:
                continue
            ng = gc + 1 + (cost.get(nxt, 0) if cost else 0)
            if ng < g.get(nxt, 1e9):
                g[nxt] = ng
                came[nxt] = cur
                heapq.heappush(openh, (ng + _wman(nxt, goal), ng, nxt))
    return None


def lattice_images(sx, sy, w, h, margin=0):
    """Positions (x, y) of every periodic copy of screen point (sx, sy) whose
    margin box touches the rectangle [0, w) x [0, h)."""
    hx, hy = SUP_W / 2, SUP_H / 2
    out = []
    for a in range(-3, 4):
        for b in range(-3, 4):
            if (a + b) % 2:
                continue
            x, y = sx + a * hx, sy + b * hy
            if -margin <= x < w + margin and -margin <= y < h + margin:
                out.append((x, y))
    return out


# ---------------------------------------------------------------------------
class Level:
    def __init__(self, number, phase, rng=None):
        self.number = number
        self.phase = phase
        self.rng = rng or random.Random()
        for _ in range(200):
            if self._generate():
                break

    # ------------------------------------------------------------------
    def _generate(self):
        rng = self.rng
        hc, hr = rng.randrange(N), rng.randrange(N)
        self.house_cell = (hc, hr)
        self.house_cells = {((hc + i) % N, (hr + j) % N) for i in (0, 1) for j in (0, 1)}
        self.house_pos = (hc + 1.0, hr + 1.0)
        self.door_cell = (hc, (hr + 2) % N)
        self.door_pos = (hc + 1.0, hr + 2.15)
        # the puppy starts on the far side of the torus
        sc = (hc + N // 2 + rng.randint(-3, 3)) % N
        sr = (hr + N // 2 + rng.randint(-3, 3)) % N
        self.start = (sc, sr)

        def near(cell, center, rad):
            return _wman(cell, center) <= rad

        density = min(0.11 + 0.008 * self.number, 0.17)
        self.obstacles = {}
        self.pond = set()
        for _ in range(int(5 * AREA)):
            pc, pr = rng.randrange(N), rng.randrange(N)
            shape = [(0, 0), (1, 0), (0, 1), (1, 1), (2, 0), (2, 1), (1, 2), (0, -1)]
            k = rng.randint(2, 6)
            for dx, dy in shape[:k]:
                self.pond.add(((pc + dx) % N, (pr + dy) % N))
        self.pond = {c for c in self.pond if not near(c, self.start, 3) and not near(c, (hc, hr), 4)}
        for c in range(N):
            for r in range(N):
                cell = (c, r)
                if cell in self.pond or near(cell, self.start, 2):
                    continue
                if -1 <= wd(hc, c) <= 2 and -1 <= wd(hr, r) <= 3:
                    continue
                grove = 0.55 + 0.9 * (0.5 + 0.5 * math.sin(c * 0.61 + self.number) * math.cos(r * 0.47 - self.number * 0.7))
                if rng.random() < density * grove:
                    roll = rng.random()
                    if roll < 0.58:
                        self.obstacles[cell] = ("bush", rng.randrange(4))
                    elif roll < 0.78:
                        self.obstacles[cell] = ("rock", rng.randrange(3))
                    else:
                        self.obstacles[cell] = ("tree", rng.randrange(3))
        self.blocked = set(self.obstacles) | self.pond | self.house_cells
        # the puppy starts at the spot that is the longest walk from home
        from_door = bfs_dist(self.blocked, self.door_cell)
        if len(from_door) < N * N * 0.5:
            return False
        self.start = max(from_door, key=from_door.get)
        dist = bfs_dist(self.blocked, self.start)
        if self.door_cell not in dist or dist[self.door_cell] < N * 0.7:
            return False
        self.walkable = set(dist)
        far = [c for c, d in dist.items() if d >= 8 and c != self.door_cell]
        n_cats = int(min(28 + 6 * self.number, 68) * AREA / 4 * 1.5)
        if len(far) < n_cats + 30:
            return False
        rng.shuffle(far)
        self.cat_spawns = far[:n_cats]
        self.guard = None
        if self.number >= 2:
            cand = [c for c, d in dist.items() if 2 <= _wman(c, self.door_cell) <= 4 and c not in self.cat_spawns]
            if cand:
                self.guard = rng.choice(cand)
                self.cat_spawns[-1] = self.guard
        cand = [c for c, d in dist.items() if d >= 3 and c not in self.cat_spawns and c != self.door_cell]
        rng.shuffle(cand)
        self.bones = []
        for c in cand:
            if all(_wman(c, b) >= 6 for b in self.bones):
                self.bones.append(c)
            if len(self.bones) == int(12 * AREA * 0.6):
                break
        self.tall_grass = set()
        free = [c for c in self.walkable if c not in self.bones and not near(c, self.start, 2)
                and c != self.door_cell and c not in self.cat_spawns]
        rng.shuffle(free)
        for seed in free[:int(34 * AREA)]:
            patch = [seed]
            for _ in range(rng.randint(1, 4)):
                nb = [n for n in neighbors4(*patch[-1]) if n in self.walkable and n not in self.bones]
                if nb:
                    patch.append(rng.choice(nb))
            self.tall_grass.update(patch)
        self.tall_grass -= {self.door_cell}
        self._place_pigs(rng, n_cats)
        p = find_path(self.blocked_wise, self.door_cell, self.start, max_nodes=40000) or []
        self.stones = [self.door_cell] + p[:9]
        self._make_fences(rng)
        return True

    def _place_pigs(self, rng, n_cats):
        """Feeding troughs (deadly to fall into) and the pigs that wander between them."""
        n_pigs = round(n_cats / 1.5)          # twice the old half-as-many-as-cats
        want = max(2, n_pigs // 3)
        self.troughs = []
        def open8(c):
            return all(((c[0] + dx) % N, (c[1] + dy) % N) in self.walkable
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
        # a trough whose 8 neighbours are all open can never cut a path: no search needed
        cand = [c for c in self.walkable if _wman(c, self.start) >= 5 and _wman(c, self.door_cell) >= 5
                and c not in self.bones and open8(c)]
        rng.shuffle(cand)
        for c in cand:
            if len(self.troughs) >= want:
                break
            if any(_wman(c, t) < 8 for t in self.troughs):
                continue
            self.troughs.append(c)
        self.trough_set = set(self.troughs)
        self.tall_grass -= self.trough_set
        self.blocked_wise = self.blocked | self.trough_set   # what a careful animal avoids
        spots = [c for c in self.walkable if c not in self.trough_set and _wman(c, self.start) >= 4]
        rng.shuffle(spots)
        self.pig_spawns = spots[:n_pigs]
        # sheep: as many as pigs, but in flocks of 5-10
        self.flocks = []
        left = n_pigs
        cands = [c for c in self.walkable if c not in self.trough_set and _wman(c, self.start) >= 7
                 and _wman(c, self.door_cell) >= 5]
        rng.shuffle(cands)
        for c in cands:
            if left <= 0:
                break
            if any(_wman(c, f[0]) < 12 for f in self.flocks):
                continue
            k = min(left, rng.randint(5, 10))
            spots = [((c[0] + dx) % N, (c[1] + dy) % N) for dx in range(-3, 4) for dy in range(-3, 4)]
            spots = [q for q in spots if q in self.walkable and q not in self.trough_set]
            if len(spots) < k * 2:
                continue
            rng.shuffle(spots)
            members = []
            for q in spots:
                if all(_wman(q, m) >= 2 for m in members):
                    members.append(q)
                if len(members) == k:
                    break
            if len(members) >= 5:
                self.flocks.append((c, members))
                left -= len(members)

    def _make_fences(self, rng):
        """Sparse straight electric fence runs along tile edges, with frequent gates."""
        self.fences = set()       # edges with wire: ('v', x, y) = line x, y..y+1 ; ('h', x, y) = line y, x..x+1
        self.gate_posts = set()   # (x, y) grid points flanking a gate
        self.gates = set()        # gate edges: free to pass but you slow down squeezing through
        runs = int((3 + self.number // 2) * AREA)
        for _ in range(runs):
            vert = rng.random() < 0.5
            x0, y0 = rng.randrange(N), rng.randrange(N)
            length = rng.randint(5, 10)
            if _wman((x0, y0), self.start) < 5 or _wman((x0, y0), self.door_cell) < 6:
                continue
            run_since_gate = 0
            for k in range(length):
                x, y = (x0, (y0 + k) % N) if vert else ((x0 + k) % N, y0)
                edge = ("v" if vert else "h", x, y)
                if run_since_gate >= rng.randint(2, 4):
                    run_since_gate = 0
                    a = (x, y)
                    b = (x, (y + 1) % N) if vert else ((x + 1) % N, y)
                    self.gate_posts.update((a, b))
                    self.gates.add(edge)
                    continue
                # never put wire right next to a blocked cell pair or through the door/start
                if vert:
                    ca, cb = ((x - 1) % N, y), (x, y)
                else:
                    ca, cb = (x, (y - 1) % N), (x, y)
                if ca in self.blocked and cb in self.blocked:
                    continue
                if self.door_cell in (ca, cb) or self.start in (ca, cb):
                    continue
                self.fences.add(edge)
                run_since_gate += 1

    def edge_between(self, a, b):
        """('fence'|'gate'|None) for a step from cell a to neighbour cell b."""
        e = self._edge(a, b)
        if e is None:
            return None
        if e in self.fences:
            return "fence"
        if e in self.gates:
            return "gate"
        return None

    def fence_between(self, a, b):
        e = self._edge(a, b)
        return e if e in self.fences else None

    def _edge(self, a, b):
        (ac, ar), (bc, br) = a, b
        if ar == br:
            if (ac + 1) % N == bc:
                e = ("v", bc, ar)
            elif (ac - 1) % N == bc:
                e = ("v", ac, ar)
            else:
                return None
        elif ac == bc:
            if (ar + 1) % N == br:
                e = ("h", ac, br)
            elif (ar - 1) % N == br:
                e = ("h", ac, ar)
            else:
                return None
        else:
            return None
        return e

    # ------------------------------------------------------------------
    def is_blocked_pt(self, x, y):
        return cell_of(x, y) in self.blocked

    def sight_blocked(self, c):
        return c in self.obstacles or c in self.house_cells

    def line_of_sight(self, x0, y0, x1, y1):
        dx, dy = wd(x0, x1), wd(y0, y1)
        d = math.hypot(dx, dy)
        steps = max(1, int(d / 0.2))
        for i in range(1, steps):
            t = i / steps
            if self.sight_blocked(cell_of(x0 + dx * t, y0 + dy * t)):
                return False
        return True

    def ray_len(self, x, y, ang, max_len):
        """Distance along a ray to the first sight-blocking cell (grid DDA: one step per cell)."""
        sb = getattr(self, "_sight_set", None)
        if sb is None:
            sb = self._sight_set = set(self.obstacles) | set(self.house_cells)
        dx, dy = math.cos(ang), math.sin(ang)
        cx, cy = math.floor(x), math.floor(y)
        sx = 1 if dx > 0 else -1
        sy = 1 if dy > 0 else -1
        tdx = abs(1.0 / dx) if dx else 1e9
        tdy = abs(1.0 / dy) if dy else 1e9
        tx = ((cx + 1 - x) if dx > 0 else (x - cx)) * tdx
        ty = ((cy + 1 - y) if dy > 0 else (y - cy)) * tdy
        while True:
            if tx < ty:
                t = tx
                tx += tdx
                cx += sx
            else:
                t = ty
                ty += tdy
                cy += sy
            if t >= max_len:
                return max_len
            if (cx % N, cy % N) in sb:
                return max(0.0, t - 0.05)

    # ------------------------------------------------------------------
