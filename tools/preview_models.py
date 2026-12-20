"""Render character turnarounds into a contact sheet PNG (for art review)."""
import math, sys, time, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PIL import Image
from pup import models, render3d

out = sys.argv[1] if len(sys.argv) > 1 else "preview.png"
what = sys.argv[2] if len(sys.argv) > 2 else "all"
zoom = 3
rows = []
t0 = time.perf_counter(); n = 0
def sheet(prim_fn, size, anchor):
    global n
    row = []
    for k in range(8):
        yaw = k * math.pi / 4
        row.append(render3d.paint(prim_fn(), size, anchor, yaw=yaw)); n += 1
    return np.concatenate(row, axis=1)
if what in ("all", "puppy"):
    rows.append(sheet(lambda: models.puppy("idle", 0.0), (80, 80), (40, 64)))
    rows.append(sheet(lambda: models.puppy("run", 0.25), (80, 80), (40, 64)))
    rows.append(sheet(lambda: models.puppy("sit", 0.0), (80, 80), (40, 64)))
    rows.append(sheet(lambda: models.puppy("happy", 0.25), (80, 80), (40, 64)))
if what in ("all", "cat"):
    for i, coat in enumerate(models.COATS[:6]):
        mats = coat.mats()
        pose = ["walk", "run", "sit", "alert", "sleep", "walk"][i]
        rows.append(sheet(lambda: models.cat(mats, pose, 0.2), (80, 80), (40, 64)))
dt = time.perf_counter() - t0
img = np.concatenate(rows, axis=0)
bg = np.zeros((*img.shape[:2], 3), np.uint8); bg[:] = (120, 176, 96)
a = img[..., 3:4] / 255.0
comp = (img[..., :3] * a + bg * (1 - a)).astype(np.uint8)
Image.fromarray(comp).resize((comp.shape[1] * zoom // 2 * 2 // 2, comp.shape[0] * zoom // 2 * 2 // 2), Image.NEAREST).save(out)
print(f"{n} sprites in {dt:.2f}s ({dt/n*1000:.0f} ms each)")
