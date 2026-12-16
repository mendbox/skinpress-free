# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""SkinPress: skin dents where objects press into it, with a bulge around the contact. A Geometry Nodes modifier
built in code does the work each frame; this add-on sets it up, keeps its settings and bakes it to shape keys.

Modules: const (names, edition), prep (pure numpy), nodes_build (node groups in code), setup (rest data, modifier,
colliders), props (Object.skinpress), bake (shape keys), ops, ui.
The full and the Free edition are the same code; the package id decides (const.py)."""
import bpy

from . import const, nodes_build, ops, prep, props, setup, ui

_classes = props.classes + ops.classes + ui.classes
_state = {"on": False}


def register():
    if hasattr(bpy.types.Object, "skinpress"):
        if not _state["on"]:
            # the other edition is already enabled: both would own the same panel, operators and settings
            # raising makes Blender show the message and leave this edition unticked
            raise RuntimeError("%s: SkinPress and SkinPress Free cannot be enabled together. "
                               "Disable the other one first." % const.TITLE)
        return
    for c in _classes:
        bpy.utils.register_class(c)
    props.register_props()
    _state["on"] = True


def unregister():
    if not _state["on"]:
        return
    props.unregister_props()
    for c in reversed(_classes):
        bpy.utils.unregister_class(c)
    _state["on"] = False
