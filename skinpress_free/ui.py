# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sidebar panel (3D Viewport > N > SkinPress) for the active mesh."""
import bpy

from . import feedback
from . import const, ops, props, setup

try:
    from . import upsell       # only the Free zip has it: build.sh puts it in
except ImportError:
    upsell = None

MAX_ROWS = 12


def _lines(layout, text, width=34, icon="NONE"):
    """A sentence as short label rows, so nothing is cut off at the default sidebar width."""
    words, line, first = text.split(), "", True
    col = layout.column(align=True)
    for w in words + [None]:
        if w is None or len(line) + len(w) + 1 > width:
            if line:
                col.label(text=line, icon=icon if first else "NONE")
                first = False
            line = w or ""
        else:
            line = (line + " " + w).strip()


def _eval_ms(context, ob, mod):
    """Last evaluation time of the modifier in ms, or None when Blender does not report it."""
    try:
        ev = ob.evaluated_get(context.evaluated_depsgraph_get())
        t = getattr(ev.modifiers.get(mod.name), "execution_time", None)
        return t * 1000.0 if t else None
    except Exception:  # noqa: BLE001
        return None


class SKINPRESS_PT_main(bpy.types.Panel):
    bl_idname = "SKINPRESS_PT_main"
    bl_label = "SkinPress"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SkinPress"

    def draw(self, context):
        self._draw(context)
        feedback.draw(self.layout)

    def _draw(self, context):
        layout = self.layout
        ob = context.active_object
        layout.label(text="%s v%s" % (const.TITLE, const.version()))
        if ob is None or ob.type != "MESH":
            _lines(layout, "Select the skin mesh.", icon="INFO")
            return
        st = ob.skinpress
        mod = setup.find_modifier(ob)
        if mod is None:
            others = sum(1 for o in context.selected_objects if o != ob and o.type == "MESH")
            if others:
                _lines(layout, "Pressing objects selected: %d." % others, icon="INFO")
            else:
                _lines(layout, "Select what presses, then the skin.", icon="INFO")
            layout.operator("skinpress.setup", icon="ADD")
            if upsell is not None:
                self._upsell(layout)
            return

        object_mode = ob.mode == "OBJECT"

        for w in props.warnings(ob):
            _lines(layout.box(), w, width=30, icon="ERROR")

        box = layout.box()
        box.label(text="Pressing Objects")
        box.prop(st, "collection", text="")
        coll = st.collection
        if coll is not None:
            col = box.column(align=True)
            objs = list(coll.objects)
            for o in objs[:MAX_ROWS]:
                row = col.row(align=True)
                row.label(text=o.name, icon="MESH_DATA" if o.type == "MESH" else "ERROR")
                row.operator("skinpress.collider_remove", text="", icon="X").name = o.name
            if len(objs) > MAX_ROWS:
                col.label(text="and %d more" % (len(objs) - MAX_ROWS))
            nested = len(coll.all_objects) - len(objs)
            if nested > 0:
                col.label(text="+ %d in child collections" % nested)
        box.operator("skinpress.collider_add_selected", icon="ADD")

        box = layout.box()
        box.label(text="Dent")
        col = box.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(st, "one_sided", text="One-Sided")



        col = layout.column(align=True)
        col.prop(mod, "show_viewport", text="Show in Viewport")
        row = col.row(align=True)
        row.operator("skinpress.refresh", icon="FILE_REFRESH")
        row.operator("skinpress.setup", text="Rebuild")
        col.operator("skinpress.remove", icon="TRASH")

        info = "%d vertices, %d pressing" % (len(ob.data.vertices), len(setup.collider_meshes(coll)))
        layout.label(text=info)
        ms = _eval_ms(context, ob, mod)
        if ms is not None:
            layout.label(text="%.1f ms per update" % ms)
        if upsell is not None:
            self._upsell(layout)

    @staticmethod
    def _upsell(layout):
        box = layout.box()
        _lines(box, "Free version: dents with fixed settings.", width=30)
        _lines(box, "The full version adds the bulge, wobble and ripples, all settings, mask, self-press "
               "and shape key bake.", width=30)
        if upsell is None:
            box.operator("wm.url_open", text="Get the Full Version", icon="URL").url = const.STORE_URL
            return
        upsell.draw_locked(layout, "Locked", "LOCKED",
                           ("Bulge", "Wobble and Ripples", "All Dent Settings", "Mask", "Self-Press",
                            "Shape Key Bake"))
        upsell.draw_full(layout)


classes = (upsell.classes if upsell else ()) + (SKINPRESS_PT_main,)
