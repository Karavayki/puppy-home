"""Game state machine, camera, drawing and HUD.

Coordinates: world positions wrap on an N x N torus. Everything is drawn at its
periodic copy nearest to the puppy, in an unwrapped screen space that follows the
puppy's unwrapped position (puppy.ux/uy), so the garden feels endless.
Only cats near the view think; only things near the view are drawn.
"""
import json
import math
import os
import random

import pygame
import pygame.gfxdraw

from . import actors, fx, gfx, world
from .autopilot import Autopilot
from .ground import Ground
from .config import PHASES
from .world import N, SUP_H, SUP_W, TH, TW, to_screen, wd, wdist

SW, SH = 1024, 640
ACTIVE_R = 12.0          # cats farther than this (tiles, wrapped) are frozen
# cells whose props can overlap a sprite standing at (0, 0) and be in front of it
FRONT_CELLS = [(dc, dr) for dc in range(-1, 4) for dr in range(-1, 4) if dc + dr >= 0 and abs(dc - dr) <= 3]
SAVE = os.path.join(os.path.expanduser("~"), ".local", "share", "puppy-home", "save.json")

KEY_UP = (pygame.K_UP, pygame.K_w)
KEY_DOWN = (pygame.K_DOWN, pygame.K_s)
KEY_LEFT = (pygame.K_LEFT, pygame.K_a)
KEY_RIGHT = (pygame.K_RIGHT, pygame.K_d)
CONFIRM = (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)


def held_any(keys, group):
    return any(keys[k] for k in group)


def load_best():
    try:
        with open(SAVE) as fh:
            return int(json.load(fh).get("best", 0))
    except Exception:
        return 0


def save_best(v):
    try:
        os.makedirs(os.path.dirname(SAVE), exist_ok=True)
        with open(SAVE, "w") as fh:
            json.dump({"best": v}, fh)
    except OSError:
        pass


class Game:
    def __init__(self, screen, bank, seed=None):
        self.screen = screen
        self.bank = bank
        self.rng = random.Random(seed)
        self.text = gfx.Text()
        self.fx = fx.FX(self.text)
        self.t = 0.0
        self.best = load_best()
        self.debug = False
        self.autoplay = False          # bot drives during play (testing / demo)
        self.log = []
        self.perf = [0.0, 0.0, 0.0]
        self.shadow_raw = gfx.soft_ellipse(64, 32, alpha=120)
        self.shadow = gfx.rle(self.shadow_raw.copy())
        self.shadow_small = gfx.rle(gfx.soft_ellipse(40, 20, alpha=110))
        self.heart_full = gfx.heart(26)
        self.heart_empty = gfx.heart(26, (70, 60, 80), shine=False)
        self.star_big = gfx.star(54)
        self.star_dim = gfx.star(54, (80, 74, 96))
        self.paw = gfx.paw_icon(22)
        self.bubble_alert = gfx.rle(gfx.bubble("!", self.text.f(22), (226, 50, 60)))
        self.bubble_q = gfx.rle(gfx.bubble("?", self.text.f(20), (80, 110, 200)))
        self.icon = {"sun": gfx.sun_icon(30), "sunset": gfx.sun_icon(30, True), "moon": gfx.moon_icon(30)}
        self.grass_frames = self._make_grass_frames()
        self.eye_glow = {}
        self.scaled = {}
        self.flash = 0.0
        self.big_puppy = None
        self.state = "title"
        self.demo_pilot = Autopilot(skill=1.0)
        self.pilot = Autopilot(skill=1.0)
        self.score = 0
        self.lives = 3
        self.level_num = 1
        self.start_level(1, demo=True)

    # ------------------------------------------------------------------
    # setup
    # ------------------------------------------------------------------
    def _make_grass_frames(self):
        frames = []
        rng = random.Random(5)
        blades = [(rng.uniform(-38, 38), rng.uniform(-14, 14), rng.uniform(18, 30), rng.uniform(-0.3, 0.3),
                   rng.choice([(74, 140, 52), (96, 164, 62), (120, 182, 70), (64, 124, 50)])) for _ in range(46)]
        blades = [b for b in blades if abs(b[0]) / 40 + abs(b[1]) / 17 < 1.0]
        blades.sort(key=lambda b: b[1])
        for f in range(4):
            sway = math.sin(f / 4 * math.tau) * 0.22
            s = pygame.Surface((100, 70), pygame.SRCALPHA)
            for bx, by, h, lean, col in blades:
                x0, y0 = 50 + bx, 56 + by
                a = lean + sway
                tip = (x0 + math.sin(a) * h, y0 - math.cos(a) * h)
                mid = (x0 + math.sin(a) * h * 0.5 + 1.5, y0 - math.cos(a) * h * 0.5)
                pygame.draw.polygon(s, tuple(max(0, c - 30) for c in col), [(x0 - 2.5, y0), (x0 + 2.5, y0), mid])
                pygame.draw.polygon(s, col, [(x0 - 2, y0), (x0 + 2, y0), tip])
            frames.append(s)
        return frames

    def start_level(self, num, demo=False):
        self.level_num = num
        self.phase = PHASES[(num - 1) % len(PHASES)]
        self.level = world.Level(num, self.phase, self.rng)
        self.bank.set_grade(self.phase["grade"])
        self.grass_graded = [gfx.rle(self._grade_surface(f).copy()) for f in self.grass_frames]
        self._fspr = None
        self._vis_key = None
        if getattr(self, "ground", None) is not None:
            self.ground.close()
        self.ground = Ground(self.level, self.bank, self.shadow_raw)
        self.house_spr = {k: self.bank.prop("house", k) for k in (0, 1)}
        sx, sy = self.level.start[0] + 0.5, self.level.start[1] + 0.5
        self.puppy = actors.Puppy(sx, sy)
        self.puppy.invuln = 1.2
        self.cats = []
        n_hunters = 0 if num < 3 else (1 if num < 6 else 2)
        coats = list(range(5))
        for i, cell in enumerate(self.level.cat_spawns):
            pers = None
            if i < n_hunters:
                pers = "hunter"
            elif cell == self.level.guard:
                pers = "guard"
            cat = actors.Cat(cell, num, coats[self.rng.randrange(5)], self.rng, personality=pers)
            if pers == "hunter":
                cat.coat, cat.name = 5, "cat5"
            self.cats.append(cat)
        self._build_index()
        self.near_t = 0.0
        self.near_cats, self.near_pigs, self.near_bones = [], [], []
        self.pigs = [actors.Pig(c, self.rng) for c in self.level.pig_spawns]
        self.active_pigs = []
        self.sheep_combo = 0
        self.feud_t = 0.0
        self.flocks = []
        self.sheep = []
        for center, cells in self.level.flocks:
            members = [actors.Sheep(c + self.rng.uniform(0.3, 0.7), r + self.rng.uniform(0.3, 0.7), self.rng)
                       for c, r in cells]
            self.flocks.append(actors.Flock(members, self.rng))
            self.sheep.extend(members)
        self.active_sheep = []
        self.death_msg = "Caught by the cats!"
        self.arrow_t = 0.0        # home arrow shows only briefly: after a bone, or now and then
        self.bones = [dict(cell=c, x=c[0] + 0.5, y=c[1] + 0.5, ph=self.rng.uniform(0, 6)) for c in self.level.bones]
        self.bones_total = len(self.bones)
        self.bones_got = 0
        self.hits = 0
        self.level_time = 0.0
        self.lighting = fx.Lighting((SW, SH), self.phase)
        self.fx.p.clear()
        px, py = to_screen(self.puppy.ux, self.puppy.uy)
        self.cam = [px - SW / 2, py - SH / 2]
        self.ground.prewarm((int(self.cam[0]), int(self.cam[1])), (SW, SH))
        self.shake = 0.0
        self.hitstop = 0.0
        self.state_t = 0.0
        self.iris = 0.0 if not demo else 1.0
        self.banner_t = 0.0
        self.home_t = 0.0
        self.minimap = self._bake_minimap()
        self.demo = demo
        self.smoke_t = 0.0
        self.ambient_t = 0.0
        self.results = None
        self.active = []
        for _ in range(14 if self.phase["light"] else 6):
            self._spawn_ambient(initial=True)

    def _grade_surface(self, s):
        g = self.phase["grade"]
        if all(abs(v - 1) < 0.02 for v in g):
            return s
        c = s.copy()
        c.fill(tuple(min(255, int(255 * v)) for v in g) + (255,), special_flags=pygame.BLEND_RGBA_MULT)
        return c

    def _bake_minimap(self):
        s = 1.7 * 42 / N
        w, h = int(N * s * 2 + 10), int(N * s + 10)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)

        def mp(x, y):
            return (w / 2 + (x - y) * s, 5 + (x + y) * s / 2)
        pygame.draw.polygon(surf, (24, 20, 36, 190), [mp(-1.5, -1.5), mp(N + 1.5, -1.5), mp(N + 1.5, N + 1.5), mp(-1.5, N + 1.5)])
        pygame.draw.polygon(surf, (88, 140, 80, 150), [mp(0, 0), mp(N, 0), mp(N, N), mp(0, N)])
        for (c, r) in self.level.blocked:
            if (c, r) in self.level.house_cells:
                continue
            col = (80, 140, 210, 200) if (c, r) in self.level.pond else (40, 80, 46, 150)
            pygame.draw.polygon(surf, col, [mp(c, r), mp(c + 1, r), mp(c + 1, r + 1), mp(c, r + 1)])
        for kind, x, y in self.level.fences:
            x1, y1 = (x, y + 1) if kind == "v" else (x + 1, y)
            pygame.draw.line(surf, (150, 210, 255, 220), mp(x, y), mp(x1, y1), 1)
        for (c, r) in self.level.troughs:
            tx, ty = mp(c + 0.5, r + 0.5)
            pygame.draw.circle(surf, (190, 130, 70), (int(tx), int(ty)), 3)
        hx, hy = mp(*self.level.house_pos)
        pygame.draw.circle(surf, (255, 255, 255), (int(hx), int(hy)), 5)
        pygame.draw.circle(surf, (235, 80, 70), (int(hx), int(hy)), 4)
        self.mm_origin = mp
        return gfx.rle(surf)

    def new_game(self):
        self.score = 0
        self.lives = 3
        self.start_level(1)
        self.state = "intro"
        self.state_t = 0.0
        self.log.append((self.t, "new_game"))

    # ------------------------------------------------------------------
    # coordinate helpers
    # ------------------------------------------------------------------
    def img(self, x, y):
        """Unwrapped world coords of the copy of (x, y) nearest the puppy."""
        p = self.puppy
        return p.ux + wd(p.x, x), p.uy + wd(p.y, y)

    def scr(self, x, y, z=0.0):
        """Screen-space (unwrapped) position of world point (x, y)."""
        ix, iy = self.img(x, y)
        return to_screen(ix, iy, z)

    def on_screen(self, sx, sy, cam, margin=120):
        return -margin < sx - cam[0] < SW + margin and -margin < sy - cam[1] < SH + margin

    # ------------------------------------------------------------------
    # update
    # ------------------------------------------------------------------
    def bones_left(self):
        return len(self.bones)

    def handle_event(self, e):
        if e.type != pygame.KEYDOWN:
            return
        k = e.key
        if k == pygame.K_F3:
            self.debug = not self.debug
            return
        st = self.state
        if st == "title" and k in CONFIRM:
            self.new_game()
        elif st == "play":
            if k == pygame.K_SPACE and not self.autoplay:
                self.do_bark()
            elif k in (pygame.K_LSHIFT, pygame.K_RSHIFT, pygame.K_x, pygame.K_j) and not self.autoplay:
                self.puppy.try_jump()
            elif k in (pygame.K_p, pygame.K_ESCAPE):
                self.state = "paused"
        elif st == "paused":
            if k in (pygame.K_p, pygame.K_ESCAPE, pygame.K_RETURN):
                self.state = "play"
            elif k == pygame.K_q:
                self.state = "title"
                self.start_level(1, demo=True)
        elif st == "results" and k in CONFIRM and self.state_t > 1.2:
            self.start_level(self.level_num + 1)
            self.state = "intro"
            self.state_t = 0.0
        elif st == "gameover" and k in CONFIRM and self.state_t > 1.5:
            self.state = "title"
            self.start_level(1, demo=True)
        elif st == "intro" and k in CONFIRM and self.state_t > 0.4:
            self.state_t = max(self.state_t, 1.6)

    def do_bark(self):
        p = self.puppy
        if not p.try_bark():
            return
        sx, sy = to_screen(p.ux, p.uy, 0.45)
        self.fx.add("ring", sx, sy, life=0.5)
        self.shake = max(self.shake, 3)
        stunned = 0
        for cat in self.active:
            d = cat.dist_to(p)
            if d < 1.9 and cat.state != "stunned":
                cat.stun()
                stunned += 1
                cx, cy = self.scr(cat.x, cat.y, 0.5)
                self.fx.stars_burst(cx, cy)
            elif d < 4.2:
                cat.hear_bark(p)
        self.log.append((self.t, "bark", stunned))

    def move_vector(self, keys):
        x = y = 0.0
        if held_any(keys, KEY_UP):
            x -= 1; y -= 1
        if held_any(keys, KEY_DOWN):
            x += 1; y += 1
        if held_any(keys, KEY_LEFT):
            x -= 1; y += 1
        if held_any(keys, KEY_RIGHT):
            x += 1; y -= 1
        return x, y

    def update(self, dt, keys):
        self.t += dt
        self.state_t += dt
        st = self.state
        if st == "paused":
            return
        if st == "title":
            self._update_world(dt, None, demo=True)
            return
        if st == "intro":
            self.iris = min(1.0, self.state_t / 0.8)
            self._update_ambient(dt)
            self.fx.update(dt)
            self._update_camera(dt)
            if self.state_t > 1.9:
                self.state = "play"
                self.state_t = 0.0
                self.banner_t = 1.2
            return
        if st == "play":
            self.iris = min(1.0, self.iris + dt * 2)
            self.banner_t = max(0.0, self.banner_t - dt)
            self.level_time += dt
            self._update_world(dt, keys)
            return
        if st == "home":
            self.home_t += dt
            p = self.puppy
            if self.home_t > 0.9:
                dx = wd(p.x, self.level.door_pos[0])
                dy = wd(p.y, self.level.door_pos[1] - 0.55)
                k = min(1, dt * 3)
                p._shift(dx * k, dy * k)
                p.facing = math.atan2(-1, 0)
            if 1.8 < self.home_t < 1.9 and p.visible:
                p.visible = False
                hx, hy = self.scr(*self.level.door_pos, 0.6)
                self.fx.hearts(hx, hy, 10)
            p.anim_t += dt
            self.fx.update(dt)
            self._update_ambient(dt)
            self._update_camera(dt)
            if self.home_t > 2.6:
                self.iris = max(0.3, 1 - (self.home_t - 2.6) / 0.7)
            if self.home_t > 3.4:
                self.state = "results"
                self.state_t = 0.0
            return
        if st in ("results", "gameover"):
            self.fx.update(dt)
            self._update_camera(dt)
            self._update_ambient(dt)
            if st == "gameover":
                self._update_world(dt * 0.25, None, frozen=True)
            return

    def _update_world(self, dt, keys, demo=False, frozen=False):
        p = self.puppy
        self.fx.update(dt)
        self._update_ambient(dt)
        self._update_camera(dt)
        self.flash = max(0.0, self.flash - dt * 2.5)
        self.shake = max(0.0, self.shake - dt * 30)
        # only things near the view are simulated; the near lists are refreshed twice a second
        self.near_t -= dt
        if self.near_t <= 0:
            self.near_t = 0.5
            self.near_cats = [c for c in self.cats if c.dist_to(p) < ACTIVE_R + 8]
            self.near_pigs = [g for g in self.pigs if g.dist_to(p) < ACTIVE_R + 8]
            self.near_bones = [b for b in self.bones if wdist(b["x"], b["y"], p.x, p.y) < ACTIVE_R + 8]
        self.active = [c for c in self.near_cats if not c.gone and c.dist_to(p) < ACTIVE_R]
        if self.hitstop > 0:
            self.hitstop -= dt
            return
        if frozen:
            for cat in self.active:
                cat.anim_t += dt
            return
        if demo or self.autoplay:
            pilot = self.demo_pilot if demo else self.pilot
            move, bark = pilot.control(self, dt)
            if bark:
                self.do_bark()
            if getattr(pilot, "want_jump", False):
                p.try_jump()
        else:
            move = self.move_vector(keys)
        self.arrow_t = max(0.0, self.arrow_t - dt)
        if self.arrow_t <= 0 and self.rng.random() < dt / 30.0:
            self.arrow_t = 2.0
        p.update(dt, move, self.level)
        for ev in p.events:
            if ev == "zap":
                sx, sy = to_screen(p.ux, p.uy, 0.3)
                self.fx.zap(sx, sy)
                self.fx.text_pop(sx, sy - 40, "BZZT!", (150, 220, 255), 22)
                self.shake = max(self.shake, 7)
                self.flash_col = (140, 200, 255)
                self.flash = 0.6
                self.log.append((self.t, "zap"))
            elif ev == "jump":
                sx, sy = to_screen(p.ux, p.uy)
                self.fx.puff(sx, sy + 2, 3, 10)
            elif ev == "gate":
                sx, sy = to_screen(p.ux, p.uy)
                self.fx.puff(sx, sy, 1)
            elif ev in ("boing", "hop") and not p.chain and getattr(p, "chain_target", None) is None:
                sx, sy = to_screen(p.ux, p.uy, 0.3)
                self.fx.text_pop(sx, sy - 30, "BOING!", (255, 190, 220), 22)
                self.fx.puff(sx, sy + 10, 6, 16)
            elif ev == "trough" and not demo:
                self._splash(p.x, p.y)
                self._game_over("Splash! Into the pig trough!")
                return
            elif ev == "trough":
                p.invuln = 2.0
        p.events.clear()
        self._update_pigs(dt)
        self._update_sheep(dt)
        self._sheep_contacts(p)
        self._pig_contacts(p, True, demo)
        self._cat_landings(p)
        self._cat_feuds(dt)
        if self.state != "play" and not demo:
            return
        if p.speed > 1.2 and p.z == 0:
            p.step_t -= dt
            if p.step_t <= 0:
                p.step_t = 0.11
                sx, sy = to_screen(p.ux, p.uy)
                if p.hidden:
                    self.fx.rustle(sx, sy - 6)
                else:
                    self.fx.puff(sx - math.cos(p.facing) * 8, sy + 2)
        for b in self.near_bones[:]:
            if wdist(b["x"], b["y"], p.x, p.y) < 0.45:
                self.bones.remove(b)
                self.near_bones.remove(b)
                self.bones_got += 1
                gain = 100
                self.score += gain
                sx, sy = self.scr(b["x"], b["y"], 0.3)
                self.fx.sparkles(sx, sy, 14)
                self.fx.text_pop(sx, sy - 20, "+%d" % gain)
                self.log.append((self.t, "bone"))
                self.arrow_t = 3.0
                p.eat_bone()
                self.fx.text_pop(sx, sy - 70, "zoom!", (255, 220, 120), 18)
                if self.bones_got == 5:
                    self.fx.text_pop(sx, sy - 46, "5 bones!", (150, 240, 255), 24)
        for cat in self.active:
            cat.update(dt, self.level, p)
            for ev in cat.events:
                if ev == "alert":
                    self.log.append((self.t, "spotted"))
                elif ev == "hiss":
                    cx, cy = self.scr(cat.x, cat.y, 0.9 * cat.size)
                    self.fx.text_pop(cx, cy - 10, "HSSS!", (255, 150, 120), 16)
                elif ev == "groggy":
                    cx, cy = self.scr(cat.x, cat.y, 1.0)
                    self.fx.text_pop(cx, cy - 10, "?!", (255, 240, 160), 22)
                elif ev == "boing":
                    cx, cy = self.scr(cat.x, cat.y, 0.3)
                    self.fx.text_pop(cx, cy - 30, "boing", (255, 190, 220), 18)
                elif ev == "trough":
                    self._splash(cat.x, cat.y)
                    cx, cy = self.scr(cat.x, cat.y, 0.3)
                    self.fx.text_pop(cx, cy - 40, "SPLOSH!", (210, 190, 120), 22)
                    self.log.append((self.t, "cat_trough"))
                elif ev == "zap":
                    cx, cy = self.scr(cat.x, cat.y, 0.3)
                    self.fx.zap(cx, cy)
                    self.fx.text_pop(cx, cy - 40, "BZZT!", (150, 220, 255), 20)
                    self.log.append((self.t, "cat_zap"))
            cat.events.clear()
            if p.invuln <= 0 and cat.touches(p):
                if demo:
                    p.invuln = 2.0
                    for c in self.active:
                        c.startle()
                else:
                    self._caught(cat)
                    break
            if not cat.gone and not cat.launch:
                self._pig_contacts(cat, False, demo)
            if cat.state == "sleep" and self.rng.random() < dt * 0.9:
                cx, cy = self.scr(cat.x, cat.y, 0.45)
                self.fx.zzz(cx + 10, cy)
        if any(c.gone for c in self.active):
            self.cats = [c for c in self.cats if not c.gone]
        dx, dy = self.level.door_pos
        if wdist(p.x, p.y, dx, dy) < 0.5:
            if demo:
                self.start_level(self.rng.randint(1, 5), demo=True)
                return
            self._arrive_home()

    def _caught(self, cat):
        p = self.puppy
        self.lives -= 1
        self.hits += 1
        p.hurt_t = 0.7
        p.invuln = 2.6
        p.lose_boost()
        dx, dy = wd(cat.x, p.x), wd(cat.y, p.y)
        d = math.hypot(dx, dy) or 1
        p.vx, p.vy = dx / d * 4.5, dy / d * 4.5
        self.hitstop = 0.16
        self.shake = 12
        self.flash = 1.0
        self.flash_col = (255, 60, 60)
        sx, sy = to_screen(p.ux, p.uy, 0.5)
        self.fx.stars_burst(sx, sy, 8)
        for c in self.active:
            if c.state in ("chase", "alert") or c is cat:
                c.startle()
        cat.ignore = 3.5
        self.log.append((self.t, "caught", self.lives))
        if self.lives <= 0:
            self._game_over("Caught by the cats!")

    def _game_over(self, msg):
        self.death_msg = msg
        self.state = "gameover"
        self.state_t = 0.0
        self.puppy.hurt_t = 99
        self.log.append((self.t, "gameover", msg))
        if self.score > self.best:
            self.best = self.score
            save_best(self.best)

    def _splash(self, x, y):
        sx, sy = self.scr(x, y, 0.2)
        for _ in range(16):
            a = self.rng.uniform(0, math.tau)
            sp = self.rng.uniform(30, 120)
            self.fx.add("spark", sx, sy, math.cos(a) * sp, math.sin(a) * sp * 0.5 - 90,
                        life=self.rng.uniform(0.3, 0.7))
        self.fx.ripple_at(sx, sy)
        self.shake = max(self.shake, 6)

    def _cat_landings(self, p):
        """Coming down on a cat's back: boing-boing-boing, and now that cat is furious."""
        if p.launch:
            return
        jumping = p.jump_t > 0 and p.z >= 0.05
        for cat in self.active:
            if cat.gone or cat.launch or cat.zap_t > 0:
                continue
            d = wdist(cat.x, cat.y, p.x, p.y)
            reach = 0.5 * math.sqrt(cat.size)
            # land on any cat, or simply run into a sleeping one: up you go
            if d < reach and (jumping or (cat.state == "sleep" and p.speed > 0.6)):
                p.bounce_off_cat()
                cat.trampled(p)
                sx, sy = self.scr(cat.x, cat.y, 0.6)
                self.fx.text_pop(sx, sy - 20, "MRRAOW!", (255, 120, 100), 20)
                self.fx.stars_burst(sx, sy, 5)
                self.log.append((self.t, "trampled_cat"))
                return

    def _update_pigs(self, dt):
        p = self.puppy
        self.active_pigs = []
        self.far_pig_t = getattr(self, "far_pig_t", 0.0) + dt
        if self.far_pig_t >= 1.0:
            # far-away pigs only need their clocks run (sleep -> eat -> curious ...): once a second
            near = set(map(id, self.near_pigs))
            for pig in self.pigs:
                if id(pig) not in near:
                    pig.update(self.far_pig_t, self.level, p, False)
            self.far_pig_t = 0.0
        for pig in self.near_pigs:
            act = pig.dist_to(p) < ACTIVE_R
            pig.update(dt, self.level, p, act)
            if act:
                self.active_pigs.append(pig)
            for ev in pig.events:
                if ev == "zap" and act:
                    sx, sy = self.scr(pig.x, pig.y, 0.3)
                    self.fx.zap(sx, sy)
                    self.fx.text_pop(sx, sy - 40, "BZZT! oink!", (150, 220, 255), 18)
            pig.events.clear()

    def _update_sheep(self, dt):
        p = self.puppy
        self.active_sheep = []
        for f in self.flocks:
            m = f.members[0]
            if wdist(m.x, m.y, p.x, p.y) < ACTIVE_R + 6:
                f.update(dt, self.level)
                self.active_sheep.extend(f.members)
        hit = p.chain_hit
        if hit is not None:
            p.chain_hit = None
            self._sheep_boing(hit)

    def _sheep_boing(self, sh):
        p = self.puppy
        sh.boing()
        self.sheep_combo += 1
        gain = 25 * self.sheep_combo
        self.score += gain
        sx, sy = self.scr(sh.x, sh.y, 0.8)
        word = self.rng.choice(("BAA!", "baa!", "BAAA!", "meh!", "boing!"))
        self.fx.text_pop(sx, sy - 10, word, (255, 255, 255), 18 + min(10, self.sheep_combo * 2))
        self.fx.text_pop(sx + 24, sy - 34, "+%d" % gain, (255, 230, 130), 16)
        self.fx.puff(sx, sy + 20, 5, 14)
        self.shake = max(self.shake, 2 + self.sheep_combo)
        if not p.chain:
            self.fx.text_pop(sx, sy - 60, "SHEEP x%d!" % self.sheep_combo, (255, 200, 120), 26)

    def _sheep_contacts(self, p):
        """Bump into or land on a sheep: pinball through the flock, flung out past the last one."""
        if p.chain or p.launch or p.zap_t > 0:
            return
        for sh in self.active_sheep:
            if wdist(sh.x, sh.y, p.x, p.y) > 0.5:
                continue
            if p.jump_t <= 0 and p.speed < 0.3:
                continue
            f = sh.flock
            self.sheep_combo = 0
            self._sheep_boing(sh)
            # a random tour of flock-mates, each within 5 tiles of the previous
            order, cur = [], sh
            pool = [m for m in f.members if m is not sh]
            self.rng.shuffle(pool)
            want = self.rng.randint(max(2, len(f.members) // 2), len(f.members) - 1 + 2)
            while pool and len(order) < want:
                nxt = next((m for m in pool if wdist(m.x, m.y, cur.x, cur.y) <= 5), None)
                if nxt is None:
                    break
                pool.remove(nxt)
                order.append(nxt)
                cur = nxt
                if self.rng.random() < 0.25 and order and len(order) < want:
                    order.append(order[-2] if len(order) > 1 else sh)     # ping-pong back sometimes
                    cur = order[-1]
            # exit: past the edge sheep, away from the flock centre
            cx, cy = f.centroid()
            dx, dy = wd(cx, cur.x), wd(cy, cur.y)
            d = math.hypot(dx, dy)
            ang = math.atan2(dy, dx) if d > 0.3 else self.rng.uniform(0, math.tau)
            ang += self.rng.uniform(-0.5, 0.5)
            dist = self.rng.uniform(2.5, 4.0)
            exit_pt = ((cur.x + math.cos(ang) * dist) % N, (cur.y + math.sin(ang) * dist) % N)
            p.start_chain(order + [exit_pt])
            f.panic_t = 3.0
            f.heading = ang + math.pi        # the flock scatters the other way, then settles
            self.log.append((self.t, "sheep_chain", len(order) + 1))
            return

    def _cat_feuds(self, dt):
        """Cats that casually spot each other arch up, hiss, and stalk off apart."""
        self.feud_t -= dt
        if self.feud_t > 0:
            return
        self.feud_t = 0.25
        calm = [c for c in self.active if c.state in ("patrol", "sit") and c.hiss_cd <= 0
                and not c.launch and c.zap_t <= 0]
        for i, a in enumerate(calm):
            for b in calm[i + 1:]:
                if b.state == "hiss" or a.state == "hiss":
                    continue
                dx, dy = wd(a.x, b.x), wd(a.y, b.y)
                d = math.hypot(dx, dy)
                if d > max(a.view, b.view) or d < 0.05:
                    continue
                seen = False
                for me, other, ang in ((a, b, math.atan2(dy, dx)), (b, a, math.atan2(-dy, -dx))):
                    if d <= me.view and abs((ang - me.facing + math.pi) % math.tau - math.pi) < me.fov:
                        seen = True
                if seen and self.level.line_of_sight(a.x, a.y, b.x, b.y):
                    a.hiss_at(b)
                    b.hiss_at(a)

    def _pig_contacts(self, who, is_puppy, demo):
        """Pigs are solid on the ground; landing on one launches you, with consequences."""
        for pig in self.active_pigs:
            dx, dy = wd(pig.x, who.x), wd(pig.y, who.y)
            if abs(dx) > 0.7 or abs(dy) > 0.7 or pig.zap_t > 0:
                continue
            d = math.hypot(dx, dy) or 0.01
            if d > 0.52 or who.launch:
                continue
            airborne = who.jump_t > 0 and who.z > 0.12
            if is_puppy and not airborne and pig.state != "eat" and who.speed > 0.6:
                airborne = True          # run into a pig that isn't eating: boing, no key needed
            if not is_puppy and not airborne and who.state in ("chase", "search", "alert"):
                # a hurrying cat hops onto the pig unless it notices the trough danger
                if not (pig.state == "eat" and who.wary()):
                    airborne = True
            if airborne:
                sx, sy = self.scr(pig.x, pig.y, 0.5)
                if pig.state == "eat":
                    tx, ty = pig.trough[0] + 0.5, pig.trough[1] + 0.5
                    if is_puppy:
                        if demo:
                            who.invuln = 2.0
                            continue
                        who._shift(wd(who.x, tx), wd(who.y, ty))
                        self._splash(tx, ty)
                        self._game_over("Splash! Into the pig trough!")
                    else:
                        who.x, who.y = tx % N, ty % N
                        who.gone = True
                        who.events.append("trough")
                    return
                self.fx.text_pop(sx, sy - 18, "oink!", (255, 170, 190), 16)
                if pig.state == "sleep":
                    pig.wake()
                else:
                    pig.sleep()
                who.bounce_off_pig()
                return
            if who.z < 0.12:
                push = (0.52 - d) + 0.06
                if is_puppy:
                    nx, ny = (who.x + dx / d * push) % N, (who.y + dy / d * push) % N
                    if not who._blocked(nx, ny, self.level):
                        who._shift(dx / d * push, dy / d * push)
                else:
                    who.x = (who.x + dx / d * push) % N
                    who.y = (who.y + dy / d * push) % N

    def _arrive_home(self):
        self.state = "home"
        self.home_t = 0.0
        p = self.puppy
        p.happy = True
        p.vx = p.vy = 0
        hx, hy = self.scr(*self.level.door_pos, 0.8)
        self.fx.confetti(hx, hy - 30, 90)
        self.fx.hearts(hx, hy, 8)
        home_bonus = 500 + 100 * self.level_num
        time_bonus = max(0, int(120 - self.level_time)) * 5
        nohit = 300 if self.hits == 0 else 0
        allb = 250 if self.bones_got >= 5 else 0
        stars = 1 + (self.bones_got >= 5) + (self.hits == 0)
        self.score += home_bonus + time_bonus + nohit + allb
        if stars == 3 and self.lives < 5:
            self.lives += 1
        self.results = dict(home=home_bonus, time=time_bonus, nohit=nohit, allb=allb, stars=stars,
                            bones=self.bones_got, extra_life=stars == 3)
        if self.score > self.best:
            self.best = self.score
            save_best(self.best)
        self.log.append((self.t, "home", self.level_num, round(self.level_time, 1), stars))

    def _update_camera(self, dt):
        """Soft camera: the view only glides once the puppy leaves a central box."""
        p = self.puppy
        sx, sy = to_screen(p.ux, p.uy, 0.3)
        cx, cy = self.cam[0] + SW / 2, self.cam[1] + SH / 2 + 10
        if self.state == "results" or (self.state == "home" and self.home_t > 2.0):
            cx -= SW * 0.22
        bx, by = SW * 0.16, SH * 0.13
        tx = ty = 0.0
        if sx - cx > bx:
            tx = sx - cx - bx
        elif cx - sx > bx:
            tx = sx - cx + bx
        if sy - cy > by:
            ty = sy - cy - by
        elif cy - sy > by:
            ty = sy - cy + by
        if self.state in ("home", "results", "intro"):
            tx, ty = sx - cx, sy - cy
        k = min(1.0, dt * 3.2)
        self.cam[0] += tx * k
        self.cam[1] += ty * k

    def _spawn_ambient(self, initial=False):
        cx, cy = self.cam
        if self.phase["light"]:
            self.fx.firefly(cx + self.rng.uniform(0, SW), cy + self.rng.uniform(0, SH))
        else:
            x = cx + (self.rng.uniform(0, SW) if initial else -20)
            self.fx.leaf(x, cy + self.rng.uniform(0, SH))

    def _update_ambient(self, dt):
        self.ambient_t -= dt
        if self.ambient_t <= 0:
            self.ambient_t = self.rng.uniform(0.3, 0.8) if self.phase["light"] else self.rng.uniform(0.7, 1.6)
            self._spawn_ambient()
        # cull particles that drifted far from the view
        cx, cy = self.cam
        if len(self.fx.p) > 60:
            self.fx.p = [q for q in self.fx.p if -400 < q.x - cx < SW + 400 and -400 < q.y - cy < SH + 400]
        hx, hy = self.level.house_pos
        sx, sy = self.scr(hx - 0.35, hy - 0.35, 1.58)
        if self.on_screen(sx, sy, self.cam, 200):
            self.smoke_t -= dt
            if self.smoke_t <= 0:
                self.smoke_t = 0.35
                self.fx.chimney(sx, sy)
        ponds = self.near("pond", 2) if self.rng.random() < dt * 2.0 else None
        if ponds:
            c, r = self.rng.choice(ponds)
            sx, sy = self.scr(c + self.rng.uniform(0.2, 0.8), r + self.rng.uniform(0.2, 0.8))
            if self.on_screen(sx, sy, self.cam, 0):
                self.fx.ripple_at(sx, sy)

    # ------------------------------------------------------------------
    # drawing
    # ------------------------------------------------------------------
    def draw(self):
        scr = self.screen
        sh = self.shake
        ox = int(math.floor(self.cam[0] + (self.rng.uniform(-sh, sh) if sh else 0)))
        oy = int(math.floor(self.cam[1] + (self.rng.uniform(-sh, sh) if sh else 0)))
        cam = (ox, oy)
        self._blit_ground(scr, cam)
        self._draw_pond(scr, cam)
        self.fx.draw(scr, cam, kinds_below=True)
        night = self.phase["light"] > 0
        self._draw_cones(scr, cam, night)
        self._draw_scene(scr, cam)
        self.fx.draw(scr, cam)
        self._draw_rings(scr, cam)
        if night:
            p = self.puppy
            px, py = to_screen(p.ux, p.uy, 0.25)
            dusk = self.phase["name"] == "Dusk"
            lights = [(px - ox, py - oy, self.phase["light"], (78, 70, 52) if not dusk else (60, 52, 44))]
            hx, hy = self.scr(self.level.house_pos[0] + 0.3, self.level.house_pos[1] + 1.0, 0.3)
            lights.append((hx - ox, hy - oy, 150, (110, 76, 30)))
            for b in self.near_bones:
                bx, by = self.scr(b["x"], b["y"], 0.2)
                lights.append((bx - ox, by - oy, 34, (60, 60, 46)))
            self.lighting.draw(scr, lights)
            self.fx.draw_glow(scr, cam)
            self._draw_eyes(scr, cam)
        self._draw_cat_ui(scr, cam)
        if self.flash > 0:
            f = pygame.Surface((SW, SH))
            f.fill(getattr(self, "flash_col", (255, 60, 60)))
            f.set_alpha(int(110 * self.flash))
            scr.blit(f, (0, 0))
        st = self.state
        if st == "title":
            self._draw_title(scr)
        else:
            self._draw_hud(scr, cam)
        if st == "intro" or (st == "play" and self.banner_t > 0):
            self._draw_banner(scr)
        if self.iris < 1.0:
            self._draw_iris(scr, cam)
        if st == "paused":
            self._panel(scr, "Paused", ["P / Enter: keep playing", "Q: quit to title"])
        elif st == "results":
            self._draw_results(scr)
        elif st == "gameover":
            self._draw_gameover(scr)
        if self.debug:
            self.text.blit(scr, "fps %.0f  upd %.1fms  draw %.1fms  fx %d  active cats %d/%d" %
                           (self.perf[2], self.perf[0], self.perf[1], len(self.fx.p), len(self.active), len(self.cats)),
                           14, (SW // 2, SH - 14), outline=(0, 0, 0), ow=1)

    def _blit_ground(self, scr, cam):
        self.ground.draw(scr, cam)

    def _draw_pond(self, scr, cam):
        ox, oy = cam
        t = self.t
        x0, x1, y0, y1 = ox - 60, ox + SW + 60, oy - 40, oy + SH + 40
        line = pygame.draw.line
        for ix, iy, cx, cy, (c, r) in self._static_vis("pond"):
            if not (x0 < cx < x1 and y0 < cy < y1):
                continue
            for k in range(3):
                a = 0.5 + 0.5 * math.sin(t * 2 + k * 2 + c)
                if a <= 0.4:
                    continue
                u = (k * 0.31 + t * 0.07 + c * 0.13) % 1.0
                dx = -0.3 + 0.6 * u
                dy = -0.25 + 0.5 * ((k * 0.57 + r * 0.3) % 1)
                sx = cx + (dx - dy) * (TW / 2) - ox
                sy = cy + (dx + dy) * (TH / 2) - oy
                w = 3 + 3 * a
                line(scr, (210, 240, 255), (sx - w, sy), (sx + w, sy), 1)

    def _drawables(self, cam):
        """Visible dynamic things plus the clipped parts of props that stand in front."""
        ox, oy = cam
        items = []
        rects = []
        p = self.puppy
        if p.visible:
            pose, f, d = p.sprite_key()
            spr, (ax, ay) = self.bank.get("puppy", pose, f, d)
            sx, sy = to_screen(p.ux, p.uy, p.z)
            dest = (sx - ax, sy - ay)
            if p.size > 1.01 and spr is not None:
                k = round(p.size * 20) / 20
                spr = self._scaled(spr, k)
                dest = (sx - ax * k, sy - ay * k)
            if p.zap_t > 0:
                spr, dest = self._fallen(spr, sx, sy, p.zap_t, p.facing)
            elif p.invuln > 0 and self.state == "play" and int(self.t * 14) % 2 == 0 and p.hurt_t <= 0 and not p.launch:
                spr = None
            depth = p.ux + p.uy
            items.append((depth, 0, spr, dest, "puppy"))
            rects.append((depth, pygame.Rect(dest[0] + 20, dest[1] + 16, 44, 54), (p.ux, p.uy)))
        for cat in self.near_cats:
            ix, iy = self.img(cat.x, cat.y)
            sx, sy = to_screen(ix, iy)
            if not self.on_screen(sx, sy, cam, 100):
                continue
            pose, f, d = cat.sprite_key()
            spr, (ax, ay) = self.bank.get(cat.name, pose, f, d)
            z = cat.z
            if cat.size != 1.0:
                spr = self._scaled(spr, cat.size)
                ax, ay = ax * cat.size, ay * cat.size
            dest = (sx - ax, sy - ay - z * world.ZPX)
            if cat.zap_t > 0:
                spr, dest = self._fallen(spr, sx, sy, cat.zap_t, cat.facing)
            items.append((ix + iy, 0, spr, dest, cat))
            rects.append((ix + iy, pygame.Rect(dest[0] + 18, dest[1] + 14, 64, 60), (ix, iy)))
        for pig in self.near_pigs:
            ix, iy = self.img(pig.x, pig.y)
            sx, sy = to_screen(ix, iy)
            if not self.on_screen(sx, sy, cam, 100):
                continue
            spr, (ax, ay) = self.bank.get("pig", *pig.sprite_key())
            dest = (sx - ax, sy - ay)
            if pig.zap_t > 0:
                spr, dest = self._fallen(spr, sx, sy, pig.zap_t, pig.facing)
            items.append((ix + iy, 0, spr, dest, pig))
            rects.append((ix + iy, pygame.Rect(sx - 40, sy - 50, 80, 60), (ix, iy)))
        for sh in self.active_sheep:
            ix, iy = self.img(sh.x, sh.y)
            sx, sy = to_screen(ix, iy)
            if not self.on_screen(sx, sy, cam, 100):
                continue
            spr, (ax, ay) = self.bank.get("sheep", *sh.sprite_key())
            items.append((ix + iy, 0, spr, (sx - ax, sy - ay - sh.z * world.ZPX), sh))
            rects.append((ix + iy, pygame.Rect(sx - 40, sy - 56, 80, 64), (ix, iy)))
        tspr, (tax, tay) = self.bank.prop("trough", 0)
        x0, x1, y0, y1 = ox - 80, ox + SW + 80, oy - 80, oy + SH + 80
        for ix, iy, sx, sy, _ in self._static_vis("trough"):
            if x0 < sx < x1 and y0 < sy < y1:
                items.append((ix + iy - 0.3, 0, tspr, (sx - tax, sy - tay), "trough"))
        for b in self.near_bones:
            ix, iy = self.img(b["x"], b["y"])
            sx, sy = to_screen(ix, iy)
            if not self.on_screen(sx, sy, cam, 60):
                continue
            k = int((self.t * 1.6 + b["ph"]) * 8) % 8
            spr, (ax, ay) = self.bank.get("bone", "spin", 0, k)
            bob = math.sin(self.t * 3 + b["ph"]) * 4 - 8
            items.append((ix + iy, 0, spr, (sx - ax, sy - ay + bob), "bone"))
            rects.append((ix + iy, pygame.Rect(sx - 20, sy - 30, 40, 36), (ix, iy)))
        frames = self.grass_graded
        t3 = self.t * 3
        x0, x1, y0, y1 = ox - 60, ox + SW + 60, oy - 20, oy + SH + 60
        for ix, iy, sx, sy, (c, r) in self._static_vis("grass"):
            if x0 < sx < x1 and y0 < sy < y1:
                items.append((ix + iy + 0.65, 1, frames[int(t3 + c * 0.7 + r) % 4], (sx - 50, sy - 52), "grass"))
        lv = self.level
        self._fence_items(items, cam)
        # props standing in front of a dynamic thing: re-blit only the overlap
        clips = {}
        for depth, rect, (ex, ey) in rects:
            if not rect.colliderect(pygame.Rect(ox, oy, SW, SH)):
                continue
            bc, br = int(math.floor(ex)), int(math.floor(ey))
            for dc, dr in FRONT_CELLS:
                    c, r = bc + dc, br + dr
                    cell = (c % N, r % N)
                    kv = lv.obstacles.get(cell)
                    if kv is not None:
                        key, kv2, cx, cy = (c, r), kv, c + 0.5, r + 0.5
                    elif cell in lv.house_cells:
                        hx, hy = lv.house_pos
                        cx, cy = ex + wd(ex, hx), ey + wd(ey, hy)
                        key, kv2 = ("house", round(cx), round(cy)), ("house", 1 if self._door_open() else 0)
                    else:
                        continue
                    if cx + cy <= depth:
                        continue
                    spr, (ax, ay) = self.bank.prop(*kv2)
                    sx, sy = to_screen(cx, cy)
                    prect = pygame.Rect(sx - ax, sy - ay, spr.get_width(), spr.get_height())
                    if not prect.colliderect(rect):
                        continue
                    clip = prect.clip(rect)
                    if key in clips:
                        clips[key] = (clips[key][0].union(clip), spr, prect, cx + cy)
                    else:
                        clips[key] = (clip, spr, prect, cx + cy)
        for key, (clip, spr, prect, depth) in clips.items():
            area = clip.move(-prect.x, -prect.y)
            items.append((depth, 2, (spr, area), clip.topleft, "prop"))
        if self._door_open():
            hx, hy = self.img(*lv.house_pos)
            spr, (ax, ay) = self.bank.prop("house", 1)
            sx, sy = to_screen(hx, hy)
            items.append((hx + hy + 0.01, 2, spr, (sx - ax, sy - ay), "prop"))
        items.sort(key=lambda it: (it[0], it[1]))
        return items

    IDX_B = 8

    def _build_index(self):
        """Bucket static scenery by 8x8-tile blocks so drawing only looks near the camera."""
        B = self.IDX_B
        self.grid = {}
        lv = self.level

        def add(kind, item, x, y):
            self.grid.setdefault((kind, int(x) // B % (N // B), int(y) // B % (N // B)), []).append(item)
        for c in lv.tall_grass:
            add("grass", c, *c)
        for c in lv.pond:
            add("pond", c, *c)
        for c in lv.troughs:
            add("trough", c, *c)
        for e in lv.fences:
            add("fence", e, e[1], e[2])
        for g in lv.gate_posts:
            add("gate", g, *g)

    def near(self, kind, r=3):
        """Scenery of one kind in the blocks around the camera centre."""
        B = self.IDX_B
        M = N // B
        cx = self.cam[0] + SW / 2
        cy = self.cam[1] + SH / 2
        a, b = cx / (TW / 2), cy / (TH / 2)
        wx, wy = ((a + b) / 2) % N, ((b - a) / 2) % N
        bx, by = int(wx) // B, int(wy) // B
        out = []
        for i in range(-r, r + 1):
            for j in range(-r, r + 1):
                out.extend(self.grid.get((kind, (bx + i) % M, (by + j) % M), ()))
        return out

    def _static_vis(self, kind):
        """Static scenery near the camera with unwrapped world + screen positions.
        Recomputed only when the camera enters another 8x8 block (or a new level)."""
        B = self.IDX_B
        cx = self.cam[0] + SW / 2
        cy = self.cam[1] + SH / 2
        a, b = cx / (TW / 2), cy / (TH / 2)
        key = (int((a + b) / 2) // B, int((b - a) / 2) // B, id(self.level))
        if getattr(self, "_vis_key", None) != key:
            self._vis_key = key
            self._vis = {}
        v = self._vis.get(kind)
        if v is None:
            v = []
            if kind in ("grass", "trough", "pond"):
                for (c, r) in self.near(kind):
                    ix, iy = self.img(c + 0.5, r + 0.5)
                    sx, sy = to_screen(ix, iy)
                    v.append((ix, iy, sx, sy, (c, r)))
            elif kind == "fence":
                for e in self.near("fence"):
                    k, x, y = e
                    x1, y1 = (x, y + 1) if k == "v" else (x + 1, y)
                    ix, iy = self.img(x, y)
                    jx, jy = ix + (x1 - x), iy + (y1 - y)
                    sx, sy = to_screen(ix, iy)
                    v.append(((ix + jx) / 2, (iy + jy) / 2, sx, sy, e))
            elif kind == "gate":
                for (gx, gy) in self.near("gate"):
                    ix, iy = self.img(gx, gy)
                    sx, sy = to_screen(ix, iy)
                    v.append((ix, iy, sx, sy, (gx, gy)))
            self._vis[kind] = v
        return v

    def _scaled(self, spr, k):
        ck = (id(spr), k)
        big = self.scaled.get(ck)
        if big is None:
            if len(self.scaled) > 1500:
                self.scaled.clear()
            big = gfx.rle(pygame.transform.smoothscale(spr, (max(1, int(spr.get_width() * k)), max(1, int(spr.get_height() * k)))))
            self.scaled[ck] = big
        return big

    def _fallen(self, spr, sx, sy, t, facing):
        """Knocked flat by a fence: sprite tipped over, jittering while the current runs."""
        ang = 80 if math.cos(facing - math.pi / 4) >= 0 else -80
        rot = pygame.transform.rotate(spr, ang)
        if t > 0.8 and int(self.t * 30) % 2 == 0:
            rot = rot.copy()
            rot.fill((90, 140, 200, 0), special_flags=pygame.BLEND_RGBA_ADD)
        jx = self.rng.uniform(-2, 2) if t > 0.7 else 0
        return rot, (sx - rot.get_width() / 2 + jx, sy - rot.get_height() + 22)

    def _fence_sprites(self):
        """Fence segment ('v' / 'h', 4 glow levels) and gate post, pre-rendered as RLE sprites."""
        if getattr(self, "_fspr", None) is not None:
            return self._fspr
        out = {}
        for kind in ("v", "h"):
            dx, dy = (0, 1) if kind == "v" else (1, 0)
            pts = [to_screen(0, 0), to_screen(dx, dy), to_screen(0, 0, 0.5), to_screen(dx, dy, 0.5)]
            minx = min(q[0] for q in pts) - 6
            miny = min(q[1] for q in pts) - 6
            w = int(max(q[0] for q in pts) - minx + 12)
            h = int(max(q[1] for q in pts) - miny + 12)
            for lvl in range(4):
                live = lvl / 3
                surf = pygame.Surface((w, h), pygame.SRCALPHA)
                for (px, py) in ((0, 0), (dx, dy)):
                    g0 = to_screen(px, py)
                    g1 = to_screen(px, py, 0.42)
                    pygame.draw.line(surf, (70, 46, 30), (g0[0] - minx + 1, g0[1] - miny), (g1[0] - minx + 1, g1[1] - miny), 5)
                    pygame.draw.line(surf, (140, 96, 60), (g0[0] - minx, g0[1] - miny), (g1[0] - minx, g1[1] - miny), 3)
                    for z in (0.2, 0.34):
                        q = to_screen(px, py, z)
                        pygame.draw.circle(surf, (245, 245, 235), (int(q[0] - minx), int(q[1] - miny)), 2)
                wire = (int(150 + 80 * live), int(190 + 50 * live), 255)
                for z in (0.2, 0.34):
                    a0 = to_screen(0, 0, z)
                    b0 = to_screen(dx, dy, z)
                    pygame.draw.aaline(surf, wire, (a0[0] - minx, a0[1] - miny), (b0[0] - minx, b0[1] - miny))
                out[(kind, lvl)] = (gfx.rle(self._grade_surface(surf).copy()), (minx, miny))
        g = pygame.Surface((24, 52), pygame.SRCALPHA)
        gx, gy0, gy1 = 12, 50, 50 - (to_screen(0, 0)[1] - to_screen(0, 0, 0.55)[1])
        pygame.draw.line(g, (60, 40, 26), (gx + 1, gy0), (gx + 1, gy1), 7)
        pygame.draw.line(g, (176, 124, 76), (gx, gy0), (gx, gy1), 5)
        cx, cy = gx, gy1 + 8
        pygame.draw.polygon(g, (40, 30, 20), [(cx, cy - 9), (cx + 8, cy + 5), (cx - 8, cy + 5)])
        pygame.draw.polygon(g, (255, 214, 50), [(cx, cy - 7), (cx + 6, cy + 4), (cx - 6, cy + 4)])
        pygame.draw.lines(g, (30, 20, 10), False, [(cx + 1, cy - 4), (cx - 1, cy), (cx + 1, cy), (cx - 1, cy + 3)], 1)
        out["gate"] = (gfx.rle(self._grade_surface(g).copy()), (-gx, -gy0))
        self._fspr = out
        return out

    def _fence_items(self, items, cam):
        """Visible fence edges and gate posts as depth-sorted sprites (+ an occasional spark)."""
        ox, oy = cam
        fs = self._fence_sprites()
        t = self.t
        x0, x1, y0, y1 = ox - 100, ox + SW + 100, oy - 60, oy + SH + 100
        for mx, my, sx, sy, e in self._static_vis("fence"):
            if not (x0 < sx < x1 and y0 < sy < y1):
                continue
            kind, x, y = e
            live = 0.5 + 0.5 * math.sin(t * 9 + x * 3 + y * 5)
            spr, (minx, miny) = fs[(kind, min(3, int(live * 4)))]
            items.append((mx + my, 0.5, spr, (sx + minx, sy + miny), "fence"))
            if (int(t * 7 + x * 13 + y * 7) % 9) == 0:
                items.append((mx + my + 0.01, 0.6, self._crackle_drawer(mx, my, kind), None, "fence"))
        gspr, (gax, gay) = fs["gate"]
        for ix, iy, sx, sy, _ in self._static_vis("gate"):
            if x0 < sx < x1 and y0 < sy < y1:
                items.append((ix + iy, 0.5, gspr, (sx + gax, sy + gay), "gate"))

    def _crackle_drawer(self, mx, my, kind):
        dx, dy = (0, 0.5) if kind == "v" else (0.5, 0)
        ax, ay, bx, by = mx - dx, my - dy, mx + dx, my + dy

        def draw(scr, cam):
            ox, oy = cam
            z = 0.2 if int(self.t * 20) % 2 else 0.34
            pts = []
            for i in range(6):
                k = i / 5
                q = to_screen(ax + (bx - ax) * k, ay + (by - ay) * k, z)
                pts.append((q[0] - ox + self.rng.uniform(-2, 2), q[1] - oy + self.rng.uniform(-3, 3)))
            pygame.draw.lines(scr, (200, 235, 255), False, pts, 2)
        return draw

    def _door_open(self):
        return self.state in ("home", "results") and (self.state == "results" or self.home_t > 1.2)

    def _draw_scene(self, scr, cam):
        ox, oy = cam
        sdx, sdy = self.phase["shadow"]
        p = self.puppy
        if p.visible:
            sx, sy = to_screen(p.ux, p.uy)
            if p.z > 0.02:
                k = max(0.5, 1 - p.z)
                shd = pygame.transform.smoothscale(self.shadow_small, (int(40 * k), int(20 * k)))
                scr.blit(shd, (sx - ox - 20 * k + sdx, sy - oy - 9 * k + sdy))
            else:
                scr.blit(self.shadow_small, (sx - ox - 20 + sdx, sy - oy - 9 + sdy))
        for a in self.near_cats + self.near_pigs + self.active_sheep:
            sx, sy = self.scr(a.x, a.y)
            if self.on_screen(sx, sy, cam, 60):
                scr.blit(self.shadow, (sx - ox - 32 + sdx, sy - oy - 15 + sdy))
        for b in self.near_bones:
            sx, sy = self.scr(b["x"], b["y"])
            if self.on_screen(sx, sy, cam, 40):
                scr.blit(self.shadow_small, (sx - ox - 16, sy - oy - 8), (4, 2, 32, 16))
                if self.rng.random() < 0.02:
                    sx2, sy2 = self.scr(b["x"], b["y"], 0.35)
                    self.fx.sparkles(sx2 + self.rng.uniform(-10, 10), sy2, 1, 20)
        for depth, layer, spr, dest, who in self._drawables(cam):
            if spr is None:
                continue
            if callable(spr):
                spr(scr, cam)
            elif isinstance(spr, tuple):
                scr.blit(spr[0], (dest[0] - ox, dest[1] - oy), spr[1])
            else:
                scr.blit(spr, (dest[0] - ox, dest[1] - oy))

    def _draw_cones(self, scr, cam, night):
        """Vision cones: translucent fans fading with distance; only for visible cats.
        Each cone is painted into a cached image, redrawn only when its rays or colour change."""
        ox, oy = cam
        for cat in self.active:
            pts = cat.cone(self.level)
            if not pts:
                continue
            ix, iy = self.img(cat.x, cat.y)
            cx, cy = to_screen(ix, iy)
            if cat.state in ("chase", "alert"):
                col, a = (255, 70, 60), (64 if not night else 52)
            elif cat.awareness > 0.05:
                aw = round(cat.awareness * 8) / 8
                col = (255, int(220 - 140 * aw), 60)
                a = int(52 + 36 * aw)
            else:
                col, a = ((255, 238, 170), 44) if not night else ((170, 200, 255), 38)
            key = (id(pts), col, a)
            if getattr(cat, "_cone_key", None) != key:
                cat._cone_key = key
                cat._cone_img = self._paint_cone(pts, col, a)
            img, (bx, by) = cat._cone_img
            x, y = cx + bx - ox, cy + by - oy
            if x > SW or y > SH or x + img.get_width() < 0 or y + img.get_height() < 0:
                continue
            scr.blit(img, (x, y))

    def _paint_cone(self, pts, col, a):
        sp = [to_screen(dx, dy) for dx, dy in pts]
        minx = min(q[0] for q in sp) - 2
        miny = min(q[1] for q in sp) - 2
        w = int(max(q[0] for q in sp) - minx + 3)
        h = int(max(q[1] for q in sp) - miny + 3)
        surf = pygame.Surface((max(1, w), max(1, h)), pygame.SRCALPHA)
        loc = [(x - minx, y - miny) for x, y in sp]
        x0, y0 = loc[0]
        near = [(x0, y0)] + [(x0 + (x - x0) * 0.5, y0 + (y - y0) * 0.5) for x, y in loc[1:]]
        a1, a2 = a * 0.55 / 255, a * 0.5 / 255
        both = 1 - (1 - a1) * (1 - a2)
        pygame.draw.polygon(surf, col + (int(a1 * 255),), loc)
        pygame.draw.polygon(surf, col + (int(both * 255),), near)
        edge = tuple(min(255, int(c * 0.9 + 25)) for c in col) + (200,)
        pygame.draw.lines(surf, edge, False, loc[1:], 1)
        return gfx.rle(surf), (minx, miny)

    def _draw_rings(self, scr, cam):
        ox, oy = cam
        for q in self.fx.p:
            if q.kind == "ring":
                t = 1 - q.life / q.max
                r = 20 + t * 150
                a = int(255 * (1 - t))
                rect = pygame.Rect(0, 0, r * 2, r)
                rect.center = (q.x - ox, q.y - oy + 16)
                pygame.draw.ellipse(scr, (255, 255, 255), rect, max(1, int(5 * (1 - t))))
                if a > 60:
                    pygame.draw.ellipse(scr, (255, 240, 180), rect.inflate(-r * 0.4, -r * 0.2), 2)

    def _draw_eyes(self, scr, cam):
        from .models import COATS
        ox, oy = cam
        for cat in self.active:
            pose, f, d = cat.sprite_key()
            if pose in ("sleep", "stunned"):
                continue
            sx, sy = self.scr(cat.x, cat.y)
            if not self.on_screen(sx, sy, cam, 40):
                continue
            meta = self.bank.meta.get((cat.name, pose, f, d), {})
            col = tuple(COATS[cat.coat].eye)
            g = self.eye_glow.get(col)
            if g is None:
                g = gfx.radial(4, col + (255,), col + (0,), power=0.7)
                self.eye_glow[col] = g
            for ex, ey in meta.get("eyes", []):
                scr.blit(g, (sx + ex - ox - 4, sy + ey - oy - 4), special_flags=pygame.BLEND_ADD)

    def _draw_cat_ui(self, scr, cam):
        ox, oy = cam
        for cat in self.active:
            sx, sy = self.scr(cat.x, cat.y, 1.0)
            x, y = sx - ox, sy - oy - 6
            if not (-40 < x < SW + 40 and -40 < y < SH + 40):
                continue
            if cat.state == "alert":
                pop = min(1.0, (0.45 - cat.timer) * 8 + 0.4) if cat.timer < 0.45 else 1
                b = self.bubble_alert
                scr.blit(b, (x - b.get_width() / 2, y - b.get_height() - 4 * pop))
            elif cat.state == "search":
                b = self.bubble_q
                scr.blit(b, (x - b.get_width() / 2, y - b.get_height()))
            elif cat.state == "stunned":
                for i in range(3):
                    a = self.t * 5 + i * math.tau / 3
                    scr.blit(self.fx.star, (x + math.cos(a) * 16 - 7, y + 14 + math.sin(a) * 6 - 7))
            elif cat.awareness > 0.05 and cat.state in ("patrol", "sit", "sleep"):
                rect = pygame.Rect(x - 12, y - 6, 24, 24)
                pygame.draw.circle(scr, (40, 30, 40), (x, y + 6), 13)
                pygame.draw.circle(scr, (255, 255, 255), (x, y + 6), 11)
                col = (255, int(210 - 150 * cat.awareness), 60)
                pygame.draw.arc(scr, col, rect.inflate(-2, -2), math.pi / 2, math.pi / 2 + math.tau * cat.awareness, 5)
                q = self.text.render("?", 14, (90, 70, 90), outline=None)
                scr.blit(q, q.get_rect(center=(x, y + 6)))

    # -- HUD --------------------------------------------------------------
    def _draw_hud(self, scr, cam):
        if not hasattr(self, "hud_left"):
            self.hud_left = pygame.Surface((270, 76), pygame.SRCALPHA)
            pygame.draw.rect(self.hud_left, (30, 24, 44, 165), self.hud_left.get_rect(), border_radius=16)
            pygame.draw.rect(self.hud_left, (255, 255, 255, 40), self.hud_left.get_rect(), 2, border_radius=16)
            self.hud_right = pygame.Surface((236, 76), pygame.SRCALPHA)
            pygame.draw.rect(self.hud_right, (30, 24, 44, 165), self.hud_right.get_rect(), border_radius=16)
            pygame.draw.rect(self.hud_right, (255, 255, 255, 40), self.hud_right.get_rect(), 2, border_radius=16)
            self.bone_icon = pygame.transform.smoothscale(self.bank.raw[("bone", "spin", 0, 1)], (34, 28))
        key = (self.lives, self.bones_got, self.score, self.level_num, self.lives <= 1 and int(self.t * 8) % 4)
        if getattr(self, "hud_key", None) != key:
            self.hud_key = key
            L = self.hud_left.copy()
            for i in range(max(3, self.lives)):
                img = self.heart_full if i < self.lives else self.heart_empty
                bounce = 2 * (key[4] or 0) if i == self.lives - 1 and self.lives <= 1 else 0
                L.blit(img, (12 + i * 30, 8 - bounce))
            L.blit(self.bone_icon, (10, 36))
            self.text.blit(L, "%d/%d" % (self.bones_got, self.bones_total), 18, (48, 50), anchor="midleft")
            self.text.blit(L, "%06d" % self.score, 22, (256, 50), anchor="midright", color=(255, 230, 130))
            R = self.hud_right.copy()
            R.blit(self.icon[self.phase["icon"]], (10, 6))
            self.text.blit(R, "Level %d" % self.level_num, 20, (48, 20), anchor="midleft")
            self.text.blit(R, self.phase["name"], 14, (48, 44), anchor="midleft", color=(220, 210, 240))
            self.hud_cache = (gfx.rle(L), gfx.rle(R))
        scr.blit(self.hud_cache[0], (12, 10))
        scr.blit(self.hud_cache[1], (SW - 248, 10))
        p = self.puppy
        ready = 1 - p.bark_cd / 5.0
        cx, cy = SW - 50, 46
        pygame.draw.circle(scr, (20, 16, 30), (cx, cy), 26)
        col = (255, 214, 80) if ready >= 1 else (150, 140, 120)
        if ready < 1:
            pygame.draw.arc(scr, col, (cx - 24, cy - 24, 48, 48), math.pi / 2, math.pi / 2 + math.tau * ready, 5)
        else:
            pulse = 1 + 0.08 * math.sin(self.t * 6)
            pygame.draw.circle(scr, col, (cx, cy), int(24 * pulse), 4)
        scr.blit(self.paw, (cx - 11, cy - 13))
        self.text.blit(scr, "SPACE", 10, (cx, cy + 15), outline=(0, 0, 0), ow=1, shadow=False)
        # minimap of the whole (wrapping) garden
        mm = self.minimap
        mx, my = SW - mm.get_width() - 12, SH - mm.get_height() - 12
        scr.blit(mm, (mx, my))
        mp = self.mm_origin
        for b in self.near_bones:
            x, y = mp(b["x"], b["y"])
            pygame.draw.circle(scr, (255, 250, 220), (mx + x, my + y), 2)
        for pig in self.active_pigs:
            x, y = mp(pig.x, pig.y)
            pygame.draw.circle(scr, (255, 170, 190), (mx + x, my + y), 2)
        for f in self.flocks:
            x, y = mp(f.cx, f.cy)
            pygame.draw.circle(scr, (245, 245, 245), (mx + x, my + y), 3)
        for cat in self.active:
            x, y = mp(cat.x, cat.y)
            col = (255, 60, 60) if cat.state in ("chase", "alert") else (60, 40, 50)
            pygame.draw.circle(scr, col, (mx + x, my + y), 2)
        x, y = mp(p.x, p.y)
        pygame.draw.circle(scr, (255, 255, 255), (mx + x, my + y), 4)
        pygame.draw.circle(scr, (255, 190, 60), (mx + x, my + y), 3)
        # arrow toward home (shortest way round the wrapped garden)
        hx, hy = self.scr(*self.level.door_pos, 0.8)
        hx -= cam[0]
        hy -= cam[1]
        if not (40 < hx < SW - 40 and 90 < hy < SH - 40) and self.state == "play" and self.arrow_t > 0:
            cx, cy = SW / 2, SH / 2
            ang = math.atan2(hy - cy, hx - cx)
            ex = max(60, min(SW - 60, cx + math.cos(ang) * (SW / 2 - 60)))
            ey = max(110, min(SH - 60, cy + math.sin(ang) * (SH / 2 - 60)))
            pulse = (1 + 0.12 * math.sin(self.t * 5)) * min(1.0, self.arrow_t * 4)
            pts = [(ex + math.cos(ang + a) * r * pulse, ey + math.sin(ang + a) * r * pulse)
                   for a, r in ((0, 22), (2.5, 14), (math.pi, 6), (-2.5, 14))]
            pygame.draw.polygon(scr, (255, 230, 120), pts)
            pygame.draw.polygon(scr, (70, 40, 40), pts, 2)
            dist = int(wdist(p.x, p.y, *self.level.door_pos))
            self.text.blit(scr, "home %dm" % dist, 12, (ex - math.cos(ang) * 30, ey - math.sin(ang) * 30))

    def _draw_banner(self, scr):
        if self.state == "intro":
            t = min(1.0, self.state_t / 0.5)
            a = 1.0
        else:
            t = 1.0
            a = min(1.0, self.banner_t / 0.6)
        ease = 1 - (1 - t) ** 3
        y = SH + 10 - ease * (SH * 0.36 + 10)
        s = pygame.Surface((440, 104), pygame.SRCALPHA)
        pygame.draw.rect(s, (40, 28, 54, 210), s.get_rect(), border_radius=22)
        pygame.draw.rect(s, (255, 220, 120, 200), s.get_rect(), 3, border_radius=22)
        self.text.blit(s, "Level %d" % self.level_num, 38, (220, 38), color=(255, 226, 120))
        self.text.blit(s, self.phase["name"] + "  ·  find your way home!", 16, (220, 80), color=(235, 228, 255))
        s.set_alpha(int(255 * a))
        scr.blit(s, (SW / 2 - 220, y))

    def _draw_iris(self, scr, cam):
        if not hasattr(self, "iris_s"):
            self.iris_s = pygame.Surface((SW, SH))
            self.iris_s.set_colorkey((255, 0, 255))
        p = self.puppy
        px, py = to_screen(p.ux, p.uy, 0.3)
        r = int((self.iris ** 1.5) * 1250)
        self.iris_s.fill((14, 10, 22))
        if r > 0:
            pygame.draw.circle(self.iris_s, (255, 0, 255), (int(px - cam[0]), int(py - cam[1])), r)
        scr.blit(self.iris_s, (0, 0))

    def _panel(self, scr, title, lines, h=None, cx=None, w=520, dim=True):
        h = h or 150 + 34 * len(lines)
        cx = cx or SW // 2
        if dim:
            d = pygame.Surface((SW, SH), pygame.SRCALPHA)
            d.fill((10, 6, 20, 120))
            scr.blit(d, (0, 0))
        r = pygame.Rect(0, 0, w, h)
        r.center = (cx, SH // 2)
        s = pygame.Surface(r.size, pygame.SRCALPHA)
        pygame.draw.rect(s, (44, 32, 62, 235), s.get_rect(), border_radius=26)
        pygame.draw.rect(s, (255, 214, 120), s.get_rect(), 3, border_radius=26)
        scr.blit(s, r.topleft)
        self.text.blit(scr, title, 44 if w >= 500 else 36, (cx, r.top + 52), color=(255, 226, 120))
        for i, ln in enumerate(lines):
            self.text.blit(scr, ln, 20, (cx, r.top + 112 + i * 34))
        return r

    def _draw_results(self, scr):
        R = self.results
        lines = ["Bones  %d" % R["bones"], "Home bonus  +%d" % R["home"], "Speed bonus  +%d" % R["time"]]
        if R["nohit"]:
            lines.append("Not caught  +%d" % R["nohit"])
        if R["allb"]:
            lines.append("5+ bones  +%d" % R["allb"])
        cx = int(SW * 0.7)
        r = self._panel(scr, "Home sweet home!", [], h=430, cx=cx, w=440, dim=False)
        for i in range(3):
            t = self.state_t - 0.3 - i * 0.35
            sx = cx + (i - 1) * 84
            sy = r.top + 124 - (12 if i == 1 else 0)
            scr.blit(self.star_dim, (sx - 27, sy - 27))
            if i < R["stars"] and t > 0:
                k = min(1.0, t * 5)
                sz = int(54 * (1 + 0.5 * math.sin(k * math.pi)) * k) or 1
                img = pygame.transform.smoothscale(self.star_big, (sz, sz))
                scr.blit(img, (sx - sz // 2, sy - sz // 2))
        for i, ln in enumerate(lines):
            if self.state_t > 0.9 + i * 0.15:
                self.text.blit(scr, ln, 19, (cx, r.top + 186 + i * 30))
        self.text.blit(scr, "Score  %d" % self.score, 26, (cx, r.bottom - 74), color=(255, 230, 130))
        if R["extra_life"]:
            self.text.blit(scr, "3 stars: +1 heart!", 16, (cx, r.bottom - 46), color=(255, 150, 170))
        if self.state_t > 1.2 and int(self.t * 2) % 2 == 0:
            self.text.blit(scr, "Press Enter for the next garden", 16, (cx, r.bottom - 20), color=(210, 200, 240))

    def _draw_gameover(self, scr):
        r = self._panel(scr, self.death_msg, ["You reached level %d" % self.level_num,
                                                    "Score  %d" % self.score, "Best  %d" % self.best, ""])
        if self.state_t > 1.5 and int(self.t * 2) % 2 == 0:
            self.text.blit(scr, "Press Enter", 18, (SW // 2, r.bottom - 34), color=(210, 200, 240))

    def _draw_title(self, scr):
        dim = pygame.Surface((SW, SH), pygame.SRCALPHA)
        dim.fill((20, 12, 40, 70))
        scr.blit(dim, (0, 0))
        title = "Puppy Finds Home"
        cols = [(255, 214, 90), (255, 170, 120), (255, 140, 160), (180, 200, 255)]
        widths = [self.text.render(ch, 64, cols[0], ow=4).get_width() - 8 for ch in title]
        x = SW // 2 - sum(widths) // 2
        for i, ch in enumerate(title):
            y = 120 + math.sin(self.t * 3 + i * 0.45) * 8
            img = self.text.render(ch, 64, cols[i % 4], ow=4)
            scr.blit(img, (x - 4, y - img.get_height() / 2))
            x += widths[i]
        self.text.blit(scr, "a little puppy, a big garden, and far too many cats", 18, (SW // 2, 178),
                       color=(240, 236, 255))
        if self.big_puppy is None:
            frames = []
            for f in range(8):
                raw = self.bank.raw[("puppy", "idle", f, 1)]
                frames.append(pygame.transform.smoothscale(raw, (raw.get_width() * 2, raw.get_height() * 2)))
            self.big_puppy = frames
            self.big_shadow = gfx.soft_ellipse(120, 44, 130)
        img = self.big_puppy[int(self.t * 3) % 8]
        px = 150
        scr.blit(self.big_shadow, (px - 60, SH - 176))
        scr.blit(img, (px - img.get_width() // 2, SH - 312))
        if int(self.t * 1.6) % 2 == 0:
            self.text.blit(scr, "Press Enter to play", 26, (SW // 2, SH - 104), color=(255, 240, 160))
        self.text.blit(scr, "Arrows/WASD move · Space bark · Shift jump (bounce off pigs!) · never land in a trough · P pause", 15,
                       (SW // 2, SH - 62), color=(230, 224, 250))
        if self.best:
            self.text.blit(scr, "Best %d" % self.best, 16, (SW - 80, 24), color=(255, 230, 140))
