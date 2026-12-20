"""The puppy and the cats (movement, animation state and cat AI)."""
import math
import random

from . import world
from .world import N, cell_of, find_path, wd, wdist

TAU = 2 * math.pi


def ang_diff(a, b):
    return (a - b + math.pi) % TAU - math.pi


def dir_index(ang):
    return int(round(ang / (TAU / 8))) % 8


class Puppy:
    RADIUS = 0.2
    SPEED = 2.7           # tiles / s
    ACCEL = 22.0
    FRICTION = 16.0

    def __init__(self, x, y):
        self.x, self.y = x, y
        self.ux, self.uy = x, y           # unwrapped position (camera continuity)
        self.vx = self.vy = 0.0
        self.facing = math.pi / 4          # toward the viewer
        self.anim_t = 0.0
        self.invuln = 0.0
        self.bark_cd = 0.0
        self.bark_t = 0.0
        self.hurt_t = 0.0
        self.happy = False
        self.idle_t = 0.0
        self.hidden = False
        self.step_t = 0.0
        self.visible = True
        self.jump_t = 0.0          # >0 while in the air
        self.jump_cd = 0.0
        self.zap_t = 0.0           # >0 while knocked down by a fence
        self.slow_t = 0.0          # squeezing through a gate
        self.events = []
        self.bone_n = 0            # bones in the current streak (each: +0.4 size)
        self.boost_t = 0.0         # 20 s after the last bone, fading linearly
        self.hops = []             # remaining bounce scales after a pig/cat launch
        self.chain = []            # sheep pinball: remaining targets (sheep objects, then an exit point)
        self.chain_hit = None      # the sheep just landed on (game reads and clears it)

    JUMP_TIME = 1.1                # plain jump: twice as long and high as it used to be
    JUMP_H = 1.0
    BOOST_TIME = 20.0
    jump_len = 1.1
    jump_h = 1.0
    launch = None                  # (vx, vy) while flying off a pig or cat

    @property
    def boost(self):
        return self.boost_t / self.BOOST_TIME

    @property
    def size(self):
        return 1.0 + 0.4 * self.bone_n * self.boost

    @property
    def speed_mult(self):
        return 1.0 + 1.0 * self.boost          # up to twice the normal top speed

    def eat_bone(self):
        self.bone_n = min(self.bone_n + 1, 4) if self.boost_t > 0 else 1
        self.boost_t = self.BOOST_TIME

    def lose_boost(self):
        self.boost_t = 0.0
        self.bone_n = 0

    @property
    def z(self):
        if self.jump_t <= 0:
            return 0.0
        k = 1 - self.jump_t / self.jump_len
        return math.sin(math.pi * k) * self.jump_h

    @property
    def falling(self):
        return self.jump_t > 0 and self.jump_t < self.jump_len * 0.5

    def _start_launch(self, hops):
        sp = math.hypot(self.vx, self.vy)
        top = self.SPEED * self.speed_mult
        if sp < 0.5:
            vx, vy = math.cos(self.facing) * top, math.sin(self.facing) * top
        else:
            v = max(sp, top * 0.9)
            vx, vy = self.vx / sp * v, self.vy / sp * v
        self.launch = (vx, vy)
        self.hops = list(hops)
        self._next_hop()
        self.events.append("boing")

    def _next_hop(self):
        k = self.hops.pop(0) if self.hops else 0.3
        self.jump_len = self.jump_t = self.JUMP_TIME * 3 * k
        self.jump_h = self.JUMP_H * 2.0 * min(1.0, k + 0.2)
        self.jump_cd = self.jump_len + 0.15

    def hop_to(self, tx, ty, T, h):
        """One ballistic hop that lands exactly on (tx, ty) after T seconds."""
        dx, dy = wd(self.x, tx), wd(self.y, ty)
        self.launch = (dx / T, dy / T)
        if math.hypot(dx, dy) > 0.05:
            self.facing = math.atan2(dy, dx)
        self.jump_len = self.jump_t = T
        self.jump_h = h
        self.jump_cd = T + 0.15
        self.invuln = max(self.invuln, T + 0.3)

    def start_chain(self, targets):
        """Sheep pinball: bounce sheep to sheep, then get flung out past the flock."""
        self.hops = []
        self.chain = list(targets)
        self._chain_next()
        self.events.append("boing")

    def _chain_next(self):
        t = self.chain.pop(0)
        if isinstance(t, tuple):              # the exit: a big throw out of the flock
            self.hop_to(t[0], t[1], 1.0, 1.5)
            self.chain_target = None
        else:
            self.hop_to(t.x, t.y, self.rng_hop(), 1.0 + 0.4 * (len(self.chain) % 2))
            self.chain_target = t

    @staticmethod
    def rng_hop():
        return 0.45 + random.random() * 0.2

    def bounce_off_pig(self):
        """Pig: a launch three times a jump, then one more smaller bounce."""
        self._start_launch((1.0, 0.5))

    def bounce_off_cat(self):
        """Sleeping cat: twice as many bounces as a pig."""
        self._start_launch((1.0, 0.7, 0.5, 0.35))

    def try_jump(self):
        if self.jump_t > 0 or self.jump_cd > 0 or self.zap_t > 0 or self.hurt_t > 0:
            return False
        self.jump_len = self.jump_t = self.JUMP_TIME
        self.jump_h = self.JUMP_H
        self.launch = None
        self.hops = []
        self.jump_cd = self.JUMP_TIME + 0.1
        self.events.append("jump")
        return True

    @property
    def speed(self):
        return math.hypot(self.vx, self.vy)

    def update(self, dt, move, level):
        mx, my = move
        mag = math.hypot(mx, my)
        was_air = self.jump_t > 0
        self.jump_t = max(0.0, self.jump_t - dt)
        self.boost_t = max(0.0, self.boost_t - dt)
        if self.boost_t <= 0:
            self.bone_n = 0
        if was_air and self.jump_t <= 0 and getattr(self, "chain_target", None) is not None:
            self.chain_hit = self.chain_target          # landed on a sheep's woolly back
            self.chain_target = None
        if was_air and self.jump_t <= 0 and self.chain:
            self._chain_next()
            self.events.append("hop")
        elif was_air and self.jump_t <= 0:
            # touchdown: keep bouncing while there are hops left or the spot isn't landable
            if self.launch and (self.hops or cell_of(self.x, self.y) in level.blocked):
                self._next_hop()
                self.events.append("hop")
            elif cell_of(self.x, self.y) in level.blocked:
                self.jump_len = self.jump_t = self.JUMP_TIME * 0.5     # plain jump onto a bush: hop off
                self.jump_h = self.JUMP_H * 0.5
                if not self.launch:
                    sp = math.hypot(self.vx, self.vy) or 1.0
                    top = max(sp, self.SPEED)
                    self.launch = (self.vx / sp * top, self.vy / sp * top) if sp > 0.3 else \
                        (math.cos(self.facing) * self.SPEED, math.sin(self.facing) * self.SPEED)
                self.events.append("hop")
            else:
                self.launch = None
        self.jump_cd = max(0.0, self.jump_cd - dt)
        self.slow_t = max(0.0, self.slow_t - dt)
        if self.zap_t > 0:
            self.zap_t = max(0.0, self.zap_t - dt)
            self.vx = self.vy = 0.0
            self.invuln = max(self.invuln, 0.3)
            self.anim_t += dt
            return
        if self.hurt_t > 0:
            mx = my = 0.0
            mag = 0
        if self.launch and getattr(self, "chain_target", None) is not None and self.jump_t > 0.02:
            t = self.chain_target
            self.launch = (wd(self.x, t.x) / self.jump_t, wd(self.y, t.y) / self.jump_t)
        if self.launch:
            self.vx, self.vy = self.launch
            mag = 0
            mx = my = 0.0
            self._move(self.vx * dt, 0, level)
            self._move(0, self.vy * dt, level)
            self.anim_t += dt * 2
            self.invuln = max(0.0, self.invuln - dt)
            self.bark_cd = max(0.0, self.bark_cd - dt)
            return
        if mag > 0:
            mx, my = mx / mag, my / mag
            sp = self.SPEED * (0.45 if self.slow_t > 0 else 1.0) * self.speed_mult
            tvx, tvy = mx * sp, my * sp
            k = min(1.0, self.ACCEL * dt)
            self.vx += (tvx - self.vx) * k
            self.vy += (tvy - self.vy) * k
            target = math.atan2(my, mx)
            self.facing += ang_diff(target, self.facing) * min(1.0, 16 * dt)
            self.idle_t = 0.0
        else:
            k = min(1.0, self.FRICTION * dt)
            self.vx -= self.vx * k
            self.vy -= self.vy * k
            self.idle_t += dt
        self._move(self.vx * dt, 0, level)
        self._move(0, self.vy * dt, level)
        self.anim_t += dt * (1.0 + self.speed * 0.9)
        self.invuln = max(0.0, self.invuln - dt)
        self.bark_cd = max(0.0, self.bark_cd - dt)
        self.bark_t = max(0.0, self.bark_t - dt)
        self.hurt_t = max(0.0, self.hurt_t - dt)
        self.hidden = cell_of(self.x, self.y) in level.tall_grass
        if self.jump_t <= 0 and cell_of(self.x, self.y) in level.trough_set:
            self.events.append("trough")

    def _blocked(self, x, y, level):
        if self.launch or self.z > 0.35:
            return False             # flying: sail over bushes, rocks and ponds; only landings count
        r = self.RADIUS
        for px, py in ((x - r, y - r), (x + r, y - r), (x - r, y + r), (x + r, y + r)):
            if level.is_blocked_pt(px, py):
                return True
        return False

    def _move(self, dx, dy, level):
        if dx == 0 and dy == 0:
            return
        nx, ny = self.x + dx, self.y + dy
        if not self._blocked(nx, ny, level):
            a, b = cell_of(self.x, self.y), cell_of(nx, ny)
            if a != b:
                kind = level.edge_between(a, b)
                if kind == "fence" and self.z < 0.18:
                    self.zap_t = 1.1
                    self.vx = -self.vx * 0.2
                    self.vy = -self.vy * 0.2
                    self.events.append("zap")
                    return
                if kind == "gate":
                    self.slow_t = 0.4
                    self.events.append("gate")
            self._shift(dx, dy)
            return
        # corner assist: slide sideways around a corner we only clip a little
        for nudge in (0.06, -0.06, 0.12, -0.12):
            if dx != 0:
                if not self._blocked(nx, self.y + nudge, level) and not self._blocked(self.x, self.y + nudge, level):
                    self._shift(0, math.copysign(min(abs(nudge), abs(dx) + 0.02), nudge))
                    return
            else:
                if not self._blocked(self.x + nudge, ny, level) and not self._blocked(self.x + nudge, self.y, level):
                    self._shift(math.copysign(min(abs(nudge), abs(dy) + 0.02), nudge), 0)
                    return
        # bonk: rebound back a little; the puppy keeps facing the same way
        back = -math.copysign(0.05, dx if dx else dy)
        if dx:
            if not self._blocked(self.x + back, self.y, level):
                self._shift(back, 0)
            self.vx *= -0.35
        else:
            if not self._blocked(self.x, self.y + back, level):
                self._shift(0, back)
            self.vy *= -0.35
        if self.launch:
            self.launch = (self.vx, self.vy) if dx == 0 else (self.vx, self.launch[1])

    def _shift(self, dx, dy):
        self.x = (self.x + dx) % N
        self.y = (self.y + dy) % N
        self.ux += dx
        self.uy += dy

    def try_bark(self):
        if self.bark_cd > 0 or self.hurt_t > 0:
            return False
        self.bark_cd = 5.0
        self.bark_t = 0.35
        return True

    def sprite_key(self):
        d = dir_index(self.facing)
        if self.happy:
            return "happy", int(self.anim_t * 7) % 6, d
        if self.zap_t > 0:
            return "hurt", 0, d
        if self.launch:
            return "happy", int(self.anim_t * 7) % 6, d
        if self.jump_t > 0:
            return "run", 2, d
        if self.hurt_t > 0:
            return "hurt", 0, d
        if self.bark_t > 0:
            return "bark", 0, d
        if self.speed > 0.35:
            return "run", int(self.anim_t * 4.2) % 8, d
        if self.idle_t > 3.0:
            return "sit", int(self.idle_t * 1.6) % 4, d
        return "idle", int(self.anim_t * 3) % 8, d


# ---------------------------------------------------------------------------
class Cat:
    def __init__(self, cell, level_num, coat_idx, rng, personality=None):
        self.x, self.y = cell[0] + 0.5, cell[1] + 0.5
        self.rng = rng
        self.coat = coat_idx
        self.name = "cat%d" % coat_idx
        lazy_chance = 0.35 if level_num < 4 else 0.2
        self.personality = personality or ("lazy" if rng.random() < lazy_chance else "prowler")
        hunter = self.personality == "hunter"
        self.walk_speed = 0.85 + 0.05 * level_num
        self.run_speed = min(2.45 + 0.1 * level_num + (0.25 if hunter else 0), 3.15)
        self.view = min(3.5 + 0.15 * level_num + (0.4 if hunter else 0), 5.0)
        self.fov = math.radians(46 if not hunter else 52)
        # body size: kittens see only close by but nap briefly; big toms see twice as far, sleep long
        self.size = 1.0 if self.personality == "guard" else rng.choice((0.7, 0.7, 1.0, 1.0, 1.0, 1.4, 1.4, 2.0))
        vm, self.sleep_mult = {0.7: (0.45, 0.5), 1.0: (1.0, 1.0), 1.4: (1.5, 2.0), 2.0: (2.0, 3.0)}[self.size]
        self.view *= vm
        if self.size >= 1.4:
            self.run_speed = min(self.run_speed * 1.05, 3.2)
        self.hiss_cd = rng.uniform(0, 3)
        self.facing = rng.uniform(0, TAU)
        self.state = "patrol"
        self.timer = rng.uniform(0.5, 2.0)
        self.path = []
        self.repath = 0.0
        self.awareness = 0.0
        self.lost_t = 0.0
        self.last_seen = None
        self.ignore = 0.0
        self.anim_t = rng.uniform(0, 5)
        self.look_base = self.facing
        self.moving = False
        self.cone_cache = None
        self.cone_t = 0.0
        self.events = []
        self.jump_t = 0.0
        self.jump_len = 0.5
        self.launch = None
        self.zap_t = 0.0
        self.slow_t = 0.0
        self.gone = False
        self.fury_t = 0.0          # after a puppy lands on it: furious, sees 3x farther
        self.base_view = None
        self.home = cell
        if self.personality == "lazy" and rng.random() < 0.7:
            self._sleep()
        if self.personality == "guard":
            self.state = "sit"
            self.timer = rng.uniform(2, 4)
            self.look_base = self.facing

    # -- helpers -------------------------------------------------------
    def _sleep(self):
        self.state = "sleep"
        self.timer = self.rng.uniform(21, 42) * getattr(self, "sleep_mult", 1.0)
        self.path = []

    def cell(self):
        return cell_of(self.x, self.y)

    def dist_to(self, p):
        return wdist(self.x, self.y, p.x, p.y)

    def angle_to(self, p):
        return math.atan2(wd(self.y, p.y), wd(self.x, p.x))

    def can_see(self, p, level):
        if self.state in ("sleep", "stunned") or self.zap_t > 0:
            return False
        d = self.dist_to(p)
        if d < 0.75:
            return True                 # smells / hears you up close
        if d > self.view:
            return False
        if p.hidden and d > 1.0:
            return False
        ang = self.angle_to(p)
        if abs(ang_diff(ang, self.facing)) > self.fov:
            return False
        return level.line_of_sight(self.x, self.y, p.x, p.y)

    def _walk(self, dt, speed):
        if not self.path:
            self.moving = False
            return True
        tx, ty = self.path[0][0] + 0.5, self.path[0][1] + 0.5
        dx, dy = wd(self.x, tx), wd(self.y, ty)
        d = math.hypot(dx, dy)
        if self.slow_t > 0:
            speed *= 0.5
        step = speed * dt
        # crossing into the next cell: fences are jumped (usually) or zap; gates slow
        here = self.cell()
        nxt = self.path[0]
        if nxt != here and d - step < 0.5 <= d:
            kind = self.level_ref.edge_between(here, nxt)
            if kind == "gate":
                self.slow_t = 0.5
            elif kind == "fence" and self.jump_t <= 0:
                skill = 0.93 if self.state == "chase" else 0.8
                if self.rng.random() < skill:
                    self.jump_t = 0.5
                    self.events.append("jump")
                else:
                    self.zap_t = 1.3
                    self.path = []
                    self.events.append("zap")
                    return True
        if d > 1e-6:
            self.facing += ang_diff(math.atan2(dy, dx), self.facing) * min(1.0, 10 * dt)
        if d <= step:
            self.x, self.y = tx % N, ty % N
            self.path.pop(0)
        else:
            self.x = (self.x + dx / d * step) % N
            self.y = (self.y + dy / d * step) % N
        self.moving = True
        if self.cell() in self.level_ref.trough_set and self.jump_t <= 0:
            self.gone = True
            self.events.append("trough")
        return not self.path

    def _pick_patrol(self, level):
        here = self.cell()
        center, rad = (self.home, 2) if self.personality == "guard" else (here, 5)
        for _ in range(12):
            dx, dy = self.rng.randint(-rad, rad), self.rng.randint(-rad, rad)
            if abs(dx) + abs(dy) > rad or (dx == 0 and dy == 0 and center == here):
                continue
            c = ((center[0] + dx) % N, (center[1] + dy) % N)
            if c in level.walkable and c != here:
                self.path = find_path(self.blk(level), here, c, max_nodes=300) or []
                return

    def startle(self):
        """Puppy just got caught: everybody backs off for a moment."""
        self.state = "patrol"
        self.awareness = 0.0
        self.ignore = 2.6
        self.path = []

    def stun(self):
        self.state = "stunned"
        self.timer = 2.2
        self.awareness = 0.0
        self.path = []

    def hear_bark(self, p):
        if self.state in ("stunned",):
            return
        if self.state == "sleep":
            self.state = "patrol"
            self.timer = 0.0
        self.facing = self.angle_to(p)
        self.awareness = max(self.awareness, 0.65)
        self.events.append("hear")

    # -- main update ---------------------------------------------------
    @property
    def z(self):
        if self.jump_t <= 0:
            return 0.0
        return math.sin(math.pi * (1 - self.jump_t / self.jump_len)) * (0.45 if not self.launch else 1.0)

    def hiss_at(self, other):
        """Cats can't stand each other: arch, puff the tail, hiss, then stalk off."""
        self.state = "hiss"
        self.timer = 1.6
        self.path = []
        self.hiss_from = (other.x, other.y)
        self.facing = math.atan2(wd(self.y, other.y), wd(self.x, other.x))
        self.hiss_cd = 8.0
        self.events.append("hiss")

    def _walk_away(self, level):
        ox, oy = self.hiss_from
        dx, dy = wd(ox, self.x), wd(oy, self.y)
        d = math.hypot(dx, dy) or 1.0
        here = self.cell()
        for dist in (5, 4, 3, 2):
            c = (int(math.floor(self.x + dx / d * dist)) % N, int(math.floor(self.y + dy / d * dist)) % N)
            if c in level.walkable and c not in level.trough_set:
                self.path = find_path(self.blk(level), here, c, max_nodes=300) or []
                if self.path:
                    return

    def wake_groggy(self, p):
        """Bumped awake: sleepy head-shake for a second, then the chase is on."""
        self.state = "groggy"
        self.timer = 1.0
        self.path = []
        self.facing = self.angle_to(p)
        self.events.append("groggy")

    def trampled(self, p):
        """The puppy bounced off this cat's back: it leaps up furious."""
        self.state = "pounce"
        self.timer = 0.3
        self.path = []
        self.fury_t = 6.3
        self.awareness = 1.0
        self.events.append("trampled")

    def wary(self):
        """Cats notice the pig-trough danger only about 60% of the time."""
        return self.rng.random() < 0.6

    def blk(self, level):
        return level.blocked_wise if self.rng.random() < 0.6 else level.blocked

    def bounce_off_pig(self):
        self.jump_len = self.jump_t = 1.5
        sp = self.run_speed
        self.launch = (math.cos(self.facing) * sp, math.sin(self.facing) * sp)
        self.path = []
        self.events.append("boing")

    def update(self, dt, level, p):
        self.anim_t += dt
        self.level_ref = level
        if self.gone:
            return
        if self.launch:
            self.jump_t -= dt
            vx, vy = self.launch
            self.x, self.y = (self.x + vx * dt) % N, (self.y + vy * dt) % N   # sails over obstacles
            self.anim_t += dt
            if self.jump_t <= 0 and self.cell() in level.blocked:
                self.jump_len = self.jump_t = 0.6        # can't land here: bounce on
                return
            if self.jump_t <= 0:
                self.launch = None
                self.jump_t = 0.0
                self.jump_len = 0.5
                if self.cell() in level.trough_set:
                    self.gone = True
                    self.events.append("trough")
            return
        self.jump_t = max(0.0, self.jump_t - dt)
        self.slow_t = max(0.0, self.slow_t - dt)
        if self.zap_t > 0:
            self.zap_t -= dt
            self.moving = False
            if self.zap_t <= 0:
                self.state = "patrol"
                self.awareness = 0.0
            return
        if self.base_view is None:
            self.base_view = self.view
        self.fury_t = max(0.0, self.fury_t - dt)
        # big cats grow more interested the bigger the puppy gets: they look farther
        big_focus = 1.0 + 0.6 * (p.size - 1.0) if self.size >= 1.4 else 1.0
        self.view = self.base_view * (3.0 if self.fury_t > 0 else 1.0) * big_focus
        # small cats are scared of a puppy more than twice their size: they bolt
        if (p.size > 2.0 * self.size and self.state not in ("sleep", "stunned", "flee", "hiss")
                and self.zap_t <= 0 and not self.launch and self.dist_to(p) < 6.0):
            self.state = "flee"
            self.timer = 2.5
            self.awareness = 0.0
            self.hiss_from = (p.x, p.y)
            self._walk_away(level)
            self.events.append("flee")
        if self.state == "flee":
            self.timer -= dt
            self.repath -= dt
            if self.repath <= 0 or not self.path:
                self.repath = 0.6
                self.hiss_from = (p.x, p.y)
                self._walk_away(level)
            self._walk(dt, self.run_speed * 1.15)
            if self.timer <= 0 and (self.dist_to(p) > 6.0 or p.size <= 2.0 * self.size):
                self.state = "patrol"
                self.timer = 1.0
            return
        self.ignore = max(0.0, self.ignore - dt)
        self.hiss_cd = max(0.0, self.hiss_cd - dt)
        if self.state == "hiss":
            self.moving = False
            self.timer -= dt
            if self.timer <= 0:
                self.state = "patrol"
                self.timer = 2.0
                self._walk_away(level)
            return
        if self.state in ("groggy", "pounce"):
            self.moving = False
            self.timer -= dt
            if self.state == "groggy":
                self.facing += math.sin(self.anim_t * 25) * 0.15   # shaking its head
            if self.timer <= 0:
                self.state = "chase"
                self.ignore = 0.0
                self.last_seen = (p.x, p.y)
                self.lost_t = 0.0
                self.facing = self.angle_to(p)
                self.events.append("alert")
            return
        sees = p.invuln <= 0 and self.ignore <= 0 and self.can_see(p, level)
        st = self.state

        if st == "sleep":
            self.moving = False
            self.timer -= dt
            d = self.dist_to(p)
            if (d < 1.1 and p.speed > 1.0) or d < 0.6:
                self.awareness += dt * 1.2
            if d < 0.5 and p.z < 0.15:
                self.wake_groggy(p)
            elif self.awareness >= 0.5:
                self.wake_groggy(p)
            elif self.timer <= 0:
                self.state = "patrol"
                self.timer = 0
            return

        if st == "stunned":
            self.moving = False
            self.timer -= dt
            if self.timer <= 0:
                self.state = "patrol"
                self.ignore = 0.8
            return

        if st in ("patrol", "sit", "search"):
            if sees:
                d = self.dist_to(p)
                rate = 4.0 if d < 1.6 else 2.2 + (self.view - d) * 0.45
                if self.size >= 1.4:
                    rate *= 1.0 + (p.size - 1.0) * self.size      # a big puppy is a big deal to a big cat
                if p.hidden:
                    rate *= 0.5
                self.awareness = min(1.0, self.awareness + rate * dt)
                # turn toward the suspicious puppy
                self.facing += ang_diff(self.angle_to(p), self.facing) * min(1, 3 * dt)
                self.path = [] if self.awareness > 0.35 else self.path
                if self.awareness >= 1.0:
                    self.state = "alert"
                    self.timer = 0.45
                    self.path = []
                    self.events.append("alert")
                    return
            else:
                self.awareness = max(0.0, self.awareness - dt * 0.35)

        if st == "patrol":
            if self.awareness > 0.35:
                self.moving = False
                return
            if not self.path:
                self.timer -= dt
                self.moving = False
                if self.timer <= 0:
                    r = self.rng.random()
                    sit_p = 0.75 if self.personality == "guard" else 0.45
                    if self.personality == "lazy" and r < 0.3:
                        self._sleep()
                    elif r < sit_p:
                        self.state = "sit"
                        self.timer = self.rng.uniform(1.5, 3.5) * (1.6 if self.personality == "guard" else 1)
                        self.look_base = self.facing
                    else:
                        self._pick_patrol(level)
                        self.timer = self.rng.uniform(0.3, 1.2)
            else:
                self._walk(dt, self.walk_speed)
        elif st == "sit":
            self.moving = False
            self.timer -= dt
            self.facing = self.look_base + math.sin(self.anim_t * 1.3) * 0.9
            if self.timer <= 0:
                self.state = "patrol"
                self.timer = 0
        elif st == "alert":
            self.moving = False
            self.timer -= dt
            self.facing += ang_diff(self.angle_to(p), self.facing) * min(1, 8 * dt)
            if self.timer <= 0:
                self.state = "chase"
                self.repath = 0
                self.lost_t = 0
                self.last_seen = (p.x, p.y)
        elif st == "chase":
            if p.invuln > 0:
                self.startle()
                return
            if sees:
                self.lost_t = 0.0
                self.last_seen = (p.x, p.y)
            else:
                self.lost_t += dt
                if self.lost_t > 3.2:
                    self.state = "search"
                    self.awareness = 0.6
                    self.path = find_path(self.blk(level), self.cell(), cell_of(*self.last_seen),
                                          max_nodes=600) or []
                    self.timer = 2.6
                    self.events.append("lost")
                    return
            self.repath -= dt
            if self.repath <= 0:
                self.repath = 0.28
                tgt = cell_of(*self.last_seen)
                self.path = find_path(self.blk(level), self.cell(), tgt, max_nodes=600) or []
            if self.path:
                self._walk(dt, self.run_speed)
            else:
                # same cell: pounce straight at the puppy
                dx, dy = wd(self.x, p.x), wd(self.y, p.y)
                d = math.hypot(dx, dy)
                if d > 1e-3:
                    step = min(d, self.run_speed * dt)
                    nx, ny = self.x + dx / d * step, self.y + dy / d * step
                    if not level.is_blocked_pt(nx, ny):
                        self.x, self.y = nx % N, ny % N
                    self.facing = math.atan2(dy, dx)
                self.moving = True
        elif st == "search":
            if self.path:
                self._walk(dt, self.walk_speed * 1.4)
            else:
                self.moving = False
                self.timer -= dt
                self.facing += dt * 2.2
                if self.timer <= 0:
                    self.state = "patrol"
                    self.awareness = 0.0

    def touches(self, p):
        return (not self.gone and not self.launch and self.state not in ("stunned", "sleep", "groggy", "pounce", "hiss", "flee") and self.zap_t <= 0 and p.z < 0.25
                and self.dist_to(p) < 0.42 * math.sqrt(self.size))

    # -- presentation --------------------------------------------------
    def sprite_key(self):
        d = dir_index(self.facing)
        st = self.state
        if self.zap_t > 0:
            return "stunned", 0, d
        if self.launch:
            return "run", int(self.anim_t * 10) % 6, d
        if self.jump_t > 0:
            return "run", 1, d
        if st == "sleep":
            return "sleep", int(self.anim_t * 0.8) % 2, d
        if st == "groggy":
            return "sit", (1, 3)[int(self.anim_t * 6) % 2], d
        if st == "hiss":
            return "alert", int(self.anim_t * 9) % 2, d          # arched, tail lashing
        if st == "pounce":
            return "alert", int(self.anim_t * 8) % 2, d
        if st == "stunned":
            return "stunned", int(self.anim_t * 3) % 2, d
        if st == "alert":
            return "alert", int(self.anim_t * 8) % 2, d
        if st in ("chase", "flee") and self.moving:
            return "run", int(self.anim_t * 11) % 6, d
        if self.moving:
            return "walk", int(self.anim_t * 7 * self.walk_speed) % 8, d
        return "sit", int(self.anim_t * 1.2) % 4, d

    def cone(self, level, rays=13):
        """Vision cone polygon in world coords (recomputed a few times a second)."""
        if self.state in ("sleep", "stunned", "groggy", "pounce", "hiss", "flee") or self.zap_t > 0:
            return None
        self.cone_t -= 1
        if self.cone_cache is not None and self.cone_t > 0:
            return self.cone_cache
        self.cone_t = 6                    # rays are re-cast every 6th frame
        pts = [(0.0, 0.0)]                 # offsets relative to the cat
        for i in range(rays):
            a = self.facing - self.fov + 2 * self.fov * i / (rays - 1)
            L = level.ray_len(self.x, self.y, a, self.view)
            pts.append((math.cos(a) * L, math.sin(a) * L))
        self.cone_cache = pts
        return pts



class Pig:
    """A true NPC: sleeps, eats at a trough, then waddles over to see what the fuss is about."""
    RADIUS = 0.34

    def __init__(self, cell, rng):
        self.x, self.y = cell[0] + 0.5, cell[1] + 0.5
        self.rng = rng
        self.facing = rng.uniform(0, math.tau)
        self.anim_t = rng.uniform(0, 5)
        self.path = []
        self.repath = 0.0
        self.moving = False
        self.events = []
        self.trough = None
        self.state = "sleep"
        self.timer = rng.uniform(2, 30)   # staggered: some wake soon, some later
        self.zap_t = 0.0
        self.zap_back = None

    def cell(self):
        return cell_of(self.x, self.y)

    def dist_to(self, o):
        return wdist(self.x, self.y, o.x, o.y)

    def sleep(self):
        self.state = "sleep"
        self.timer = self.rng.uniform(10, 30)
        self.path = []

    def wake(self):
        self.state = "to_trough"
        self.trough = None
        self.path = []

    def update(self, dt, level, puppy, active):
        self.anim_t += dt
        if self.zap_t > 0:
            self.zap_t -= dt
            self.moving = False
            if self.zap_t <= 0:
                # back off one cell from the fence, facing away, and sleep it off
                cell, ang = self.zap_back
                if cell not in level.blocked:
                    self.x, self.y = cell[0] + 0.5, cell[1] + 0.5
                self.facing = ang
                self.sleep()
            return
        self.timer -= dt
        st = self.state
        if st == "sleep":
            self.moving = False
            if self.timer <= 0:
                self.wake()
            return
        if not active:              # off-screen: just let the clock run
            if st == "eat" and self.timer <= 0:
                self.state, self.timer = "curious", self.rng.uniform(10, 30)
            elif st == "curious" and self.timer <= 0:
                self.sleep()
            return
        if st == "to_trough":
            if self.trough is None:
                here = self.cell()
                tr = min(level.troughs, key=lambda t: wdist(here[0], here[1], t[0], t[1]))
                spots = [c for c in world.neighbors4(*tr) if c not in level.blocked_wise]
                if not spots:
                    self.sleep()
                    return
                goal = self.rng.choice(spots)
                self.trough, self.goal = tr, goal
                self.path = find_path(level.blocked_wise, here, goal, max_nodes=2500) or []
                if not self.path and here != goal:
                    self.sleep()
                    return
            if self._walk(dt, 1.1, level) and self.zap_t <= 0:
                self.state, self.timer = "eat", self.rng.uniform(6, 12)
                self.facing = math.atan2(wd(self.y, self.trough[1] + 0.5), wd(self.x, self.trough[0] + 0.5))
        elif st == "eat":
            self.moving = False
            if self.timer <= 0:
                self.state, self.timer = "curious", self.rng.uniform(10, 30)
        elif st == "curious":
            self.repath -= dt
            if self.repath <= 0 or not self.path:
                self.repath = 1.2
                tgt = cell_of(puppy.x, puppy.y)
                self.path = find_path(level.blocked_wise, self.cell(), tgt, max_nodes=800) or []
                if len(self.path) > 2:
                    self.path = self.path[:-2]   # stop just short of the action
                else:
                    self.path = []
            self._walk(dt, 2.0, level)
            if self.timer <= 0:
                self.sleep()      # flops down right where it is

    def _walk(self, dt, speed, level):
        if self.path and self.path[0] == self.cell():
            self.path.pop(0)
        if not self.path:
            self.moving = False
            return True
        tx, ty = self.path[0][0] + 0.5, self.path[0][1] + 0.5
        dx, dy = wd(self.x, tx), wd(self.y, ty)
        d = math.hypot(dx, dy)
        step = speed * dt
        here, nxt = self.cell(), self.path[0]
        if nxt != here and d - step < 0.5 <= d and level.edge_between(here, nxt) == "fence":
            # pigs don't jump: walking into the wire zaps them
            back = ((2 * here[0] - nxt[0]) % N, (2 * here[1] - nxt[1]) % N)
            self.zap_back = (back, math.atan2(-dy, -dx))
            self.zap_t = 1.3
            self.path = []
            self.events.append("zap")
            return True
        if d > 1e-6:
            self.facing += ang_diff(math.atan2(dy, dx), self.facing) * min(1.0, 6 * dt)
        if d <= step:
            self.x, self.y = tx % N, ty % N
            self.path.pop(0)
        else:
            self.x = (self.x + dx / d * step) % N
            self.y = (self.y + dy / d * step) % N
        self.moving = True
        return not self.path

    def sprite_key(self):
        d = dir_index(self.facing)
        if self.state == "sleep":
            return "sleep", int(self.anim_t * 1.2) % 2, d
        if self.state == "eat":
            return "eat", int(self.anim_t * 6) % 4, d
        if self.moving:
            return "walk", int(self.anim_t * (8 if self.state == "curious" else 6)) % 6, d
        return "stand", int(self.anim_t * 1.5) % 2, d


class Flock:
    """A loose band of sheep sharing a slowly wandering heading."""

    def __init__(self, members, rng):
        self.members = members
        self.rng = rng
        self.heading = rng.uniform(0, TAU)
        self.turn = 0.0
        self.panic_t = 0.0
        for s in members:
            s.flock = self
        self.cx, self.cy = self.centroid()

    def centroid(self):
        ax, ay = self.members[0].x, self.members[0].y
        sx = sum(wd(ax, s.x) for s in self.members) / len(self.members)
        sy = sum(wd(ay, s.y) for s in self.members) / len(self.members)
        return (ax + sx) % N, (ay + sy) % N

    def update(self, dt, level):
        # heading drifts slowly (a smoothed random walk)
        self.turn += self.rng.uniform(-1, 1) * dt * 0.6
        self.turn *= 0.98
        self.heading += self.turn * dt
        self.panic_t = max(0.0, self.panic_t - dt)
        cx, cy = self.cx, self.cy = self.centroid()
        for s in self.members:
            s.update(dt, level, self, cx, cy)


class Sheep:
    """Never sleeps; ambles with its flock, keeping a little personal space."""
    RADIUS = 0.36

    def __init__(self, x, y, rng):
        self.x, self.y = x, y
        self.rng = rng
        self.flock = None
        self.facing = rng.uniform(0, TAU)
        self.anim_t = rng.uniform(0, 5)
        self.vx = self.vy = 0.0
        self.graze_t = rng.uniform(0, 4)
        self.next_graze = rng.uniform(3, 12)
        self.boing_t = 0.0
        self.moving = False

    def dist_to(self, o):
        return wdist(self.x, self.y, o.x, o.y)

    @property
    def z(self):
        if self.boing_t <= 0:
            return 0.0
        return math.sin(math.pi * self.boing_t / 0.6) * 0.35

    def boing(self):
        self.boing_t = 0.6

    def update(self, dt, level, flock, cx, cy):
        self.anim_t += dt
        self.boing_t = max(0.0, self.boing_t - dt)
        panic = flock.panic_t > 0
        if self.graze_t > 0 and not panic:
            self.graze_t -= dt
            self.moving = False
            self.vx *= 0.9
            self.vy *= 0.9
            return
        self.next_graze -= dt
        if self.next_graze <= 0:
            self.next_graze = self.rng.uniform(4, 14)
            self.graze_t = self.rng.uniform(1.5, 5)
        speed = 0.35 if not panic else 2.2
        h = flock.heading + (self.rng.uniform(-1.2, 1.2) if panic else 0.0)
        tx, ty = math.cos(h) * speed, math.sin(h) * speed
        # cohesion: drift back toward the flock when straying
        dx, dy = wd(self.x, cx), wd(self.y, cy)
        d = math.hypot(dx, dy)
        if d > 2.0 and not panic:
            tx += dx / d * 0.35 * min(1.0, (d - 2.0))
            ty += dy / d * 0.35 * min(1.0, (d - 2.0))
        # separation: not too close to the others
        for o in flock.members:
            if o is self:
                continue
            ox, oy = wd(o.x, self.x), wd(o.y, self.y)
            od = math.hypot(ox, oy)
            if 0 < od < 1.1:
                tx += ox / od * (1.1 - od) * 0.9
                ty += oy / od * (1.1 - od) * 0.9
        k = min(1.0, dt * 2.0)
        self.vx += (tx - self.vx) * k
        self.vy += (ty - self.vy) * k
        nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
        here, nxt = cell_of(self.x, self.y), cell_of(nx, ny)
        if nxt != here and (nxt in level.blocked_wise or level.edge_between(here, nxt) == "fence"):
            # bumped into something: the whole flock wanders off another way
            flock.heading += self.rng.choice((-1, 1)) * self.rng.uniform(0.8, 1.6)
            self.vx = self.vy = 0.0
            self.moving = False
            return
        self.x, self.y = nx % N, ny % N
        sp = math.hypot(self.vx, self.vy)
        self.moving = sp > 0.08
        if self.moving:
            self.facing += ang_diff(math.atan2(self.vy, self.vx), self.facing) * min(1.0, dt * 3)

    def sprite_key(self):
        d = dir_index(self.facing)
        if self.boing_t > 0:
            return "boing", int((0.6 - self.boing_t) / 0.6 * 4) % 4, d
        if self.graze_t > 0 and not (self.flock and self.flock.panic_t > 0):
            return "graze", int(self.anim_t * 4) % 4, d
        if self.moving:
            sp = math.hypot(self.vx, self.vy)
            return "walk", int(self.anim_t * (5 + sp * 6)) % 6, d
        return "stand", int(self.anim_t * 1.5) % 2, d
