"""Offline sprite painter.

Characters and props are described as a handful of soft 3D shapes (ellipsoids and
small convex solids). At load time this module paints them, from the fixed
isometric viewpoint, into ordinary RGBA images: shaded, outlined and
anti-aliased. The game itself only ever blits those finished images; nothing here
runs during play.
"""
import math

import numpy as np

# ---------------------------------------------------------------------------
# Isometric viewpoint (2:1 dimetric). One world unit = one map tile.
# World axes: +x -> screen right-down, +y -> screen left-down, +z -> up.
# ---------------------------------------------------------------------------
ELEV = math.radians(30.0)
SCALE = 48.0 * math.sqrt(2.0)            # px per world unit (tile 96x48)
_h = np.array([1.0, 1.0, 0.0]) / math.sqrt(2.0)   # horizontal, toward viewer
_z = np.array([0.0, 0.0, 1.0])
CAM_R = np.array([1.0, -1.0, 0.0]) / math.sqrt(2.0)
CAM_U = -math.sin(ELEV) * _h + math.cos(ELEV) * _z
CAM_F = -math.cos(ELEV) * _h - math.sin(ELEV) * _z
CAM = np.stack([CAM_R, -CAM_U, CAM_F])   # world -> camera (x right, y down, z depth)
VIEW = -CAM_F                            # direction toward the viewer

LIGHT = -0.55 * CAM_R + 0.30 * _h + 0.85 * _z
LIGHT /= np.linalg.norm(LIGHT)
HALF = LIGHT + VIEW
HALF /= np.linalg.norm(HALF)
SKY = np.array([0.80, 0.86, 1.00])
GROUND = np.array([0.55, 0.50, 0.38])


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


# ---------------------------------------------------------------------------
# Materials: colour plus optional pattern function painted in model space.
# ---------------------------------------------------------------------------
class Mat:
    def __init__(self, color, spec=0.0, power=24.0, rim=0.18, emissive=0.0,
                 fur=0.06, pattern=None, outline=True):
        self.color = np.array(color, dtype=np.float32) / 255.0
        self.spec = spec
        self.power = power
        self.rim = rim
        self.emissive = emissive
        self.fur = fur
        self.pattern = pattern       # f(model_pts, local_pts, normals) -> rgb (N,3) in 0..1
        self.outline = outline


class Ellipsoid:
    def __init__(self, center, radii, mat, rot=None):
        self.center = np.asarray(center, dtype=np.float64)
        self.radii = np.asarray(radii, dtype=np.float64)
        self.rot = np.eye(3) if rot is None else np.asarray(rot, dtype=np.float64)
        self.mat = mat


class Convex:
    """Convex solid given by its vertices and faces (vertex index lists)."""

    def __init__(self, verts, faces, mat):
        self.verts = np.asarray(verts, dtype=np.float64)
        self.mat = mat
        centroid = self.verts.mean(axis=0)
        planes = []
        for f in faces:
            a, b, c = self.verts[f[0]], self.verts[f[1]], self.verts[f[2]]
            n = np.cross(b - a, c - a)
            n /= np.linalg.norm(n)
            if np.dot(n, a - centroid) < 0:
                n = -n
            planes.append((n, float(np.dot(n, a))))
        self.normals = np.array([p[0] for p in planes])
        self.offsets = np.array([p[1] for p in planes])
        self.center = centroid


def box(center, half, mat, rot=None):
    cx, cy, cz = center
    hx, hy, hz = half
    r = np.eye(3) if rot is None else rot
    corners = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                corners.append(np.array(center) + r @ np.array([sx * hx, sy * hy, sz * hz]))
    faces = [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]]
    return Convex(corners, faces, mat)


def tetra(points, mat):
    return Convex(points, [[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]], mat)


def prism(verts6, mat):
    """Triangular prism: verts 0-2 one end, 3-5 the other end."""
    faces = [[0, 1, 2], [3, 4, 5], [0, 1, 4, 3], [1, 2, 5, 4], [0, 2, 5, 3]]
    return Convex(verts6, faces, mat)


def transform(prims, rot, offset=(0, 0, 0)):
    """Rotate (about origin) and move a list of prims; returns new prims."""
    off = np.asarray(offset, dtype=np.float64)
    out = []
    for p in prims:
        if isinstance(p, Ellipsoid):
            out.append(Ellipsoid(rot @ p.center + off, p.radii, p.mat, rot @ p.rot))
        else:
            q = Convex.__new__(Convex)
            q.verts = p.verts @ rot.T + off
            q.mat = p.mat
            q.normals = p.normals @ rot.T
            q.offsets = p.offsets + q.normals @ off
            q.center = rot @ p.center + off
            out.append(q)
    return out


def scale(prims, k):
    """Uniformly scale prims about the origin."""
    out = []
    for p in prims:
        if isinstance(p, Ellipsoid):
            out.append(Ellipsoid(p.center * k, p.radii * k, p.mat, p.rot))
        else:
            q = Convex.__new__(Convex)
            q.verts = p.verts * k
            q.mat = p.mat
            q.normals = p.normals
            q.offsets = p.offsets * k
            q.center = p.center * k
            out.append(q)
    return out


# ---------------------------------------------------------------------------
# Cheap smooth pseudo-noise (sum of random plane waves): good for fur/leaf grain.
# ---------------------------------------------------------------------------
_rng = np.random.default_rng(7)
_WAVES = _rng.normal(size=(7, 3))
_PHASE = _rng.uniform(0, 6.283, size=7)


def wave_noise(p, freq):
    acc = np.zeros(len(p), dtype=np.float64)
    for k, ph in zip(_WAVES, _PHASE):
        acc += np.sin((p @ k) * freq + ph)
    return acc / len(_WAVES) * 1.6     # roughly -1..1


# ---------------------------------------------------------------------------
# Painter
# ---------------------------------------------------------------------------
def paint(prims, size, anchor, yaw=0.0, ss=2, outline=(46, 30, 30), outline_px=1,
          inner_lines=True, model_rot=None):
    """Paint prims into an RGBA uint8 array of shape (h, w, 4).

    size: (w, h) of the final sprite in pixels.  anchor: final-pixel position of
    the model origin (feet).  yaw: model rotation about z (0 = facing +x).
    """
    w, h = size
    W, H = w * ss, h * ss
    px_scale = SCALE * ss
    ax, ay = anchor[0] * ss, anchor[1] * ss
    yaw_m = rot_z(yaw) if model_rot is None else model_rot
    to_model = yaw_m.T                        # world -> model

    depth = np.full((H, W), np.inf)
    pid = np.full((H, W), -1, dtype=np.int32)
    nrm = np.zeros((H, W, 3))
    loc = np.zeros((H, W, 3))

    for i, prim in enumerate(prims):
        if isinstance(prim, Ellipsoid):
            M = yaw_m @ prim.rot
            cw = yaw_m @ prim.center
            cc = CAM @ cw
            Q = CAM @ M
            A = Q @ np.diag(1.0 / prim.radii ** 2) @ Q.T
            B = Q @ np.diag(prim.radii ** 2) @ Q.T
            hx, hy = math.sqrt(B[0, 0]), math.sqrt(B[1, 1])
            x0 = max(0, int((cc[0] - hx) * px_scale + ax) - 1)
            x1 = min(W, int((cc[0] + hx) * px_scale + ax) + 2)
            y0 = max(0, int((cc[1] - hy) * px_scale + ay) - 1)
            y1 = min(H, int((cc[1] + hy) * px_scale + ay) + 2)
            if x0 >= x1 or y0 >= y1:
                continue
            xs = (np.arange(x0, x1) + 0.5 - ax) / px_scale
            ys = (np.arange(y0, y1) + 0.5 - ay) / px_scale
            cx, cy = np.meshgrid(xs, ys)
            du, dv = cx - cc[0], cy - cc[1]
            a = A[2, 2]
            b = A[0, 2] * du + A[1, 2] * dv
            c = A[0, 0] * du * du + 2 * A[0, 1] * du * dv + A[1, 1] * dv * dv - 1.0
            disc = b * b - a * c
            hit = disc >= 0
            if not hit.any():
                continue
            dview = depth[y0:y1, x0:x1]
            zq_all = (-b - np.sqrt(np.maximum(disc, 0))) / a
            win = hit & (cc[2] + zq_all < dview)
            if not win.any():
                continue
            du, dv, zq = du[win], dv[win], zq_all[win]
            g = np.stack([A[0, 0] * du + A[0, 1] * dv + A[0, 2] * zq,
                          A[1, 0] * du + A[1, 1] * dv + A[1, 2] * zq,
                          A[2, 0] * du + A[2, 1] * dv + A[2, 2] * zq], axis=-1)
            g /= np.linalg.norm(g, axis=-1, keepdims=True) + 1e-12
            d = cc[2] + zq
            pc = np.stack([cx[win], cy[win], d], axis=-1)
            pw = pc @ CAM                      # camera -> world point
            dview[win] = d
            pid[y0:y1, x0:x1][win] = i
            nrm[y0:y1, x0:x1][win] = g @ CAM   # camera -> world normal
            loc[y0:y1, x0:x1][win] = ((pw - cw) @ M) / prim.radii
        else:
            vw = prim.verts @ yaw_m.T
            vc = vw @ CAM.T
            x0 = max(0, int(vc[:, 0].min() * px_scale + ax) - 1)
            x1 = min(W, int(vc[:, 0].max() * px_scale + ax) + 2)
            y0 = max(0, int(vc[:, 1].min() * px_scale + ay) - 1)
            y1 = min(H, int(vc[:, 1].max() * px_scale + ay) + 2)
            if x0 >= x1 or y0 >= y1:
                continue
            nwld = prim.normals @ yaw_m.T
            ncam = nwld @ CAM.T
            offs = prim.offsets                 # rotation about origin keeps offsets
            xs = (np.arange(x0, x1) + 0.5 - ax) / px_scale
            ys = (np.arange(y0, y1) + 0.5 - ay) / px_scale
            cx, cy = np.meshgrid(xs, ys)
            entry = np.full(cx.shape, -np.inf)
            exitv = np.full(cx.shape, np.inf)
            enorm = np.zeros(cx.shape, dtype=np.int32)
            ok = np.ones(cx.shape, dtype=bool)
            for k in range(len(offs)):
                n = ncam[k]
                rhs = offs[k] - (n[0] * cx + n[1] * cy)
                if abs(n[2]) < 1e-9:
                    ok &= rhs >= 0
                elif n[2] > 0:
                    exitv = np.minimum(exitv, rhs / n[2])
                else:
                    t = rhs / n[2]
                    better = t > entry
                    entry = np.where(better, t, entry)
                    enorm = np.where(better, k, enorm)
            hit = ok & (entry <= exitv) & np.isfinite(entry)
            win = hit & (entry < depth[y0:y1, x0:x1])
            if not win.any():
                continue
            d = entry[win]
            pc = np.stack([cx[win], cy[win], d], axis=-1)
            pw = pc @ CAM
            cw = yaw_m @ prim.center
            depth[y0:y1, x0:x1][win] = d
            pid[y0:y1, x0:x1][win] = i
            nrm[y0:y1, x0:x1][win] = nwld[enorm[win]]
            loc[y0:y1, x0:x1][win] = pw - cw

    # --- shading -----------------------------------------------------------
    rgb = np.zeros((H, W, 3))
    covered = pid >= 0
    # model-space points (pattern painting stays glued to the model when it turns)
    ys_all, xs_all = np.nonzero(covered)
    if len(xs_all):
        cxv = (xs_all + 0.5 - ax) / px_scale
        cyv = (ys_all + 0.5 - ay) / px_scale
        pc = np.stack([cxv, cyv, depth[ys_all, xs_all]], axis=-1)
        model_pts = (pc @ CAM) @ to_model.T
        n = nrm[ys_all, xs_all]
        lcl = loc[ys_all, xs_all]
        ids = pid[ys_all, xs_all]
        col = np.zeros((len(ids), 3))
        spec_k = np.zeros(len(ids))
        power = np.ones(len(ids))
        rim_k = np.zeros(len(ids))
        emis = np.zeros(len(ids))
        mats = []
        mat_index = {}
        prim_to_mat = np.zeros(len(prims), dtype=np.int32)
        for k, pr in enumerate(prims):
            key = id(pr.mat)
            if key not in mat_index:
                mat_index[key] = len(mats)
                mats.append(pr.mat)
            prim_to_mat[k] = mat_index[key]
        mids = prim_to_mat[ids]
        for mi in np.unique(mids):
            sel = mids == mi
            m = mats[mi]
            if m.pattern is not None:
                c = m.pattern(model_pts[sel], lcl[sel], n[sel])
            else:
                c = np.broadcast_to(m.color, (sel.sum(), 3)).copy()
            if m.fur:
                c = c * (1.0 + m.fur * wave_noise(model_pts[sel], 70.0))[:, None]
            col[sel] = c
            spec_k[sel] = m.spec
            power[sel] = m.power
            rim_k[sel] = m.rim
            emis[sel] = m.emissive
        ndl = n @ LIGHT
        diff = np.clip((ndl + 0.45) / 1.45, 0, 1)
        diff = diff * diff * (3 - 2 * diff)            # soft, slightly toony ramp
        hemi = n[:, 2] * 0.5 + 0.5
        amb = GROUND[None] * (1 - hemi[:, None]) + SKY[None] * hemi[:, None]
        # ground contact occlusion
        ao = np.clip(model_pts[:, 2] / 0.12, 0.55, 1.0)[:, None]
        light = amb * 0.48 * ao + np.array([1.0, 0.96, 0.88])[None] * (diff[:, None] * 0.72)
        ndv = np.clip(n @ VIEW, 0, 1)
        rim = (1 - ndv) ** 3 * rim_k
        spec = spec_k * np.clip(n @ HALF, 0, 1) ** power
        shaded = col * light + rim[:, None] * np.array([1.0, 0.97, 0.9]) + spec[:, None]
        shaded = shaded * (1 - emis[:, None]) + col * emis[:, None]
        rgb[ys_all, xs_all] = shaded

    alpha = covered.astype(np.float64)

    # inner lines where depth jumps (head over body, legs over belly ...)
    if inner_lines and len(xs_all):
        dz = np.where(covered, depth, 1e3)
        jump = np.zeros_like(covered)
        thr = 0.06
        for sy, sx in ((0, ss), (ss, 0), (0, -ss), (-ss, 0)):
            sh = np.roll(np.roll(dz, sy, axis=0), sx, axis=1)
            jump |= covered & (sh - dz > thr) & (sh < 1e2)
        line_ok = np.zeros_like(covered)
        lo = np.array([prims[i].mat.outline for i in range(len(prims))] + [False])
        line_ok = lo[pid]
        jump &= line_ok
        oc = np.array(outline) / 255.0
        rgb[jump] = rgb[jump] * 0.35 + oc * 0.65

    # silhouette outline
    if outline_px > 0:
        r = outline_px * ss
        grown = covered.copy()
        for sy in range(-r, r + 1):
            for sx in range(-r, r + 1):
                if sx * sx + sy * sy <= r * r + 1:
                    grown |= np.roll(np.roll(covered, sy, axis=0), sx, axis=1)
        ring = grown & ~covered
        rgb[ring] = np.array(outline) / 255.0
        alpha[ring] = 0.92

    rgb = np.clip(rgb, 0, 1)
    # downsample with premultiplied alpha
    pre = rgb * alpha[..., None]
    pre = pre.reshape(h, ss, w, ss, 3).mean(axis=(1, 3))
    al = alpha.reshape(h, ss, w, ss).mean(axis=(1, 3))
    out_rgb = np.where(al[..., None] > 0, pre / np.maximum(al[..., None], 1e-6), 0)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = np.clip(out_rgb * 255 + 0.5, 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(al * 255 + 0.5, 0, 255).astype(np.uint8)
    return out


def project(p):
    """World point -> screen pixel offset at 1x (relative to world origin)."""
    c = CAM @ np.asarray(p, dtype=np.float64)
    return c[0] * SCALE, c[1] * SCALE
