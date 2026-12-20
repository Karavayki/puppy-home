#!/usr/bin/env python3
"""Puppy Finds Home - guide a lost puppy through the garden to its house.

Arrows / WASD move, Space barks (stuns nearby cats), hide in tall grass,
P pauses, F11 fullscreen, F3 shows performance, Esc quits from the title.
"""
import os
import sys
import time

import pygame

from pup import bake, gfx
from pup.game import SH, SW, Game


def loading_screen(screen):
    """Paint the sprites (first launch only) while showing progress."""
    clock = pygame.time.Clock()
    text = gfx.Text()
    run_frames = []
    state = {"last": 0.0}

    def progress(done, total, task, img):
        if task[0] == "puppy" and task[1] == "run" and task[3] == 1:
            run_frames.append(gfx.from_rgba(img))
        now = time.perf_counter()
        if now - state["last"] < 1 / 30 and done < total:
            return
        state["last"] = now
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
        screen.fill((34, 28, 50))
        text.blit(screen, "Puppy Finds Home", 48, (SW // 2, SH // 2 - 120), color=(255, 214, 90), ow=3)
        text.blit(screen, "Painting the puppy, the cats and the garden (first launch only)...", 16,
                  (SW // 2, SH // 2 - 66), color=(220, 214, 240))
        w = 520
        x0, y0 = SW // 2 - w // 2, SH // 2 + 40
        pygame.draw.rect(screen, (20, 16, 30), (x0 - 4, y0 - 4, w + 8, 26), border_radius=13)
        pygame.draw.rect(screen, (255, 196, 90), (x0, y0, int(w * done / total), 18), border_radius=9)
        if run_frames:
            f = run_frames[int(now * 12) % len(run_frames)]
            screen.blit(f, (x0 + int(w * done / total) - 42, y0 - 74))
        text.blit(screen, "%d%%" % int(100 * done / total), 16, (SW // 2, y0 + 44))
        pygame.display.flip()
        clock.tick(240)

    screen.fill((34, 28, 50))
    text.blit(screen, "Loading...", 24, (SW // 2, SH // 2))
    pygame.display.flip()
    return bake.load_or_bake(progress)


def parse_args():
    import argparse
    ap = argparse.ArgumentParser(description="Puppy Finds Home")
    ap.add_argument("--fullscreen", action="store_true", help="start in fullscreen")
    ap.add_argument("--bench", type=float, default=0, help="autoplay for N seconds and print frame stats")
    ap.add_argument("--level", type=int, default=1, help="level for --bench")
    ap.add_argument("--no-vsync", action="store_true")
    return ap.parse_args()


def main():
    args = parse_args()
    pygame.init()
    pygame.display.set_caption("Puppy Finds Home")
    flags = pygame.SCALED | (pygame.FULLSCREEN if args.fullscreen else 0)
    try:
        screen = pygame.display.set_mode((SW, SH), flags, vsync=0 if args.no_vsync else 1)
    except pygame.error:
        screen = pygame.display.set_mode((SW, SH), flags)
    pygame.key.set_repeat()
    baked = loading_screen(screen)
    bank = gfx.SpriteBank(baked)
    game = Game(screen, bank)
    clock = pygame.time.Clock()
    upd_ms = draw_ms = 0.0
    bench = []
    if args.bench:
        game.start_level(args.level)
        game.state = "play"
        game.autoplay = True
        bench_end = time.perf_counter() + args.bench
    last = time.perf_counter()
    while True:
        if args.bench:
            now = time.perf_counter()
            bench.append((now - last) * 1000)
            last = now
            if game.state != "play":
                game.start_level(args.level)
                game.state = "play"
            if now > bench_end:
                v = sorted(bench[30:])
                print("frames %d  mean %.2fms (%.1f fps)  p95 %.2fms  max %.2fms  >20ms: %.1f%%  "
                      "upd %.2fms draw %.2fms" % (len(v), sum(v) / len(v), 1000 / (sum(v) / len(v)),
                                                  v[int(len(v) * .95)], v[-1],
                                                  100 * sum(1 for x in v if x > 20) / len(v), upd_ms, draw_ms))
                pygame.quit()
                return
        dt = min(clock.tick(60) / 1000.0, 1 / 20)
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                pygame.quit()
                return
            if e.type == pygame.KEYDOWN:
                if e.key == pygame.K_F11:
                    pygame.display.toggle_fullscreen()
                    continue
                if e.key == pygame.K_ESCAPE and game.state == "title":
                    pygame.quit()
                    return
            game.handle_event(e)
        t0 = time.perf_counter()
        game.update(dt, pygame.key.get_pressed())
        t1 = time.perf_counter()
        game.draw()
        t2 = time.perf_counter()
        upd_ms += ((t1 - t0) * 1000 - upd_ms) * 0.05
        draw_ms += ((t2 - t1) * 1000 - draw_ms) * 0.05
        game.perf = [upd_ms, draw_ms, clock.get_fps()]
        pygame.display.flip()


if __name__ == "__main__":
    main()
