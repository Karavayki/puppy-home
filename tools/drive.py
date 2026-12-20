#!/usr/bin/env python3
"""Drive the real game headlessly: scripted keys or the autopilot, with screenshots,
contact sheets, frame timing and gameplay stats.

  python3 tools/drive.py shots OUTDIR             key screens for every time of day
  python3 tools/drive.py play OUTDIR --level 3 --seconds 40 [--every 6]
  python3 tools/drive.py keys OUTDIR              checks keyboard -> movement mapping
  python3 tools/drive.py balance OUTDIR --runs 12 per-level win/catch stats
"""
import argparse
import collections
import math
import os
import statistics
import sys
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import pygame  # noqa: E402

from pup import bake, gfx  # noqa: E402
from pup.game import SH, SW, Game  # noqa: E402

DT = 1 / 60


class Keys:
    """Stand-in for pygame.key.get_pressed()."""

    def __init__(self):
        self.down = set()

    def __getitem__(self, k):
        return k in self.down


def boot(seed=1):
    pygame.init()
    screen = pygame.display.set_mode((SW, SH))
    t = time.perf_counter()
    baked = bake.load_or_bake()
    print("sprites ready in %.1fs (%d sprites)" % (time.perf_counter() - t, len(baked)))
    bank = gfx.SpriteBank(baked)
    return Game(screen, bank, seed=seed), screen


def press(game, key):
    game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key))


def step(game, keys, frames=1, timing=None, shots=None, every=0, out=None, tag="f"):
    for i in range(frames):
        t0 = time.perf_counter()
        game.update(DT, keys)
        t1 = time.perf_counter()
        game.draw()
        t2 = time.perf_counter()
        if timing is not None:
            timing["upd"].append((t1 - t0) * 1000)
            timing["draw"].append((t2 - t1) * 1000)
        if shots is not None and every and i % every == 0:
            shots.append((game.t, game.screen.copy()))


def save(screen, out, name):
    path = os.path.join(out, name)
    pygame.image.save(screen, path)
    return path


def contact_sheet(shots, out, name, cols=4, scale=0.5):
    if not shots:
        return None
    w, h = int(SW * scale), int(SH * scale)
    rows = math.ceil(len(shots) / cols)
    sheet = pygame.Surface((cols * w, rows * h))
    txt = gfx.Text()
    for i, (t, s) in enumerate(shots):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.blit(pygame.transform.smoothscale(s, (w, h)), (x, y))
        txt.blit(sheet, "t=%.1f" % t, 12, (x + 4, y + 4), anchor="topleft", outline=(0, 0, 0), ow=1)
    return save(sheet, out, name)


def report_timing(timing, label=""):
    for k in ("upd", "draw"):
        v = sorted(timing[k])
        if not v:
            continue
        p95 = v[int(len(v) * 0.95)]
        print("  %-5s %s mean %.2fms  p95 %.2fms  max %.2fms" % (k, label, statistics.mean(v), p95, v[-1]))
    tot = [a + b for a, b in zip(timing["upd"], timing["draw"])]
    if tot:
        tot.sort()
        over = sum(1 for x in tot if x > 16.6) / len(tot) * 100
        print("  total mean %.2fms  p95 %.2fms  (%.1f%% of frames over 16.6ms)" %
              (statistics.mean(tot), tot[int(len(tot) * 0.95)], over))


# ---------------------------------------------------------------------------
def cmd_shots(args):
    game, screen = boot(args.seed)
    keys = Keys()
    step(game, keys, 90)
    print(save(screen, args.out, "00_title.png"))
    press(game, pygame.K_RETURN)
    step(game, keys, 30)
    print(save(screen, args.out, "01_intro.png"))
    for lvl in range(1, 6):
        game.start_level(lvl)
        game.state, game.state_t = "play", 0.0
        game.autoplay = True
        timing = collections.defaultdict(list)
        step(game, keys, 60 * 6, timing)
        print(save(screen, args.out, "1%d_level%d_%s.png" % (lvl, lvl, game.phase["name"].replace(" ", ""))))
        report_timing(timing, "L%d" % lvl)
    # results screen
    game.autoplay = False
    game._arrive_home()
    step(game, keys, 60 * 4)
    print(save(screen, args.out, "20_results.png"))
    game.state = "play"
    game.lives = 1
    game.puppy.invuln = 0
    game._caught(game.cats[0])
    step(game, keys, 60 * 2)
    print(save(screen, args.out, "21_gameover.png"))


def cmd_play(args):
    game, screen = boot(args.seed)
    keys = Keys()
    game.start_level(args.level)
    game.score, game.lives = 0, 3
    game.state, game.state_t = "intro", 0.0
    game.autoplay = True
    shots = []
    timing = collections.defaultdict(list)
    frames = int(args.seconds * 60)
    for i in range(frames):
        step(game, keys, 1, timing)
        if i % args.every == 0:
            shots.append((game.t, screen.copy()))
        if game.state == "results" and game.state_t > 1.5:
            break
        if game.state == "gameover" and game.state_t > 1.0:
            break
    print("final state:", game.state, " lives:", game.lives, " score:", game.score)
    for e in game.log:
        print("   ", e)
    report_timing(timing)
    n = args.max_sheet
    if len(shots) > n:
        shots = shots[:: max(1, len(shots) // n)][:n]
    print(contact_sheet(shots, args.out, "play_L%d.png" % args.level))
    print(save(screen, args.out, "play_L%d_last.png" % args.level))


def cmd_keys(args):
    game, screen = boot(args.seed)
    keys = Keys()
    game.start_level(1)
    game.state = "play"
    p = game.puppy
    results = {}
    for name, ks in (("right", [pygame.K_RIGHT]), ("down", [pygame.K_DOWN]), ("left", [pygame.K_LEFT]),
                     ("up", [pygame.K_UP]), ("d", [pygame.K_d])):
        p.vx, p.vy = 0, 0
        game.level.blocked.clear()
        game.level.obstacles.clear()
        game.cats.clear()
        keys.down = set(ks)
        from pup.world import to_screen
        s0 = to_screen(p.ux, p.uy)
        step(game, keys, 30)
        s1 = to_screen(p.ux, p.uy)
        results[name] = (round(s1[0] - s0[0]), round(s1[1] - s0[1]))
    keys.down = set()
    print("screen displacement after 0.5s per key:", results)
    ok = results["right"][0] > 30 and abs(results["right"][1]) < 5 and results["down"][1] > 15 and \
        results["left"][0] < -30 and results["up"][1] < -15 and results["d"] == results["right"]
    print("mapping OK" if ok else "MAPPING WRONG")


def cmd_balance(args):
    game, screen = boot(args.seed)
    keys = Keys()
    for lvl in range(1, args.levels + 1):
        wins = caught_total = 0
        times = []
        for run in range(args.runs):
            game.rng.seed(lvl * 1000 + run)
            game.start_level(lvl)
            game.state, game.state_t = "play", 0.0
            game.lives = 3
            game.autoplay = True
            game.pilot.skill = args.skill
            game.log.clear()
            for i in range(60 * 90):
                game.update(DT, keys)
                if game.state != "play":
                    break
            caught = sum(1 for e in game.log if e[1] == "caught")
            caught_total += caught
            if game.state == "home":
                wins += 1
                times.append(game.level_time)
        print("level %d (%s): home %d/%d, avg catches %.2f, avg time %.1fs" % (
            lvl, game.phase["name"], wins, args.runs, caught_total / args.runs,
            statistics.mean(times) if times else 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["shots", "play", "keys", "balance"])
    ap.add_argument("out")
    ap.add_argument("--level", type=int, default=1)
    ap.add_argument("--seconds", type=float, default=40)
    ap.add_argument("--every", type=int, default=6)
    ap.add_argument("--max-sheet", type=int, default=16)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--levels", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--skill", type=float, default=1.0, help="autopilot danger awareness (balance)")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    globals()["cmd_" + args.cmd](args)


if __name__ == "__main__":
    main()
