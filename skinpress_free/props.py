# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Object.skinpress: the settings shown in the panel. The panel is the source of truth; every change is pushed
into the modifier's node group (setup.push). Both editions have the same properties, so a file made with one opens
in the other; the Free edition ignores the ones it does not show."""
from contextlib import contextmanager

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from . import const, setup

_mute = [0]


@contextmanager
def muted():
    """No pushes while several properties are written in a row."""
    _mute[0] += 1
    try:
        yield
    finally:
        _mute[0] -= 1


def values(st):
    """Settings as a plain dict in scene units, the form setup.py takes. Free edition: fixed values."""
    if const.FREE:
        k = st.size if st.size > 0 else 1.0
        d = const.DEFAULTS
        return {"dent": d["dent"], "max_depth": d["max_depth"] * k, "gap": d["gap"] * k, "bulge": 0.0,
                "bulge_width": d["bulge_width"] * k, "smooth": d["smooth"] * k, "one_sided": st.one_sided,
                "mask": "", "presser": "", "presser_on": False, "size": k, "wobble": 0.0}
    return {"dent": st.dent, "max_depth": st.max_depth, "gap": st.gap, "bulge": st.bulge,
            "bulge_width": st.bulge_width, "smooth": st.smooth, "one_sided": st.one_sided,
            "wobble": st.wobble, "wobble_speed": st.wobble_speed, "wobble_settle": st.wobble_settle, "wobble_ripples": st.wobble_ripples,
            "mask": st.mask, "presser": st.presser, "presser_on": st.has_presser,
            "size": st.size if st.size > 0 else 1.0}


def push(ob):
    """Settings -> node group. Returns the diffusion plan or None."""
    st = ob.skinpress
    mod = setup.find_modifier(ob)
    if mod is None:
        return None
    if const.FREE and setup.group_variant(mod) != "free":
        # a setup made by the full version keeps its numbers here; only the collider collection follows
        setup.nodes_build.set_colliders(mod.node_group, st.collection)
        return None
    plan = setup.push(ob, values(st), st.collection, st.rest_edge, st.rest_verts)
    if plan is not None and st.capped != bool(plan["capped"]):
        with muted():
            st.capped = bool(plan["capped"])
    return plan


def refresh(ob):
    """Rest data again (after a mesh edit or a Mask / Presser change), then push. Object Mode only."""
    st = ob.skinpress
    if setup.find_modifier(ob) is None or ob.mode != "OBJECT":
        return None
    vals = values(st)
    if const.FREE and setup.group_variant(setup.find_modifier(ob)) != "free":
        vals.update(mask=st.mask, presser=st.presser)     # Free must not wipe the areas of a full setup
    info = setup.refresh_rest(ob, vals)
    with muted():
        st.rest_verts = info["verts"]
        st.rest_scale = setup.object_scale(ob)
        st.rest_edge = info["L"]
        st.has_presser = info["presser_on"]
    return push(ob)


def warnings(ob):
    st = ob.skinpress
    out = setup.warnings(ob, values(st), st.collection, st.rest_verts, st.capped, const.VARIANT)
    s = setup.object_scale(ob)
    if setup.find_modifier(ob) is not None and st.rest_scale > 0 and abs(s - st.rest_scale) > 1e-3 * st.rest_scale:
        out.append("The object scale changed. Click Refresh.")
    return out


def _on_setting(self, _context):
    if _mute[0]:
        return
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        push(ob)


def _on_collection(self, _context):
    if _mute[0]:
        return
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        with muted():
            # Remove deletes only a collection the add-on made, also when it was picked again by hand
            self.own_collection = bool(self.collection and self.collection.get(const.OWN_MARK))
        push(ob)


def _on_group(self, _context):
    if _mute[0]:
        return
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        refresh(ob)


class SkinpressSettings(bpy.types.PropertyGroup):
    dent: FloatProperty(
        name="Dent", description="How much the skin gives way: 1 moves it fully out of the pressing object",
        default=const.DEFAULTS["dent"], min=0.0, max=1.0, subtype="FACTOR", options=set(), update=_on_setting)
    max_depth: FloatProperty(
        name="Max Depth", description="Deepest dent. The dent is also never deeper than about half the local "
        "thickness of the mesh",
        default=const.DEFAULTS["max_depth"], min=1e-6, soft_min=0.0001, soft_max=0.1, precision=4, step=0.1,
        subtype="DISTANCE", unit="LENGTH", options=set(), update=_on_setting)
    gap: FloatProperty(
        name="Gap", description="Distance kept between the pressing object and the skin",
        default=const.DEFAULTS["gap"], min=0.0, soft_max=0.01, precision=4, step=0.01,
        subtype="DISTANCE", unit="LENGTH", options=set(), update=_on_setting)
    smooth: FloatProperty(
        name="Smoothing", description="Width of the soft shoulder around the dent",
        default=const.DEFAULTS["smooth"], min=1e-6, soft_min=0.002, soft_max=0.05, precision=4, step=0.1,
        subtype="DISTANCE", unit="LENGTH", options=set(), update=_on_setting)
    one_sided: BoolProperty(
        name="One-Sided Colliders", description="Turn on for flat or open pressing objects without thickness "
        "(a strap or a cord made of a single layer of faces). Leave off for closed objects such as fingers",
        default=False, options=set(), update=_on_setting)
    bulge: FloatProperty(
        name="Bulge", description="How much of the pushed-away volume comes back as a ridge around the dent",
        default=const.DEFAULTS["bulge"], min=0.0, max=2.0, subtype="FACTOR", options=set(), update=_on_setting)
    bulge_width: FloatProperty(
        name="Bulge Width", description="Width of the ridge around the dent",
        default=const.DEFAULTS["bulge_width"], min=1e-6, soft_min=0.005, soft_max=0.1, precision=4, step=0.1,
        subtype="DISTANCE", unit="LENGTH", options=set(), update=_on_setting)
    wobble: FloatProperty(
        name="Wobble", description="How much the skin jiggles after the pressing object lets go. 0 = no wobble. "
        "Play the animation from the first frame: the wobble depends on the frames before it",
        default=const.DEFAULTS["wobble"], min=0.0, max=1.0, subtype="FACTOR", options=set(), update=_on_setting)
    wobble_speed: FloatProperty(
        name="Speed", description="How fast the skin swings: swings per second",
        default=const.DEFAULTS["wobble_speed"], min=0.5, soft_max=5.0, max=6.0, precision=1, step=10,
        options=set(), update=_on_setting)
    wobble_settle: FloatProperty(
        name="Settle", description="How quickly the swinging dies out. Low: wobbles for a long time. "
        "High: stops after one swing",
        default=const.DEFAULTS["wobble_settle"], min=0.02, max=1.0, subtype="FACTOR", options=set(),
        update=_on_setting)
    wobble_ripples: FloatProperty(
        name="Ripples", description="Waves that run outward over the skin from the hit. 0 = every spot swings alone",
        default=const.DEFAULTS["wobble_ripples"], min=0.0, max=1.0, subtype="FACTOR", options=set(),
        update=_on_setting)
    mask: StringProperty(
        name="Mask", description="Vertex group that limits where the skin reacts. The weight scales the effect. "
        "Empty: the whole mesh",
        default="", options=set(), update=_on_group)
    presser: StringProperty(
        name="Presser", description="Vertex group of the same mesh that presses on the rest of it, for example "
        "the character's own hand. These faces do not dent",
        default="", options=set(), update=_on_group)
    collection: PointerProperty(
        name="Colliders", description="Collection of the objects that press on this skin",
        type=bpy.types.Collection, update=_on_collection)

    # bookkeeping, not shown
    initialized: BoolProperty(default=False)
    own_collection: BoolProperty(default=False)
    has_presser: BoolProperty(default=False)
    capped: BoolProperty(default=False)
    size: FloatProperty(default=1.0)
    rest_verts: IntProperty(default=0)
    rest_scale: FloatProperty(default=0.0, precision=6)
    rest_edge: FloatProperty(default=0.0, precision=6)
    baked: BoolProperty(default=False)
    made_basis: BoolProperty(default=False)
    bake_error: FloatProperty(default=-1.0)


classes = (SkinpressSettings,)


def register_props():
    bpy.types.Object.skinpress = PointerProperty(type=SkinpressSettings)


def unregister_props():
    del bpy.types.Object.skinpress
