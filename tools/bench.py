"""Repeatable headless engine benchmark.

    python3 tools/bench.py [--frames 900] [--levels 1,3,5] [--sections] [--profile OUT]

Runs the autoplay bot with a fixed seed and fixed dt on each level and reports
update/draw/total frame times (mean, p95, p99) plus, with --sections, the time
spent in each drawing stage. Same inputs every run, so numbers are comparable
between optimization steps.
"""
import argparse
import os
import sys
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import drive  # noqa: E402

SECTIONS = ("_blit_ground", "_draw_pond", "_draw_cones", "_draw_scene", "_drawables", "_draw_rings",
            "_draw_cat_ui", "_draw_hud", "_draw_eyes", "_draw_iris", "_draw_banner")


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * q))]


def run_level(level, frames, sections):
    game, screen = drive.boot(11)
    game.start_level(level)
    game.state = "play"
    game.autoplay = True
    game.iris = 1.0
    acc = {}
    if sections:
        def wrap(obj, name, label):
            f = getattr(obj, name)

            def w(*a, **k):
                t = time.process_time()
                r = f(*a, **k)
                acc[label] = acc.get(label, 0.0) + time.process_time() - t
                return r
            setattr(obj, name, w)
        for n in SECTIONS:
            if hasattr(game, n):
                wrap(game, n, n)
        wrap(game.fx, "draw", "fx.draw")
        wrap(game.lighting, "draw", "lighting")
    keys = drive.Keys()
    # warm-up: settle caches, ground chunks, sprite grading
    for _ in range(120):
        game.update(1 / 60, keys)
        game.draw()
    acc.clear()
    upd, drw = [], []
    for _ in range(frames):
        t0 = time.process_time()
        game.update(1 / 60, keys)
        t1 = time.process_time()
        game.draw()
        t2 = time.process_time()
        upd.append((t1 - t0) * 1000)
        drw.append((t2 - t1) * 1000)
        if game.state != "play":            # keep the bot playing the same level
            game.state = "play"
    tot = [a + b for a, b in zip(upd, drw)]
    return dict(level=level, phase=game.phase["name"], upd=upd, drw=drw, tot=tot,
                sec={k: v / frames * 1000 for k, v in acc.items()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=900)
    ap.add_argument("--levels", default="1,3,5")
    ap.add_argument("--sections", action="store_true")
    ap.add_argument("--profile")
    a = ap.parse_args()
    levels = [int(x) for x in a.levels.split(",")]
    if a.profile:
        import cProfile
        import pstats
        pr = cProfile.Profile()
        pr.enable()
    rows = [run_level(L, a.frames, a.sections) for L in levels]
    if a.profile:
        pr.disable()
        pr.dump_stats(a.profile)
        pstats.Stats(a.profile).sort_stats("tottime").print_stats(30)
    allt = []
    for r in rows:
        allt += r["tot"]
        print("L%d %-11s upd %5.2f  draw %5.2f  total %5.2f ms  p95 %5.2f  p99 %5.2f  (%.0f fps)" % (
            r["level"], r["phase"], sum(r["upd"]) / len(r["upd"]), sum(r["drw"]) / len(r["drw"]),
            sum(r["tot"]) / len(r["tot"]), pct(r["tot"], 0.95), pct(r["tot"], 0.99),
            1000 / (sum(r["tot"]) / len(r["tot"]))))
        if r["sec"]:
            print("     " + "  ".join("%s %.2f" % (k.lstrip("_"), v) for k, v in sorted(r["sec"].items(), key=lambda x: -x[1])))
    print("ALL mean %.2f ms  p95 %.2f ms  -> %.0f fps" % (sum(allt) / len(allt), pct(allt, 0.95), 1000 / (sum(allt) / len(allt))))


if __name__ == "__main__":
    main()
