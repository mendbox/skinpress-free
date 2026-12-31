# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Object.skinpress: the settings shown in the panel. The panel is the source of truth; every change is pushed
into the modifier's node group (setup.push)."""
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
    """Settings as a plain dict in scene units, the form setup.py takes: fixed values."""
    k = st.size if st.size > 0 else 1.0
    d = const.DEFAULTS
    return {"dent": d["dent"], "max_depth": d["max_depth"] * k, "gap": d["gap"] * k, "bulge": 0.0,
            "bulge_width": d["bulge_width"] * k, "smooth": d["smooth"] * k, "one_sided": st.one_sided,
            "size": k, "wobble": 0.0}


def push(ob):
    """Settings -> node group. Returns the diffusion plan or None."""
    st = ob.skinpress
    mod = setup.find_modifier(ob)
    if mod is None:
        return None
    if setup.group_variant(mod) != "free":
        # a setup made by the full version keeps its numbers here; only the collider collection follows
        setup.nodes_build.set_colliders(mod.node_group, st.collection)
        return None
    plan = setup.push(ob, values(st), st.collection, st.rest_edge, st.rest_verts)
    if plan is not None and st.capped != bool(plan["capped"]):
        with muted():
            st.capped = bool(plan["capped"])
    return plan


def refresh(ob):
    """Rest data again (after a mesh edit), then push. Object Mode only."""
    st = ob.skinpress
    if setup.find_modifier(ob) is None or ob.mode != "OBJECT":
        return None
    if setup.group_variant(setup.find_modifier(ob)) != "free":
        return push(ob)                               # the rest data of a full setup stays as it is
    info = setup.refresh_rest(ob, values(st))
    with muted():
        st.rest_verts = info["verts"]
        st.rest_scale = setup.object_scale(ob)
        st.rest_edge = info["L"]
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


class SkinpressSettings(bpy.types.PropertyGroup):
    one_sided: BoolProperty(
        name="One-Sided Colliders", description="Turn on for flat or open pressing objects without thickness "
        "(a strap or a cord made of a single layer of faces). Leave off for closed objects such as fingers",
        default=False, options=set(), update=_on_setting)
    collection: PointerProperty(
        name="Colliders", description="Collection of the objects that press on this skin",
        type=bpy.types.Collection, update=_on_collection)

    # bookkeeping, not shown
    initialized: BoolProperty(default=False)
    own_collection: BoolProperty(default=False)
    capped: BoolProperty(default=False)
    size: FloatProperty(default=1.0)
    rest_verts: IntProperty(default=0)
    rest_scale: FloatProperty(default=0.0, precision=6)
    rest_edge: FloatProperty(default=0.0, precision=6)


classes = (SkinpressSettings,)


def register_props():
    bpy.types.Object.skinpress = PointerProperty(type=SkinpressSettings)


def unregister_props():
    del bpy.types.Object.skinpress
