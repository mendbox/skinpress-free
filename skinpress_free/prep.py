# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure numpy rest-data helpers (spec 5.2). No bpy import: runs under system Python."""
import math

import numpy as np


def vertex_area(co, tris):
    """One third of the area of every adjacent triangle, per vertex."""
    a, b, c = co[tris[:, 0]], co[tris[:, 1]], co[tris[:, 2]]
    fa = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    return np.bincount(tris.ravel(), weights=np.repeat(fa / 3.0, 3), minlength=len(co))


def vertex_normals(co, tris):
    """Area-weighted vertex normals (independent of Blender's own)."""
    a, b, c = co[tris[:, 0]], co[tris[:, 1]], co[tris[:, 2]]
    fn = np.cross(b - a, c - a)
    out = np.zeros_like(co, dtype=np.float64)
    for k in range(3):
        for ax in range(3):
            out[:, ax] += np.bincount(tris[:, k], weights=fn[:, ax], minlength=len(co))
    ln = np.linalg.norm(out, axis=1)
    ln[ln == 0] = 1.0
    return out / ln[:, None]


def mean_edge_length(co, edges):
    if len(edges) == 0:
        return 0.0
    return float(np.linalg.norm(co[edges[:, 0]] - co[edges[:, 1]], axis=1).mean())


# ---- round 3: diffusion widths in scene units -> Blur Attribute iteration counts ------------------------------
BLUR_VAR = 0.4          # variance one Blur Attribute iteration adds, in squared edge lengths (valence 4, weight 1)
SHOULDER_SIGMA = 0.5    # width (standard deviation) of the dent shoulder as a share of Smooth
DIR_SIGMA = 0.75        # width over which the push direction is shared, as a share of Smooth
RING_SIGMA = 1.0 / 3.0  # width of the wide field the bulge ring is cut from, as a share of Bulge Width
SHOULDER_SOFTEN = 5.5    # shoulder iterations; below ~3 a leaning object leaves a sharp fold and bumps on the lip
RING_SOFTEN = 2.5
ITER_BUDGET = 3.2e6     # vertices x vector-blur iterations per evaluation (about 28 iterations at 113k vertices)


def blur_iterations(sigma, edge_len):
    """Iterations (float) after which a Blur Attribute has spread by `sigma` scene units: density squared."""
    if edge_len <= 0 or sigma <= 0:
        return 0.0
    return (sigma / edge_len) ** 2 / BLUR_VAR


def ring_peak(ratio, n=400):
    """Peak of (wide blur - narrow blur) of a unit step, widths in the ratio `ratio` (> 1). About 0.2 at 2.4."""
    if ratio <= 1.0001:
        return 0.0
    r2 = math.sqrt(2.0)
    best = 0.0
    for i in range(1, n + 1):
        x = 4.0 * ratio * i / n
        best = max(best, 0.5 * (math.erfc(x / (ratio * r2)) - math.erfc(x / r2)))
    return best


def diffusion_plan(smooth, bulge_width, edge_len, verts, budget=ITER_BUDGET):
    """Round 3: iteration counts of the three diffusions for a mesh of mean edge length `edge_len`.

    shoulder: blur of (contact, depth) that makes the dent shoulder; dir: blur of the contact-weighted normals;
    ring: further blur of the shoulder field, the bulge ring is the difference of the two; repair: short second
    diffusion of the dent. Counts grow with density squared. Above `budget` (vertices x iterations) they are cut:
    the shoulder keeps up to 40 % of the budget, the direction 20 %, the ring the rest, so on very dense meshes
    the widths shrink (reported as capped). Returns a dict."""
    want_s = blur_iterations(SHOULDER_SIGMA * smooth, edge_len)
    want_d = blur_iterations(DIR_SIGMA * smooth, edge_len)
    want_r = max(blur_iterations(RING_SIGMA * bulge_width, edge_len) - want_s, 1.5 * want_s)
    asked = want_s + want_d + want_r      # what the user's widths need; the softening only takes what is left
    want_r *= RING_SOFTEN
    want_s *= SHOULDER_SOFTEN
    cap = max(12.0, budget / max(1, verts))
    s, d, r = want_s, want_d, want_r
    capped = asked > cap
    if (s + d + r) > cap:
        s = min(want_s, 0.4 * cap)
        d = min(want_d, 0.2 * cap)
        r = min(want_r, cap - s - d)
    if want_s <= 0:
        return {"shoulder": 0, "dir": 0, "ring": 0, "repair": 0, "capped": False, "wanted": (0, 0, 0),
                "ring_ratio": 1.0, "ring_peak": 0.0}
    s, d, r = max(2, int(round(s))), max(1, int(round(d))), max(2, int(round(r)))
    ratio = math.sqrt((s + r) / float(s))
    return {"shoulder": s, "dir": d, "ring": r, "repair": 0, "capped": capped,
            "wanted": (int(round(want_s)), int(round(want_d)), int(round(want_r))),
            "ring_ratio": ratio, "ring_peak": ring_peak(ratio)}


def grow(flags, edges, rings):
    """Grow a boolean vertex set by `rings` edge rings."""
    f = flags.astype(bool).copy()
    for _ in range(rings):
        hit = f[edges[:, 0]] | f[edges[:, 1]]
        f[edges[hit].ravel()] = True
    return f
