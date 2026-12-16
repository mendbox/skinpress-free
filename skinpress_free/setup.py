# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""The engine behind the panel: rest data as point attributes, node groups, the modifier, colliders. Needs bpy.

Two layers:
  apply(...)            the gate prototype's entry point (tests/gate.py); behaviour unchanged.
  install / push / refresh_rest / remove / warnings ...   what the add-on's operators and settings call.
This module knows nothing about the settings class: callers pass a plain dict of values in scene units
(props.values), and everything is converted to the object's local units here."""
import time

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import const, nodes_build, prep

MOD_NAME = const.MOD_NAME
ATTRS = ("sp_thick", "sp_area", "sp_m", "sp_presser")


def _set_attr(me, name, values):
    a = me.attributes.get(name)
    if a is not None:
        me.attributes.remove(a)
    a = me.attributes.new(name, "FLOAT", "POINT")
    a.data.foreach_set("value", np.asarray(values, dtype=np.float32))


def mesh_arrays(me):
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", co)
    nor = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("normal", nor)
    me.calc_loop_triangles()
    tris = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tris)
    edges = np.empty(len(me.edges) * 2, np.int32)
    me.edges.foreach_get("vertices", edges)
    return (co.reshape(n, 3).astype(np.float64), nor.reshape(n, 3).astype(np.float64),
            tris.reshape(-1, 3), edges.reshape(-1, 2))


def rest_data(ob, max_depth=0.03, mask=None, presser=None):
    """Writes sp_thick, sp_area, sp_m, sp_presser. Returns dict(L, verts, seconds)."""
    t0 = time.perf_counter()
    me = ob.data
    co, nor, tris, edges = mesh_arrays(me)
    n = len(co)
    area = prep.vertex_area(co, tris)
    L = prep.mean_edge_length(co, edges)
    # Presser faces are colliders, not skin. With them in the tree the inward ray of a skin vertex under
    # the pressing hand stops at the hand, the "thickness" comes out as the press depth and the dent is capped at
    # 0.45 of it (case 9: 5 mm instead of 12).
    ttris = tris
    if presser is not None:
        pb0 = np.asarray(presser).astype(bool)
        keep = ~pb0[tris].any(axis=1)
        if keep.any():
            ttris = tris[keep]
    bvh = BVHTree.FromPolygons(co.tolist(), ttris.tolist(), all_triangles=True)
    eps = max(1e-5, 0.02 * L)
    # no surface behind the vertex (open mesh): no thickness limit, whatever Max Depth is set to later
    fallback = max(4.0 * max_depth, float(np.linalg.norm(co.max(axis=0) - co.min(axis=0))))
    thick = np.full(n, fallback)
    start = co - nor * eps
    for i in range(n):
        hit = bvh.ray_cast(Vector(start[i]), Vector(-nor[i]))
        if hit[0] is not None:
            thick[i] = hit[3] + eps
    m = np.ones(n) if mask is None else np.asarray(mask, dtype=np.float64).copy()
    pr = np.zeros(n)
    if presser is not None:
        pb = np.asarray(presser).astype(bool)
        pr[pb] = 1.0
        m[prep.grow(pb, edges, 2)] = 0.0   # spec 5.3: mask 0 on Presser vertices and their 2-ring
    _set_attr(me, "sp_thick", thick)
    _set_attr(me, "sp_area", area)
    _set_attr(me, "sp_m", m)
    _set_attr(me, "sp_presser", pr)
    me.update()
    return {"L": L, "verts": n, "seconds": time.perf_counter() - t0}


FREE_SMOOTH = 0.008     # the free build has no Smooth setting


def auto_params(L, verts, smooth, bulge_width, presser_on):
    """Scene-unit widths -> node numbers for a mesh of mean edge length L: the three diffusion iteration counts
    (prep.diffusion_plan), the ring gain, the contact front (0.5 L), the pad margin (1.4 L)
    and the closing radii.
    Returns (dict of node parameters, the plan)."""
    plan = prep.diffusion_plan(smooth, bulge_width, L, verts)
    auto = {"Smooth Iterations": plan["shoulder"], "Dir Iterations": plan["dir"], "Repair Iterations": plan["repair"],
            "Ring Iterations": plan["ring"]}
    if plan["ring_peak"] > 0:
        auto["Ring Gain"] = 1.0 / plan["ring_peak"]
    if L > 0:
        auto["Ripple Edge"] = L
        auto.update({"Front Soft": 0.5 * L, "Pad Outer": 1.4 * L,
                     "Snap Inner": 0.6 * L, "Snap Outer": 1.4 * L, "Snap Stop": 0.28 * L})
    auto["Use Presser"] = 1.0 if presser_on else 0.0
    return auto, plan


def apply(ob, collection, smooth=0.008, mask=None, presser=None, variant="full", **params):
    """Gate prototype entry point. Adds the SkinPress modifier to `ob`. params: keys of nodes_build.PARAMS.
    Returns (modifier, info).

    variant "full": dent + bulge, all settings. variant "free": dent only; Smooth and the settings in
    nodes_build.FREE_LOCKED stay at their defaults (passing one raises), bulge settings do not exist.
    Explicit params win over the values converted from the edge length."""
    free = variant == "free"
    if free:
        smooth = FREE_SMOOTH
    params = dict(params)
    bulge_width = params.get("Bulge Width", nodes_build.PARAMS["Bulge Width"])
    max_depth = nodes_build.PARAMS["Max Depth"] if free else params.get("Max Depth", nodes_build.PARAMS["Max Depth"])
    info = rest_data(ob, max_depth=max_depth, mask=mask, presser=presser)
    L = info["L"]
    grp = nodes_build.build("SkinPress." + ob.name, variant=variant)
    nodes_build.set_colliders(grp, collection)
    auto, plan = auto_params(L, info["verts"], smooth, bulge_width, presser is not None)
    for k, v in auto.items():
        if nodes_build.has_param(grp, k):
            nodes_build.set_param(grp, k, v, force=True)
    for k, v in params.items():
        nodes_build.set_param(grp, k, v)
    mod = ob.modifiers.new(MOD_NAME, "NODES")
    mod.node_group = grp
    info.update(variant=variant, smooth_iterations=plan["shoulder"], smooth_iterations_wanted=plan["wanted"][0],
                dir_iterations=plan["dir"], ring_iterations=plan["ring"], repair_iterations=plan["repair"],
                iterations_wanted=list(plan["wanted"]), iterations_capped=plan["capped"],
                ring_gain=auto.get("Ring Gain"))
    return mod, info


# ============================================================================= add-on layer
def find_modifier(ob):
    """The SkinPress modifier of an object (found by its node group, not by its name), or None."""
    if ob is None or ob.type != "MESH":
        return None
    for m in ob.modifiers:
        if m.type == "NODES" and m.node_group is not None and m.node_group.get("skinpress_variant"):
            return m
    return None


def group_variant(mod):
    return mod.node_group.get("skinpress_variant") if mod is not None and mod.node_group is not None else None


def object_scale(ob):
    """Mean absolute scale of the object in the world (settings are in scene units, the modifier works in local ones)."""
    s = [abs(v) for v in ob.matrix_world.to_scale()]
    return (s[0] + s[1] + s[2]) / 3.0


def uniform_scale(ob, tol=1e-3):
    s = [abs(v) for v in ob.matrix_world.to_scale()]
    return min(s) > 1e-12 and (max(s) - min(s)) <= tol * max(s)


def size_hint(ob):
    """Factor for the default lengths. 1 for anything of human size (a whole body or a single limb); an object
    larger than 3.4 m or smaller than 5 cm is taken as a character in other units and gets size / 1.7."""
    d = max(ob.dimensions)
    return d / 1.7 if (d > 3.4 or 0.0 < d < 0.05) else 1.0


def why_not(ob):
    """None when the object can be a skin, else the reason in plain words."""
    if ob is None or ob.type != "MESH":
        return "Select a mesh object as the skin"
    if ob.mode != "OBJECT":
        return "Switch to Object Mode first"
    if len(ob.data.polygons) == 0:
        return "The mesh has no faces"
    if ob.library is not None or ob.data.library is not None or ob.override_library is not None:
        return "Linked or overridden meshes are not supported. Make the mesh local first"
    if not uniform_scale(ob):
        return "The object has a non-uniform scale. Apply the scale first (Object > Apply > Scale)"
    return None


def _refs(ob):
    out = [ob.parent] if ob.parent_type in {"VERTEX", "VERTEX_3"} else []
    for c in ob.constraints:
        out.append(getattr(c, "target", None))
    for m in ob.modifiers:
        for attr in ("object", "target", "auxiliary_target", "offset_object", "mirror_object"):
            out.append(getattr(m, attr, None))
    return [o for o in out if isinstance(o, bpy.types.Object)]


def depends_on(ob, skin):
    """True when `ob` follows `skin` through parents, constraint targets or modifier objects."""
    seen, todo = set(), [ob]
    while todo and len(seen) < 256:
        cur = todo.pop()
        if cur.name in seen:
            continue
        seen.add(cur.name)
        for r in _refs(cur):
            if r == skin:
                return True
            todo.append(r)
    return False


def collider_problem(skin, ob):
    """None when `ob` can press on `skin`, else the reason."""
    if ob == skin:
        return "it is the skin itself"
    if ob.type != "MESH":
        return "it is not a mesh"
    if depends_on(ob, skin):
        return "it follows the skin (that would be a loop)"
    return None


def add_colliders(skin, collection, objects):
    """Link the usable objects into the collider collection. Returns (added names, [(name, reason)] skipped)."""
    added, skipped = [], []
    for o in objects:
        why = collider_problem(skin, o)
        if why:
            skipped.append((o.name, why))
        elif collection.objects.get(o.name) is None:
            collection.objects.link(o)
            added.append(o.name)
    return added, skipped


def group_weights(ob, name):
    """Weights of a vertex group as an array (0 where unassigned), or None when there is no such group."""
    vg = ob.vertex_groups.get(name) if name else None
    if vg is None:
        return None
    idx = vg.index
    w = np.zeros(len(ob.data.vertices))
    for v in ob.data.vertices:
        for g in v.groups:
            if g.group == idx:
                w[v.index] = g.weight
                break
    return w


def refresh_rest(ob, vals):
    """Rest data from the current mesh and the Mask / Presser vertex groups. Object Mode only.
    Returns dict(L, verts, seconds, presser_on)."""
    s = object_scale(ob) or 1.0
    mask = group_weights(ob, vals.get("mask", ""))
    pw = group_weights(ob, vals.get("presser", ""))
    presser = (pw > 0.5) if pw is not None else None
    if presser is not None and not presser.any():
        presser = None
    info = rest_data(ob, max_depth=vals["max_depth"] / s, mask=mask, presser=presser)
    info["presser_on"] = presser is not None
    return info


def place(ob, mod):
    """Move the new (last) modifier: after the last Armature / Corrective Smooth, else before the first Subsurf."""
    mods = list(ob.modifiers)
    cur = len(mods) - 1
    target = None
    for i, m in enumerate(mods[:-1]):
        if m.type in {"ARMATURE", "CORRECTIVE_SMOOTH"}:
            target = i + 1
    if target is None:
        for i, m in enumerate(mods[:-1]):
            if m.type in {"SUBSURF", "MULTIRES"}:
                target = i
                break
    if target is not None and target != cur:
        ob.modifiers.move(cur, target)


def install(ob, vals, variant):
    """Rest data, a new modifier group and the modifier in its place. Returns (modifier, rest info).
    The caller stores the rest info and calls push()."""
    info = refresh_rest(ob, vals)
    grp = nodes_build.build("SkinPress." + ob.name, variant=variant)
    mod = ob.modifiers.new(MOD_NAME, "NODES")
    mod.node_group = grp
    place(ob, mod)
    return find_modifier(ob), info


def node_values(vals, s):
    """User settings (scene units) -> node parameters (object units)."""
    return {"Dent": vals["dent"], "Max Depth": vals["max_depth"] / s, "Gap": vals["gap"] / s,
            "Backface": 0.0 if vals.get("one_sided") else 1.0,
            "Back Reach": const.BACK_REACH * vals.get("size", 1.0) / s,
            "Bulge": vals["bulge"], "Bulge Width": vals["bulge_width"] / s,
            "Wobble": vals.get("wobble", 0.0), "Wobble Frequency": vals.get("wobble_speed", 3.0),
            "Wobble Damping": vals.get("wobble_settle", 0.2),
            "Wobble Ripples": vals.get("wobble_ripples", 0.0) if vals.get("wobble", 0.0) > 0.0 else 0.0,
            "Ripple Speed": const.RIPPLE_SPEED * vals.get("size", 1.0) / s}


def push(ob, vals, collection, edge_len, verts):
    """Write the settings into the modifier's node group. Returns the diffusion plan (or None without a modifier)."""
    mod = find_modifier(ob)
    if mod is None:
        return None
    grp = mod.node_group
    if grp.users > 1:                 # a duplicated object still shares the group of its original
        grp = grp.copy()
        mod.node_group = grp
    s = object_scale(ob) or 1.0
    auto, plan = auto_params(edge_len, verts, vals["smooth"] / s, vals["bulge_width"] / s,
                             bool(vals.get("presser_on")))
    numbers = node_values(vals, s)
    numbers.update(auto)
    for k, v in numbers.items():
        if nodes_build.has_param(grp, k):
            nodes_build.set_param(grp, k, v, force=True)
    nodes_build.set_colliders(grp, collection)
    grp.update_tag()
    ob.update_tag()
    return plan


def remove(ob):
    """Delete the modifier, its node group, the shared groups when nothing else uses them, and the rest attributes."""
    mod = find_modifier(ob)
    if mod is not None:
        grp = mod.node_group
        ob.modifiers.remove(mod)
        if grp is not None and grp.users == 0:
            bpy.data.node_groups.remove(grp)
    for name in (nodes_build.CORE_NAME, nodes_build.BULGE_NAME, nodes_build.SNAP_NAME):
        g = bpy.data.node_groups.get(name)
        if g is not None and g.users == 0:
            bpy.data.node_groups.remove(g)
    me = ob.data
    for name in ATTRS:
        a = me.attributes.get(name)
        if a is not None:
            me.attributes.remove(a)
    me.update()


def collider_meshes(collection):
    return [o for o in collection.all_objects if o.type == "MESH"] if collection is not None else []


def warnings(ob, vals, collection, rest_verts, capped, edition_variant):
    """Short messages for the panel (and the tests). Empty list when all is well."""
    out = []
    mod = find_modifier(ob)
    if mod is None:
        return out
    grp = mod.node_group
    if grp.get("skinpress_version") != nodes_build.GROUP_VERSION:
        out.append("Made by another SkinPress version. Click Rebuild.")
    elif grp.get("skinpress_variant") != edition_variant:
        if edition_variant == "full":
            out.append("Made by SkinPress Free. Click Rebuild for bulge and settings.")
        else:
            out.append("Made by the full SkinPress. Settings are locked here.")
    if rest_verts != len(ob.data.vertices):
        out.append("The mesh changed. Click Refresh.")
    if not uniform_scale(ob):
        out.append("Non-uniform scale. Apply the scale, then Refresh.")
    meshes = collider_meshes(collection)
    if not meshes and not vals.get("presser_on"):
        out.append("No pressing objects yet. Select them, then the skin, and click Add Selected.")
    if any(o == ob for o in meshes):
        out.append("The skin is in its own collider collection. Remove it from the list.")
    if collection is not None and len(meshes) < len(collection.all_objects):
        out.append("Objects that are not meshes are ignored.")
    for key, label in (("mask", "Mask"), ("presser", "Presser")):
        name = vals.get(key, "")
        if name and ob.vertex_groups.get(name) is None:
            out.append("%s group '%s' is missing." % (label, name))
    if vals.get("mask") and vals.get("mask") == vals.get("presser"):
        out.append("Mask and Presser use the same group.")
    if capped:
        out.append("Dense mesh: smoothing and bulge are narrower than set.")
    names = [m.name for m in ob.modifiers]
    i = names.index(mod.name)
    if any(m.type == "ARMATURE" for m in list(ob.modifiers)[i + 1:]):
        out.append("Move SkinPress below the Armature modifier.")
    return out
