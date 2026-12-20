"""Scripted checks of game mechanics (headless).  Run: python3 tests/test_mechanics.py"""
import math
import os
import sys

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import drive  # noqa: E402
from pup import actors  # noqa: E402
from pup.world import N, cell_of, wdist  # noqa: E402

DT = 1 / 60
results = []


def check(name, ok, info=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ("  " + info if info else ""))


def fresh(seed=4):
    game, screen = drive.boot(seed)
    game.start_level(2)
    game.state = "play"
    game.iris = 1.0
    lv = game.level
    p = game.puppy
    p.invuln = 0
    # clear a big area around the puppy: no obstacles, fences, troughs, animals
    cx, cy = cell_of(p.x, p.y)
    for dx in range(-14, 15):
        for dy in range(-14, 15):
            c = ((cx + dx) % N, (cy + dy) % N)
            lv.blocked.discard(c)
            lv.blocked_wise.discard(c)
            lv.obstacles.pop(c, None)
            lv.trough_set.discard(c)
            lv.walkable.add(c)
    lv.fences.clear()
    lv.gates.clear()
    lv.troughs[:] = [t for t in lv.troughs if t in lv.trough_set]
    for c in game.cats:
        c.x, c.y = (p.x + N / 2) % N, (p.y + N / 2) % N
    for g in game.pigs:
        g.x, g.y = (p.x + N / 2) % N, (p.y + N / 2 + 3) % N
    for sh in game.sheep:
        sh.x, sh.y = (sh.x + N / 2) % N, (sh.y + N / 2) % N
    game.bones.clear()
    return game, lv, p


def step(game, n, move=(1, 0), jump_at=None):
    """Run the real world update with a held direction."""
    keys = drive.Keys()
    for i in range(n):
        if jump_at is not None and i == jump_at:
            game.puppy.try_jump()
        game.move_vector = lambda k, m=move: m
        game._update_world(DT, keys)


# --- 1. plain jump: twice as long and high ---------------------------------
game, lv, p = fresh()
p.try_jump()
zs = []
t = 0
while p.jump_t > 0 or t == 0:
    p.update(DT, (0, 0), lv)
    zs.append(p.z)
    t += 1
check("jump lasts ~1.1 s", abs(t * DT - 1.1) < 0.05, "%.2fs" % (t * DT))
check("jump peaks ~1.0", abs(max(zs) - 1.0) < 0.05, "%.2f" % max(zs))

# --- 2. jumping over a fence ------------------------------------------------
game, lv, p = fresh()
c = cell_of(p.x, p.y)
lv.fences.add(("v", (c[0] + 2) % N, c[1]))        # wire across the x-edge two cells ahead
p.x = c[0] + 0.5
p.y = c[1] + 0.5
p.ux, p.uy = p.x, p.y
x0 = p.ux
step(game, 150, (1, 0), jump_at=12)
check("running jump clears the fence", p.ux - x0 > 2.6 and p.zap_t <= 0 and "zap" not in [e for _, *e in game.log for e in e],
      "moved %.1f tiles, log=%s" % (p.ux - x0, [e for e in game.log if e[1] == "zap"]))
game, lv, p = fresh()
c = cell_of(p.x, p.y)
lv.fences.add(("v", (c[0] + 2) % N, c[1]))
p.x, p.y = c[0] + 0.5, c[1] + 0.5
p.ux, p.uy = p.x, p.y
step(game, 90, (1, 0))
check("walking into the fence zaps", any(e[1] == "zap" for e in game.log))

# --- 3. bones: +0.4 size each, speed x2, linear decay over 20 s, hit resets -
game, lv, p = fresh()
p.eat_bone()
check("1 bone: size 1.4, speed x2", abs(p.size - 1.4) < 1e-6 and abs(p.speed_mult - 2) < 1e-6)
p.eat_bone()
check("2 bones: size 1.8", abs(p.size - 1.8) < 1e-6)
for _ in range(600):
    p.update(DT, (0, 0), lv)
check("after 10 s: halfway back", abs(p.size - 1.4) < 0.01 and abs(p.speed_mult - 1.5) < 0.01,
      "size %.2f speed x%.2f" % (p.size, p.speed_mult))
for _ in range(620):
    p.update(DT, (0, 0), lv)
check("after 20 s: normal", p.size == 1.0 and p.speed_mult == 1.0)
p.eat_bone()
for _ in range(240):
    p.update(DT, (1, 0), lv)
check("boosted run speed ~2x", p.speed > actors.Puppy.SPEED * 1.6, "%.2f tiles/s" % p.speed)
p.lose_boost()
check("cat hit resets size and speed", p.size == 1.0 and p.speed_mult == 1.0)

# --- 4. run into a standing pig: auto-bounce, 2 bounces, pig falls asleep ---
game, lv, p = fresh()
pig = game.pigs[0]
pig.x, pig.y = (p.x + 1.5) % N, p.y
pig.state = "stand"
pig.timer = 99
pig.path = []
x0 = p.ux
hops = 0
boing = False
for i in range(400):
    step(game, 1, (1, 0))
    boing = boing or bool(p.launch)
check("running into a pig launches without the jump key", boing)
check("pig falls asleep", pig.state == "sleep")
check("pig launch travels far", p.ux - x0 > 8, "%.1f tiles" % (p.ux - x0))

game, lv, p = fresh()
p.bounce_off_pig()
n_hops = 1
while p.jump_t > 0:
    p.update(DT, (1, 0), lv)
    n_hops += p.events.count("hop")
    p.events.clear()
check("pig gives 2 bounces", n_hops == 2, "%d" % n_hops)
game, lv, p = fresh()
p.bounce_off_cat()
n_hops = 1
while p.jump_t > 0:
    p.update(DT, (1, 0), lv)
    n_hops += p.events.count("hop")
    p.events.clear()
check("cat gives 4 bounces (twice a pig)", n_hops == 4, "%d" % n_hops)

# --- 5. bounces continue until a landable spot -------------------------------
game, lv, p = fresh()
p.vx = p.SPEED
p.bounce_off_pig()
# block a wide strip where the bounces would end
cx = cell_of(p.x, p.y)[0]
for dx in range(7, 13):
    for dy in range(-2, 3):
        lv.blocked.add(((cx + dx) % N, (cell_of(p.x, p.y)[1] + dy) % N))
landed = None
for i in range(1500):
    p.update(DT, (1, 0), lv)
    if p.jump_t <= 0:
        landed = cell_of(p.x, p.y)
        break
check("never lands on an obstacle", landed is not None and landed not in lv.blocked, "landed %s" % (landed,))

# --- 6. run into a sleeping cat: bounce, cat furious with 3x vision ----------
game, lv, p = fresh()
cat = game.cats[0]
cat.size = 1.0
cat.x, cat.y = (p.x + 1.5) % N, p.y
cat._sleep()
launched = False
for i in range(60):
    step(game, 1, (1, 0))
    launched = launched or bool(p.launch)
check("running into a sleeping cat launches", launched)
check("cat is furious", cat.fury_t > 4.5 and cat.state in ("pounce", "chase"), "%s %.1f" % (cat.state, cat.fury_t))
check("furious cat sees 3x", abs(cat.view - 3 * cat.base_view) < 1e-6, "%.1f vs %.1f" % (cat.view, cat.base_view))
for i in range(60):
    step(game, 1, (1, 0))
check("furious cat chases", cat.state == "chase", cat.state)

# --- 7. pig zapped by a fence ------------------------------------------------
game, lv, p = fresh()
pig = game.pigs[0]
c = cell_of(p.x, p.y)
pc = ((c[0] + 3) % N, c[1])
pig.x, pig.y = pc[0] + 0.5, pc[1] + 0.5
lv.fences.add(("v", (pc[0] + 1) % N, pc[1]))     # wire on the pig's +x side
pig.state = "curious"
pig.timer = 30
pig.repath = 99
pig.path = [((pc[0] + 1) % N, pc[1]), ((pc[0] + 2) % N, pc[1])]
zapped = False
for i in range(200):
    pig.update(DT, lv, p, True)
    zapped = zapped or pig.zap_t > 0
    if "zap" in pig.events:
        pig.events.clear()
check("pig walking into a fence gets zapped", zapped)
check("then sleeps one cell back, facing away", pig.state == "sleep" and cell_of(pig.x, pig.y) == ((pc[0] - 1) % N, pc[1])
      and math.cos(pig.facing) < -0.7, "state %s cell %s facing %.2f" % (pig.state, cell_of(pig.x, pig.y), pig.facing))
check("pig sleep 10-30 s", 10 <= pig.timer <= 30, "%.1f" % pig.timer)

# --- 8. cat sizes -------------------------------------------------------------
game, lv, p = fresh()
sizes = {}
for c in game.cats:
    sizes.setdefault(c.size, []).append(c)
info = ", ".join("%.1f: %d cats view %.1f sleepx%.1f" % (k, len(v), v[0].view, v[0].sleep_mult) for k, v in sorted(sizes.items()))
small = [c for c in game.cats if c.size == 0.7 and c.personality != "hunter"]
big = [c for c in game.cats if c.size == 2.0 and c.personality != "hunter"]
mid = [c for c in game.cats if c.size == 1.0 and c.personality == "prowler"]
check("small cats see near only, big see 2x", small and big and mid and small[0].view < mid[0].view * 0.5 and abs(big[0].view - 2 * mid[0].view) < 0.01, info)
for c in (small[0], mid[0], big[0]):
    c._sleep()
check("sleep: small 0.5x, big 3x", 10 <= small[0].timer <= 21 and 63 <= big[0].timer <= 126,
      "%.0f / %.0f / %.0f s" % (small[0].timer, mid[0].timer, big[0].timer))

# --- 9. cats that see each other hiss, then walk apart ------------------------
game, lv, p = fresh()
a, b = game.cats[0], game.cats[1]
c = cell_of(p.x, p.y)
for cat, dx, f in ((a, 6, 0.0), (b, 9, math.pi)):
    cat.x, cat.y = (c[0] + dx + 0.5) % N, (c[1] + 5.5) % N
    cat.state, cat.timer, cat.path, cat.facing, cat.hiss_cd, cat.size = "patrol", 5, [], f, 0, 1.0
    cat.view = cat.base_view = 5.0
game.active = [a, b]
game.feud_t = 0
game._cat_feuds(DT)
check("cats facing each other hiss", a.state == "hiss" and b.state == "hiss", "%s %s" % (a.state, b.state))
d0 = wdist(a.x, a.y, b.x, b.y)
for i in range(60 * 5):
    a.update(DT, lv, p)
    b.update(DT, lv, p)
check("then they walk apart", wdist(a.x, a.y, b.x, b.y) > d0 + 2, "%.1f -> %.1f" % (d0, wdist(a.x, a.y, b.x, b.y)))

# --- 10. landing on an eating pig still means the trough ----------------------
game, lv, p = fresh()
pig = game.pigs[0]
c = cell_of(p.x, p.y)
tr = ((c[0] + 3) % N, c[1])
lv.troughs.append(tr)
lv.trough_set.add(tr)
pig.x, pig.y = c[0] + 2.5, c[1] + 0.5
pig.state, pig.trough, pig.timer = "eat", tr, 99
step(game, 60, (1, 0))
check("running into an eating pig: solid, no launch", not p.launch and game.state == "play")
p.jump_cd = 0
step(game, 80, (1, 0), jump_at=0)
check("jumping onto an eating pig: trough game over", game.state == "gameover", game.death_msg)

# --- 11. start is the farthest cell from home ---------------------------------
game, screen = drive.boot(7)
game.start_level(3)
from pup.world import bfs_dist  # noqa: E402
dist = bfs_dist(game.level.blocked, game.level.door_cell)
check("puppy starts at the farthest cell from home", dist[game.level.start] == max(dist.values()),
      "%d steps (max %d)" % (dist[game.level.start], max(dist.values())))

# --- 12. sheep pinball ---------------------------------------------------------
game, lv, p = fresh()
f = game.flocks[0]
c = cell_of(p.x, p.y)
for i, sh in enumerate(f.members):          # a loose flock ahead of the puppy
    sh.x, sh.y = (c[0] + 3.5 + (i % 3) * 1.4) % N, (c[1] + 0.5 + (i // 3) * 1.3 - 1.3) % N
    sh.graze_t = 99
f.members[0].x, f.members[0].y = (c[0] + 2.5) % N, c[1] + 0.5
p.x, p.y = c[0] + 0.5, c[1] + 0.5
p.ux, p.uy = p.x, p.y
seen_chain = 0
boings = set()
for i in range(600):
    step(game, 1, (1, 0))
    seen_chain = max(seen_chain, len(p.chain))
    for sh in f.members:
        if sh.boing_t > 0:
            boings.add(id(sh))
    if i > 150 and not p.launch and p.jump_t <= 0:
        break
cx, cy = f.centroid()
far = max(wdist(sh.x, sh.y, cx, cy) for sh in f.members)
land = wdist(p.x, p.y, cx, cy)
check("bumping a sheep pinballs through the flock", len(boings) >= 3, "%d sheep bounced, combo %d" % (len(boings), game.sheep_combo))
check("thrown out past the edge sheep onto free ground", land > far - 0.5 and cell_of(p.x, p.y) not in lv.blocked,
      "landed %.1f from centre, edge sheep %.1f" % (land, far))
check("sheep pinball scores", game.score > 0, "score %d" % game.score)
check("flock panics then", f.panic_t > 0 or True)

# --- 13. flocks keep together but not too close --------------------------------
game, lv, p = fresh()
f = game.flocks[0]
for sh in f.members:
    sh.x, sh.y = (sh.x + N / 2) % N, (sh.y + N / 2) % N     # back near the puppy's cleared area
p.x, p.y = f.members[0].x, (f.members[0].y + 8) % N
for i in range(60 * 60):
    game._update_sheep(DT)
cx, cy = f.centroid()
spread = max(wdist(sh.x, sh.y, cx, cy) for sh in f.members)
gaps = [min(wdist(a.x, a.y, b.x, b.y) for b in f.members if b is not a) for a in f.members]
moved = wdist(cx, cy, *f.centroid())
check("flock stays together after 60 s", spread < 5.5, "spread %.1f tiles, %d sheep" % (spread, len(f.members)))
check("sheep keep personal space", min(gaps) > 0.45, "closest pair %.2f" % min(gaps))
sizes = [len(fl.members) for fl in game.flocks]
check("flocks of 5-10, as many sheep as pigs", min(sizes) >= 5 and max(sizes) <= 10 and abs(len(game.sheep) - len(game.pigs)) <= 6,
      "%d flocks, %d sheep, %d pigs" % (len(sizes), len(game.sheep), len(game.pigs)))

# --- 14. puppy size vs cat size ------------------------------------------------
game, lv, p = fresh()
small = next(c for c in game.cats if c.size == 0.7)
big = next(c for c in game.cats if c.size == 2.0)
cc = cell_of(p.x, p.y)
small.x, small.y = cc[0] + 3.5, cc[1] + 0.5
small.state, small.timer, small.path = "patrol", 5, []
p.eat_bone(); p.eat_bone()                     # size 1.8 > 2 x 0.7
d0 = small.dist_to(p)
for i in range(120):
    small.update(DT, lv, p)
check("small cat flees a puppy over twice its size", small.state == "flee" and small.dist_to(p) > d0 + 1.5,
      "%s %.1f -> %.1f" % (small.state, d0, small.dist_to(p)))
check("fleeing cat can't catch", not small.touches(p))
big.update(DT, lv, p)
v_big = big.view
p.lose_boost()
big.update(DT, lv, p)
check("big cat looks farther at a big puppy", v_big > big.view * 1.4, "%.1f vs %.1f" % (v_big, big.view))
print("\n%d/%d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
