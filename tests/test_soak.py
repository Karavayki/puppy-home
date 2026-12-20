"""Soak / invariant test: plays the real game loop headless on many seeds and levels.

    python3 tests/test_soak.py [--seeds 4] [--levels 1-6] [--seconds 60]

Per frame it checks invariants (no exceptions, positions wrapped into the world,
nobody standing inside an obstacle, sane numbers) and it also walks every game
state: title demo, intro, play, pause, home/results, next level, game over.
Exits non-zero on the first broken invariant.
"""
import argparse
import math
import os
import sys
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))

import pygame  # noqa: E402

import drive  # noqa: E402
from pup.world import N, bfs_dist, cell_of  # noqa: E402

DT = 1 / 60
fails = []


def fail(msg):
    fails.append(msg)
    print("FAIL", msg)


def finite(*vals):
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals)


def check_world(game, where):
    lv = game.level
    p = game.puppy
    if not (0 <= p.x < N and 0 <= p.y < N and finite(p.x, p.y, p.ux, p.uy, p.vx, p.vy)):
        fail("%s: puppy position out of range %r" % (where, (p.x, p.y)))
    if p.jump_t <= 0 and not p.launch and cell_of(p.x, p.y) in lv.blocked and game.state == "play":
        fail("%s: puppy standing inside an obstacle at %s" % (where, cell_of(p.x, p.y)))
    for c in game.active:
        if not (0 <= c.x < N and 0 <= c.y < N and finite(c.x, c.y)):
            fail("%s: cat out of range %r" % (where, (c.x, c.y)))
        if not c.launch and c.jump_t <= 0 and cell_of(c.x, c.y) in lv.blocked:
            fail("%s: cat inside an obstacle at %s (%s)" % (where, cell_of(c.x, c.y), c.state))
    for g in game.active_pigs:
        if not (0 <= g.x < N and 0 <= g.y < N):
            fail("%s: pig out of range" % where)
        if cell_of(g.x, g.y) in lv.blocked:
            fail("%s: pig inside an obstacle at %s" % (where, cell_of(g.x, g.y)))
    for s in game.active_sheep:
        if not (0 <= s.x < N and 0 <= s.y < N and finite(s.x, s.y)):
            fail("%s: sheep out of range" % where)
    if game.lives < 0 or game.score < 0:
        fail("%s: lives/score negative" % where)


def check_level(game, where):
    lv = game.level
    d = bfs_dist(lv.blocked, lv.start)
    if lv.door_cell not in d:
        fail("%s: house door unreachable from start" % where)
    dd = bfs_dist(lv.blocked, lv.door_cell)
    if dd.get(lv.start) != max(dd.values()):
        fail("%s: start is not the farthest cell from home" % where)
    if lv.start in lv.blocked or lv.start in lv.trough_set:
        fail("%s: start cell is blocked" % where)
    for b in game.bones:
        if b["cell"] in lv.blocked:
            fail("%s: bone inside an obstacle" % where)


def run(seed, level, seconds):
    game, screen = drive.boot(seed)
    keys = drive.Keys()
    where = "seed %d L%d" % (seed, level)
    # title demo runs on its own
    for _ in range(120):
        game.update(DT, keys)
        game.draw()
    game.start_level(level)
    check_level(game, where)
    game.state = "play"
    game.autoplay = True
    game.iris = 1.0
    worst = 0.0
    t_end = int(seconds / DT)
    for i in range(t_end):
        t0 = time.perf_counter()
        game.update(DT, keys)
        game.draw()
        worst = max(worst, time.perf_counter() - t0)
        if game.state == "play":
            check_world(game, where + " t=%.1f" % (i * DT))
        if game.state in ("results", "gameover"):
            break
        if len(fails) > 5:
            return
    # pause and resume
    if game.state == "play":
        game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))
        assert game.state == "paused", game.state
        game.update(DT, keys)
        game.draw()
        game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))
    print("%s: %-8s after %5.1fs  score %5d  lives %d  bones %d  worst frame %.0f ms" % (
        where, game.state, i * DT, game.score, game.lives, game.bones_got, worst * 1000))


def run_states(seed):
    """Every screen: title -> intro -> play -> home -> results -> next level; and game over."""
    game, screen = drive.boot(seed)
    keys = drive.Keys()
    ev = lambda k: game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k))  # noqa: E731

    def frames(n):
        for _ in range(n):
            game.update(DT, keys)
            game.draw()
    frames(60)
    ev(pygame.K_RETURN)
    if game.state != "intro":
        fail("Enter on title did not start the intro (%s)" % game.state)
    frames(150)
    if game.state != "play":
        fail("intro did not lead to play (%s)" % game.state)
    p = game.puppy
    p._shift(*(lambda d: (d[0], d[1]))((
        (game.level.door_pos[0] - p.x + N / 2) % N - N / 2,
        (game.level.door_pos[1] - p.y + N / 2) % N - N / 2)))
    frames(5)
    if game.state not in ("home", "results"):
        fail("reaching the door did not trigger home (%s)" % game.state)
    frames(300)
    if game.state != "results":
        fail("home did not lead to results (%s)" % game.state)
    ev(pygame.K_RETURN)
    if game.state != "intro" or game.level_num != 2:
        fail("results -> next level failed (%s, level %d)" % (game.state, game.level_num))
    frames(150)
    game.lives = 1
    cat = game.cats[0]
    game.puppy.invuln = 0
    game._caught(cat)
    if game.state != "gameover":
        fail("losing the last life did not end the game (%s)" % game.state)
    frames(120)
    ev(pygame.K_RETURN)
    if game.state != "title":
        fail("Enter on game over did not return to the title (%s)" % game.state)
    frames(30)
    print("seed %d: all screens OK" % seed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--levels", default="1-6")
    ap.add_argument("--seconds", type=float, default=60)
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.levels.split("-"))
    for seed in range(a.seeds):
        run_states(100 + seed)
        for level in range(lo, hi + 1):
            run(100 + seed, level, a.seconds)
    print("\n%s" % ("ALL OK" if not fails else "%d FAILURES" % len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
