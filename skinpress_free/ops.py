# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators. The skin is always the active object; the other selected objects are the ones that press on it."""
import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty

from . import const, props, setup


def _skin(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == "MESH" else None


def _others(context, ob):
    return [o for o in context.selected_objects if o != ob]


def _ensure_collection(st, scene):
    if st.collection is None:
        with props.muted():
            st.collection = bpy.data.collections.new(const.COLLECTION_NAME)
            st.collection[const.OWN_MARK] = True
            st.own_collection = True
        scene.collection.children.link(st.collection)
    return st.collection


def _skip_text(skipped):
    return "; skipped " + ", ".join("%s (%s)" % s for s in skipped[:3]) + (" ..." if len(skipped) > 3 else "")


class _SkinOp:
    """Needs an active mesh in Object Mode."""
    need_setup = True

    @classmethod
    def poll(cls, context):
        ob = _skin(context)
        if ob is None:
            cls.poll_message_set("Select a mesh object")
            return False
        if ob.mode != "OBJECT":
            cls.poll_message_set("Switch to Object Mode first")
            return False
        if cls.need_setup and setup.find_modifier(ob) is None:
            cls.poll_message_set("Add a dent setup to this object first")
            return False
        return True


class SKINPRESS_OT_setup(_SkinOp, bpy.types.Operator):
    bl_idname = "skinpress.setup"
    bl_label = "Add Dent Setup"
    bl_description = ("Make the active mesh a skin that dents where the other selected objects press into it. "
                      "On an object that already has a setup: build it again with the same settings")
    bl_options = {"REGISTER", "UNDO"}
    need_setup = False

    def execute(self, context):
        ob = _skin(context)
        why = setup.why_not(ob)
        if why:
            self.report({"ERROR"}, why)
            return {"CANCELLED"}
        st = ob.skinpress
        rebuild = setup.find_modifier(ob) is not None
        if rebuild:
            setup.remove(ob)
        with props.muted():
            if not st.initialized:
                k = setup.size_hint(ob)
                st.size = k
                st.initialized = True
        coll = _ensure_collection(st, context.scene)
        # Rebuild keeps the pressing objects as they are: whatever else is selected is not added
        added, skipped = setup.add_colliders(ob, coll, [] if rebuild else _others(context, ob))
        _mod, info = setup.install(ob, props.values(st), const.VARIANT)
        with props.muted():
            st.rest_verts = info["verts"]
            st.rest_edge = info["L"]
            st.rest_scale = setup.object_scale(ob)
        props.push(ob)
        # the SP_ keys already play the dent, the live one on top would double it
        n = len(setup.collider_meshes(coll))
        msg = "Dent setup added: %d pressing object%s" % (n, "" if n == 1 else "s")
        if n == 0:
            msg = "Dent setup added. Now select the pressing objects, then the skin, and click Add Selected"
        if skipped:
            msg += _skip_text(skipped)
        self.report({"WARNING"} if skipped else {"INFO"}, msg)
        return {"FINISHED"}


class SKINPRESS_OT_remove(_SkinOp, bpy.types.Operator):
    bl_idname = "skinpress.remove"
    bl_label = "Remove"
    bl_description = "Remove the dent setup from this object. Baked shape keys stay"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = _skin(context)
        st = ob.skinpress
        setup.remove(ob)
        coll = st.collection
        with props.muted():
            links = sum(1 for sc in bpy.data.scenes if coll is not None and coll in sc.collection.children[:])
            if coll is not None and coll.get(const.OWN_MARK):
                # let go of it even when another skin still uses it, so that skin's Remove can delete it
                st.collection = None
                if coll.users - links <= 0:
                    bpy.data.collections.remove(coll)     # only the list goes; the objects stay in the scene
            st.own_collection = False
            st.rest_verts = 0
            st.capped = False
        self.report({"INFO"}, "Dent setup removed")
        return {"FINISHED"}


class SKINPRESS_OT_refresh(_SkinOp, bpy.types.Operator):
    bl_idname = "skinpress.refresh"
    bl_label = "Refresh"
    bl_description = "Measure the mesh again. Use after editing the mesh"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = _skin(context)
        why = setup.why_not(ob)
        if why:
            self.report({"ERROR"}, why)
            return {"CANCELLED"}
        if setup.group_variant(setup.find_modifier(ob)) != "free":
            self.report({"WARNING"}, "Made by the full SkinPress: refresh it in the full version")
            return {"CANCELLED"}
        props.refresh(ob)
        self.report({"INFO"}, "Refreshed: %d vertices" % ob.skinpress.rest_verts)
        return {"FINISHED"}


class SKINPRESS_OT_collider_add_selected(_SkinOp, bpy.types.Operator):
    bl_idname = "skinpress.collider_add_selected"
    bl_label = "Add Selected"
    bl_description = "Add the other selected objects to the ones that press on this skin"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = _skin(context)
        st = ob.skinpress
        others = _others(context, ob)
        if not others:
            self.report({"WARNING"}, "Select the pressing objects first, then the skin last")
            return {"CANCELLED"}
        coll = _ensure_collection(st, context.scene)
        added, skipped = setup.add_colliders(ob, coll, others)
        props.push(ob)
        msg = "Added %d object%s" % (len(added), "" if len(added) == 1 else "s")
        if skipped:
            msg += _skip_text(skipped)
        self.report({"WARNING"} if skipped else {"INFO"}, msg)
        return {"FINISHED"}


class SKINPRESS_OT_collider_remove(_SkinOp, bpy.types.Operator):
    bl_idname = "skinpress.collider_remove"
    bl_label = "Remove Collider"
    bl_description = "Stop this object from pressing on the skin. The object itself stays"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        ob = _skin(context)
        coll = ob.skinpress.collection
        target = coll.objects.get(self.name) if coll is not None else None
        if target is None:
            self.report({"WARNING"}, "'%s' is not directly in the collider collection" % self.name)
            return {"CANCELLED"}
        coll.objects.unlink(target)
        props.push(ob)
        return {"FINISHED"}




classes = (SKINPRESS_OT_setup, SKINPRESS_OT_remove, SKINPRESS_OT_refresh, SKINPRESS_OT_collider_add_selected,
           SKINPRESS_OT_collider_remove)
