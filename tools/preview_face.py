import math, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PIL import Image
from pup import models, render3d
out = sys.argv[1]; kind = sys.argv[2] if len(sys.argv) > 2 else "puppy"
frames = []
for k in (0, 1, 2, 7):
    if kind == "puppy":
        prims = models.puppy("idle", 0.0)
    else:
        prims = models.cat(models.COATS[int(kind)].mats(), "walk", 0.2)
    frames.append(render3d.paint(prims, (90, 90), (45, 72), yaw=k * math.pi / 4))
img = np.concatenate(frames, axis=1)
bg = np.zeros((*img.shape[:2], 3), np.uint8); bg[:] = (120, 176, 96)
a = img[..., 3:4] / 255.0
comp = (img[..., :3] * a + bg * (1 - a)).astype(np.uint8)
Image.fromarray(comp).resize((comp.shape[1] * 3, comp.shape[0] * 3), Image.NEAREST).save(out)
