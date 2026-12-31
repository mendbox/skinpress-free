# SkinPress user guide

SkinPress makes soft skin dent where other objects press into it. It adds a live Geometry Nodes modifier to your mesh
and controls it from one sidebar tab. This guide covers SkinPress (full) and SkinPress Free. Blender 4.2 or newer.

## 1. Install

1. In Blender open **Edit > Preferences > Add-ons**.
2. Click the arrow menu at the top right and choose **Install from Disk...**.
3. Pick the file you downloaded. Do not unpack it.
4. In the 3D Viewport press **N** and open the **SkinPress** tab. The first line shows the edition and version.

SkinPress and SkinPress Free cannot be enabled at the same time. Disable one before you enable the other.

To move around with a trackpad: two-finger drag orbits, Shift with two-finger drag pans, pinch zooms.

## 2. Quick start

1. Have two mesh objects: the **skin** (the soft one) and at least one **pressing object** that goes into it.
2. In Object Mode click the pressing object.
3. Shift-click the skin, so it is selected last (the active object).
4. In the SkinPress tab press **Add Dent Setup**.
5. Move the pressing object, or play your animation. The skin dents where it presses.

For a rigged character, SkinPress places itself after the Armature (or Corrective Smooth) modifier; without one,
before a Subdivision Surface modifier. Use a mesh of about 50,000 vertices or fewer (see Limits).

The skin must have faces, must not be a linked or overridden mesh, and must have the same scale on all three axes
(if not: **Object > Apply > Scale**).

## 3. The panel

The settings live in the SkinPress tab only; the modifier itself shows no sliders.
Items marked **Full** are not in SkinPress Free.

### Pressing Objects
| Control | What it does |
|---|---|
| Collection field | The collection of objects that press on this skin. SkinPress creates "SkinPress Colliders"; you can pick another one. |
| Object list | The objects in it (the first 12, then a count; objects in child collections are counted). |
| X | Stops that object from pressing. The object stays in the scene. |
| Add Selected | Adds the other selected objects. Select them first, the skin last. |

Only meshes can press. An object that follows the skin (parent, constraint or modifier) is skipped, because it
would make a loop.

### Dent
**Preset** (Full): Soft, Firm, Fat, Tight Strap or Light Touch. A preset fills in the Dent, Bulge and Wobble settings. Mask, Presser, One-Sided and the pressing objects stay.

| Preset | Dent | Max Depth | Smoothing | Bulge / Width | Wobble: amount, Speed, Settle, Ripples |
|---|---|---|---|---|---|
| Soft | 1.0 | 30 mm | 12 mm | 1.3 / 40 mm | 1.0, 2.5, 0.45, 0.6 |
| Firm | 0.8 | 15 mm | 6 mm | 0.8 / 25 mm | 0.5, 4.0, 0.8, 0.2 |
| Fat | 1.0 | 50 mm | 14 mm | 1.5 / 45 mm | 1.0, 2.0, 0.3, 0.8 |
| Tight Strap | 1.0 | 20 mm | 4 mm | 1.7 / 18 mm | 0.3, 4.0, 0.8, 0.0 |
| Light Touch | 0.5 | 8 mm | 6 mm | 0.6 / 20 mm | 0.6, 3.5, 0.7, 0.2 |

The lengths are for a human-sized character; Gap is 0.2 mm in every preset. Pick a preset first, then fine-tune the sliders.

| Setting | Default | What it does |
|---|---|---|
| Dent (Full) | 1.0 | How far the skin gives way, 0 to 1. At 1 it moves fully out of the pressing object. |
| Max Depth (Full) | 30 mm | The deepest dent. It is also never deeper than about half the local thickness of the mesh. |
| Gap (Full) | 0.2 mm | Distance kept between the pressing object and the skin. |
| Smoothing (Full) | 8 mm | Width of the soft shoulder around the dent. |
| One-Sided | off | Turn on for flat or open pressing objects made of a single layer of faces (a strap or cord without thickness). Leave off for closed objects. It applies to the whole skin, not to one object. |

The default lengths suit a human-sized character. If the skin object is larger than 3.4 m or smaller than 5 cm,
SkinPress scales them to its size. SkinPress Free uses the defaults above for all settings.

### Bulge (Full)
| Setting | Default | What it does |
|---|---|---|
| Bulge | 1.3 | Height of the ridge around the dent, 0 to 2. 0 = no ridge. |
| Bulge Width | 30 mm | Width of that ridge. |

### Wobble (Full)
| Setting | Default | What it does |
|---|---|---|
| Wobble | 1.0 | How much the skin jiggles after the pressing object lets go. 0 = no wobble. |
| Speed | 3.0 | Swings per second, 0.5 to 6. |
| Settle | 0.6 | How quickly the swinging dies out. Low: wobbles for a long time. High: stops after one swing. |
| Ripples | 0.6 | Waves that run outward from the hit. 0 = every spot swings alone. |

Speed, Settle and Ripples are active when Wobble is above 0.

**Play from the first frame.** The wobble depends on the frames before it. After a jump or a scrub on the timeline you
see the plain dent, and the wobble starts again from rest. Play the timeline through once before you render, and
render animations from the first frame. A single still rendered from the middle of the timeline shows no wobble.

### Areas (Full)
| Setting | What it does |
|---|---|
| Mask | A vertex group that limits where the skin reacts. Paint weight 1 where the skin reacts and 0 elsewhere. Empty = the whole mesh. |
| Presser | A vertex group of the same mesh that presses on the rest of it, for example the character's own hand. These faces do not dent. |

Both pickers work in Object Mode. After you paint or change weights, press **Refresh**.

### Bottom buttons and lines
| Control | What it does |
|---|---|
| Show in Viewport | Switches the dent on and off in the viewport. |
| Refresh | Measures the mesh again. Use after editing the mesh or its Mask and Presser groups. |
| Rebuild | Builds the setup again with the same settings and the same pressing objects. |
| Remove | Removes the modifier, its node groups and its helper data. It also removes "SkinPress Colliders" if that collection is still picked in the Collection field and no other skin uses it. If you picked another collection, delete "SkinPress Colliders" in the Outliner. Pressing objects and baked shape keys stay. |
| Info lines | Vertex count, number of pressing objects and, when Blender reports it, milliseconds per update. |

Ctrl+Z (Cmd+Z on macOS) undoes the buttons and setting changes.

## 4. Bake to shape keys (Full)

Use it to export the dent with FBX or glTF.

- **Bake This Pose** stores the dent of the current frame as the shape key `SP_<frame>`, left at value 0.
  SkinPress stays on.
- **Bake Frame Range...** asks for Start, End and Step, makes one key per baked frame, animates the keys to play back
  the dent and then switches SkinPress off (viewport and render). Limit: 250 keys. Existing `SP_` keys are replaced.
- **Clear Baked Keys** removes the `SP_` keys and switches SkinPress back on.

After a bake the panel shows how closely it matches the live result. A plain armature bakes closely. Modifiers that
mix neighbouring vertices, such as Corrective Smooth, can leave a difference, shown in mm with a warning when it is
above about 0.5 mm. A modifier above SkinPress that changes the vertex count blocks the bake.

With Wobble on, use Step 1 or 2. The bake first plays all frames from the start of the scene, so it takes longer.

After **Remove**, the **Clear Baked Keys** button still removes the `SP_` keys.

## 5. SkinPress Free

Free does the dent with fixed settings: Pressing Objects, One-Sided, Show in Viewport, Refresh, Rebuild and Remove.
It has no bulge, wobble, sliders, Mask, Presser or bake. A file made in Free opens in the full version: press
**Rebuild** to get the bulge and the settings.

## 6. Troubleshooting

| What you see | What to do |
|---|---|
| "No pressing objects yet." | Select the pressing objects, then the skin, press Add Selected. |
| "The mesh changed. Click Refresh." | Press Refresh. |
| "The object scale changed. Click Refresh." | Press Refresh. |
| "Non-uniform scale." | Object > Apply > Scale, then Refresh. |
| "Move SkinPress below the Armature modifier." | Reorder the modifiers in the Modifiers tab. |
| "Objects that are not meshes are ignored." | Keep only meshes in the collection, or ignore the note. |
| "The skin is in its own collider collection." | Remove the skin from the list. |
| "Mask group ... is missing." / "Presser group ... is missing." | Pick an existing vertex group, or clear the field. |
| "Mask and Presser use the same group." | Use two different groups. |
| "Dense mesh: smoothing and bulge are narrower than set." | Use a lighter mesh. |
| "Made by another SkinPress version." / "Made by SkinPress Free." | Press Rebuild. |
| "Made by the full SkinPress. Settings are locked here." | Open the file in the full version to change them. |
| A button is greyed out | Switch to Object Mode and select the skin mesh. |
| No dent | Check that the object is in the list, really goes into the skin, and Show in Viewport is on. |
| Wrong or missing dent under a thin strap or cord | Turn on One-Sided. |
| No wobble | Set Wobble above 0 and play from the first frame. |
| Dent too shallow on a thin part | The depth is limited by the mesh thickness. |

## 7. Limits

- **Dense meshes.** Above about 150,000 vertices fine streaks can appear. About 50,000 is recommended. On heavy meshes
  Smoothing and Bulge can end up narrower than set, and each update takes longer.
- **Contact line.** In close zoom the line where skin meets the object can look slightly faceted.
- **Wobble and ripples** need playback from frame 1.
- **Shapes.** Development tests used simple test shapes. Tight concave areas may need a lower Dent or a Mask.
- The full cost of the modifier is paid on every update, also when nothing touches the skin.
- Linked and overridden meshes are not supported as skin.

Support: support@mendboxstudio.com
