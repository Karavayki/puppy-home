"""A bot that plays the game: used for the title-screen demo and for playtesting."""
import math

from .world import N, cell_of, find_path, wd, wdist


class Autopilot:
    def __init__(self, skill=1.0):
        self.skill = skill
        self.path = []
        self.replan = 0.0

    def danger_map(self, game):
        cost = {}
        for cat in game.active:
            if cat.state == "stunned":
                continue
            chasing = cat.state in ("chase", "alert")
            reach = 2 if cat.state == "sleep" else int(cat.view) + 1
            cc, cr = cell_of(cat.x, cat.y)
            for dc in range(-reach, reach + 1):
                for dr in range(-reach, reach + 1):
                    c, r = (cc + dc) % N, (cr + dr) % N
                    dx, dy = wd(cat.x, c + 0.5), wd(cat.y, r + 0.5)
                    d = math.hypot(dx, dy)
                    if cat.state == "sleep":
                        w = 6 if d < 1.3 else 0
                    else:
                        diff = abs((math.atan2(dy, dx) - cat.facing + math.pi) % (2 * math.pi) - math.pi)
                        in_cone = d < cat.view and diff < cat.fov * 1.2
                        w = (14 if in_cone else 0) + (30 if d < 1.2 else 0) + (25 if chasing and d < 2.5 else 0)
                    if w:
                        cost[(c, r)] = cost.get((c, r), 0) + w * self.skill
        return cost

    def control(self, game, dt):
        """Return a world-space move vector and whether to bark."""
        p = game.puppy
        lvl = game.level
        here = cell_of(p.x, p.y)
        self.replan -= dt
        bark = any(c.state in ("chase", "alert") and c.dist_to(p) < 1.6 for c in game.active) and p.bark_cd <= 0
        if self.replan <= 0 or not self.path:
            self.replan = 0.45
            cost = self.danger_map(game)
            far = wdist(p.x, p.y, *lvl.door_pos) > 22
            door = None if far else find_path(lvl.blocked_wise, here, lvl.door_cell, cost, max_nodes=3000)
            if door is None:
                # far away: head for a waypoint ~20 tiles along the shortest wrapped way home
                dx, dy = wd(p.x, lvl.door_pos[0]), wd(p.y, lvl.door_pos[1])
                d = math.hypot(dx, dy) or 1.0
                for k in (14, 11, 8, 5):
                    wc = (int(p.x + dx / d * k) % N, int(p.y + dy / d * k) % N)
                    if wc in lvl.walkable and wc not in lvl.blocked_wise:
                        door = find_path(lvl.blocked_wise, here, wc, cost, max_nodes=900)
                        if door:
                            break
            door_cost = (len(door) + sum(cost.get(c, 0) for c in door)) if door is not None else 1e9
            best = None
            near = sorted(game.bones, key=lambda b: wdist(p.x, p.y, b["x"], b["y"]))[:3]
            for b in near:
                if wdist(p.x, p.y, b["x"], b["y"]) > 12:
                    continue
                path = find_path(lvl.blocked_wise, here, b["cell"], cost, max_nodes=1500)
                if path is None:
                    continue
                c = len(path) + sum(cost.get(x, 0) for x in path)
                if best is None or c < best[0]:
                    best = (c, path)
            want_bones = game.bones_got < 5
            if best is not None and (best[0] < 14 or (want_bones and best[0] < 30)):
                self.path = best[1]
            elif door is not None:
                self.path = door
            else:
                self.path = []
        if self.path and self.path[0] == here and len(self.path) > 1:
            self.path.pop(0)
        if here == lvl.door_cell or not self.path:
            tx, ty = lvl.door_pos if here == lvl.door_cell else (here[0] + 0.5, here[1] + 0.5)
        else:
            tx, ty = self.path[0][0] + 0.5, self.path[0][1] + 0.5
            if wdist(p.x, p.y, tx, ty) < 0.18:
                self.path.pop(0)
                if self.path:
                    tx, ty = self.path[0][0] + 0.5, self.path[0][1] + 0.5
        dx, dy = wd(p.x, tx), wd(p.y, ty)
        # jump fences that lie on the way to the next cell
        self.want_jump = False
        nxt = cell_of(tx, ty)
        if nxt != here and lvl.fence_between(here, nxt) and math.hypot(dx, dy) < 0.85:
            self.want_jump = True
        if math.hypot(dx, dy) < 0.05:
            return (0.0, 0.0), bark
        return (dx, dy), bark
