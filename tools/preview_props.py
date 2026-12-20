import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PIL import Image
from pup import bake
out = sys.argv[1]
t = time.perf_counter()
imgs = []
for task in [("bush","static",v,0) for v in range(4)] + [("tree","static",v,0) for v in range(3)] + \
            [("rock","static",v,0) for v in range(3)] + [("house","static",0,0),("house","static",1,0),("bone","spin",0,1)]:
    imgs.append(bake._render(task)[1])
print("props", time.perf_counter() - t)
Hm = max(i.shape[0] for i in imgs)
row = np.concatenate([np.pad(i, ((Hm - i.shape[0], 0), (2, 2), (0, 0))) for i in imgs], axis=1)
bg = np.zeros((*row.shape[:2], 3), np.uint8); bg[:] = (120, 176, 96)
a = row[..., 3:4] / 255.0
comp = (row[..., :3] * a + bg * (1 - a)).astype(np.uint8)
Image.fromarray(comp).resize((comp.shape[1] * 3 // 2, comp.shape[0] * 3 // 2), Image.LANCZOS).save(out)
