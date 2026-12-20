"""Level generation fuzz test: many seeds x levels must all produce playable gardens.

    python3 tests/test_levels.py [--seeds 12] [--levels 1-8]
"""
import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from pup.config import PHASES  # noqa: E402
from pup.world import N, Level, bfs_dist, neighbors4  # noqa: E402


def check(lv):
    errs = []
    d = bfs_dist(lv.blocked, lv.start)
    if lv.door_cell not in d:
        errs.append("door unreachable")
    if lv.door_cell not in bfs_dist(lv.blocked_wise, lv.start):
        errs.append("door unreachable without walking through a trough")
    dd = bfs_dist(lv.blocked, lv.door_cell)
    if dd.get(lv.start) != max(dd.values()):
        errs.append("start not farthest from home")
    if any(b in lv.blocked or b not in d for b in lv.bones):
        errs.append("unreachable or blocked bone")
    if any(t in lv.blocked for t in lv.troughs):
        errs.append("trough on an obstacle")
    for t in lv.troughs:
        if not any(n in d for n in neighbors4(*t)):
            errs.append("trough pigs can't reach")
    if any(c in lv.blocked for c in lv.cat_spawns + lv.pig_spawns):
        errs.append("animal spawned in an obstacle")
    for center, members in lv.flocks:
        if not 5 <= len(members) <= 10 or any(m in lv.blocked for m in members):
            errs.append("bad flock")
    for e in lv.fences:
        k, x, y = e
        if not (0 <= x < N and 0 <= y < N) or k not in "vh":
            errs.append("bad fence edge %r" % (e,))
    if lv.start in lv.trough_set or lv.door_cell in lv.trough_set:
        errs.append("trough on start/door")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=12)
    ap.add_argument("--levels", default="1-8")
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.levels.split("-"))
    bad = 0
    times = []
    for seed in range(a.seeds):
        for L in range(lo, hi + 1):
            t = time.time()
            lv = Level(L, PHASES[(L - 1) % len(PHASES)], random.Random(seed * 1000 + L))
            times.append(time.time() - t)
            errs = check(lv)
            if errs:
                bad += 1
                print("FAIL seed %d L%d: %s" % (seed, L, "; ".join(sorted(set(errs)))))
    print("%d levels, %d bad, generation %.1f s avg / %.1f s max" % (len(times), bad, sum(times) / len(times), max(times)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
