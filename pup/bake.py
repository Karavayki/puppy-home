"""Bake every sprite (8 directions x animation frames) once and cache to disk.

First launch paints ~1200 sprites using all CPU cores (about half a minute on a
Raspberry Pi 400); later launches load the cached atlas in a fraction of a second.
"""
import hashlib
import math
import os
import json
from multiprocessing import Pool

import numpy as np

from . import models, render3d

DIRS = 8
CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "puppy-home")

PUPPY_CANVAS = ((84, 84), (42, 66))
CAT_CANVAS = ((100, 88), (50, 68))
POSES_PUPPY = {          # pose: (frames, kwargs per frame)
    "run": 8, "idle": 8, "sit": 4, "happy": 6, "bark": 1, "hurt": 1,
}
PIG_CANVAS = ((110, 90), (55, 66))
SHEEP_CANVAS = ((110, 96), (55, 72))
POSES_SHEEP = {"walk": 6, "graze": 4, "stand": 2, "boing": 4}
POSES_PIG = {"walk": 6, "stand": 2, "eat": 4, "sleep": 2}
POSES_CAT = {"walk": 8, "run": 6, "sit": 4, "sleep": 2, "alert": 2, "stunned": 2}

PROPS = {
    "bush": (4, (110, 100), (55, 74)),
    "tree": (3, (150, 190), (75, 160)),
    "rock": (3, (96, 76), (48, 54)),
    "house": (2, (240, 230), (120, 162)),
    "trough": (1, (120, 90), (60, 56)),
}


def _source_hash():
    h = hashlib.sha1()
    here = os.path.dirname(__file__)
    for f in ("render3d.py", "models.py", "bake.py"):
        with open(os.path.join(here, f), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()[:12]


def _puppy_kwargs(pose, f, n):
    phase = f / n
    kw = dict(pose=pose, phase=phase)
    if pose == "idle":
        kw["blink"] = f == 5
        kw["tilt"] = 0.18 * math.sin(phase * 2 * math.pi) if f in (2, 3, 4) else 0.0
    if pose == "sit":
        kw["blink"] = f == 3
        kw["tilt"] = 0.22 if f in (1, 2) else 0.0
        kw["mouth"] = f in (1, 2)
    if pose == "run":
        kw["mouth"] = True
    return kw


def _task_list():
    tasks = []
    # puppy run first so the loading screen can show it running
    order = ["run"] + [p for p in POSES_PUPPY if p != "run"]
    for pose in order:
        n = POSES_PUPPY[pose]
        for f in range(n):
            for d in range(DIRS):
                tasks.append(("puppy", pose, f, d))
    for ci in range(len(models.COATS)):
        for pose, n in POSES_CAT.items():
            for f in range(n):
                for d in range(DIRS):
                    tasks.append(("cat%d" % ci, pose, f, d))
    for pose, n in POSES_PIG.items():
        for f in range(n):
            for d in range(DIRS):
                tasks.append(("pig", pose, f, d))
    for pose, n in POSES_SHEEP.items():
        for f in range(n):
            for d in range(DIRS):
                tasks.append(("sheep", pose, f, d))
    for d in range(DIRS):
        tasks.append(("bone", "spin", 0, d))
    for name, (variants, _, _) in PROPS.items():
        for v in range(variants):
            tasks.append((name, "static", v, 0))
    return tasks


def _render(task):
    name, pose, f, d = task
    yaw = d * 2 * math.pi / DIRS
    meta = {}
    if name == "puppy":
        n = POSES_PUPPY[pose]
        prims = models.puppy(**_puppy_kwargs(pose, f, n))
        size, anchor = PUPPY_CANVAS
    elif name.startswith("cat"):
        coat = models.COATS[int(name[3:])]
        mats = coat.mats()
        n = POSES_CAT[pose]
        blink = pose == "sit" and f == 3
        prims = models.cat(mats, pose, f / n, blink=blink)
        size, anchor = CAT_CANVAS
        # eye positions for night-time eye glow
        eyes = [p.center for p in prims if p.mat is mats["eye"]]
        meta["eyes"] = [tuple(np.round(np.array(render3d.project(render3d.rot_z(yaw) @ e)), 1)) for e in eyes]
    elif name == "pig":
        prims = models.scale(models.pig(pose, f / POSES_PIG[pose]), 1.1)
        size, anchor = PIG_CANVAS
    elif name == "sheep":
        prims = models.scale(models.sheep(pose, f / POSES_SHEEP[pose]), 1.15)
        size, anchor = SHEEP_CANVAS
    elif name == "bone":
        prims = models.bone()
        size, anchor = (48, 40), (24, 28)
    else:
        variants, size, anchor = PROPS[name]
        if name == "bush":
            prims = models.bush(100 + f)
        elif name == "tree":
            prims = models.tree(200 + f)
        elif name == "trough":
            prims = models.trough()
        elif name == "rock":
            prims = models.rock(300 + f)
        else:
            prims = models.house(door_open=f == 1)
        yaw = 0.0
    img = render3d.paint(prims, size, anchor, yaw=yaw)
    return task, img, anchor, meta


def _save_cache(path, out):
    """All sprites packed into one flat uint8 buffer + a JSON index of shapes/offsets
    (no pickle: loading the cache never runs code)."""
    keys = list(out)
    index, off = [], 0
    for k in keys:
        img = out[k][0]
        index.append(dict(task=list(k), anchor=list(out[k][1]), meta=_jsonable(out[k][2]),
                          shape=list(img.shape), off=off))
        off += img.size
    buf = np.concatenate([np.ascontiguousarray(out[k][0], dtype=np.uint8).ravel() for k in keys])
    tmp = path + ".tmp.npz"
    np.savez(tmp, index=np.array(json.dumps(index)), pixels=buf)
    os.replace(tmp, path)


def _jsonable(meta):
    return {k: [[float(c) for c in pt] for pt in v] if k == "eyes" else v for k, v in meta.items()}


def _load_cache(path):
    out = {}
    with np.load(path, allow_pickle=False) as z:
        index = json.loads(str(z["index"]))
        buf = z["pixels"]
    for rec in index:
        shape = tuple(rec["shape"])
        n = int(np.prod(shape))
        img = buf[rec["off"]:rec["off"] + n].reshape(shape)
        meta = {k: [tuple(pt) for pt in v] if k == "eyes" else v for k, v in rec["meta"].items()}
        out[tuple(rec["task"])] = (img, tuple(rec["anchor"]), meta)
    return out


def load_or_bake(progress=None, workers=None):
    """Return dict task -> (rgba array, anchor, meta). progress(done, total, task, img)."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, "sprites-%s.npz" % _source_hash())
    if os.path.exists(path):
        try:
            return _load_cache(path)
        except Exception:
            pass
    tasks = _task_list()
    out = {}
    workers = workers or max(1, min(4, os.cpu_count() or 1))
    pool = Pool(workers)
    try:
        for i, (task, img, anchor, meta) in enumerate(pool.imap(_render, tasks, chunksize=4)):
            out[task] = (img, anchor, meta)
            if progress:
                progress(i + 1, len(tasks), task, img)
        pool.close()
        pool.join()
    except BaseException:
        pool.terminate()
        raise
    _save_cache(path, out)
    # drop stale caches from older art versions
    for f in os.listdir(CACHE_DIR):
        if f.startswith("sprites-") and os.path.join(CACHE_DIR, f) != path:
            try:
                os.remove(os.path.join(CACHE_DIR, f))
            except OSError:
                pass
    return out
