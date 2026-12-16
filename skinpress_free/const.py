# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Names, edition and defaults. No bpy import.

Edition: the package id decides. build.sh packs the same code twice; the copy whose manifest id is
`skinpress_free` is SkinPress Free (dent only, fixed settings, no mask, no Presser group, no bake). The code is
GPL and the node group lives in the .blend, so this is a convenience limit, not protection.
SKINPRESS_EDITION=free in the environment gives the Free edition from the source folder (tests only)."""
import os
import re

ADDON_ID = (__package__ or "skinpress").split(".")[-1]
FREE = True
EDITION = "FREE" if FREE else "FULL"
VARIANT = "free" if FREE else "full"          # nodes_build.build(variant=...)
TITLE = "SkinPress Free" if FREE else "SkinPress"
STORE_URL = "https://mendboxstudio.com"

MOD_NAME = "SkinPress"
COLLECTION_NAME = "SkinPress Colliders"
OWN_MARK = "skinpress_own"                  # on collections the add-on made; Remove may delete those
KEY_PREFIX = "SP_"                             # baked shape keys: SP_<frame>
MAX_BAKE_KEYS = 250

# Settings for a character about 1.7 m tall, in metres (the values the gate cases ran with).
DEFAULTS = {"dent": 1.0, "max_depth": 0.03, "gap": 0.0002, "bulge": 1.3, "bulge_width": 0.03, "smooth": 0.008,
            "wobble": 1.0, "wobble_speed": 3.0, "wobble_settle": 0.6, "wobble_ripples": 0.6}
LENGTHS = ("max_depth", "gap", "bulge_width", "smooth")
BACK_REACH = 0.2
RIPPLE_SPEED = 0.3        # metres per second, how fast a ripple front runs


def version():
    """Version string of the manifest next to this file ('' when it cannot be read)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_manifest.toml")) as fh:
            m = re.search(r'^version = "(.*)"', fh.read(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""
