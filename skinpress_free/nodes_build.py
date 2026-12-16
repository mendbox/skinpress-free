# SkinPress - contact dents and bulges on skin, for Blender.
# Copyright (C) 2026 Mendbox Studio
# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds the SkinPress Geometry Nodes groups in code. Round 3 (GROUP_VERSION 3): own dent core, rewritten.

Three groups, so the product can ship a paid and a limited free build from the same code:
  SP_DentCore   geometry + collider geometry + numbers in  ->  dented geometry out. No settings inside.
  SP_Bulge      dented geometry (reads the attributes the core leaves) -> geometry with the bulge ring added.
  SkinPress.<object>   the modifier group: settings as Value nodes "P_<name>", collider collection, Presser faces,
                then the core, then (variant "full" only) the bulge. Variant "free" = dent only, user settings locked.

The dent core (docs/PROTOTYPE-NOTES.md "Round 3" has the reasoning):
  1. probe ray along the lightly blurred vertex normal: who is in contact (continuous weight, not hit / miss)
  2. push direction = blur of (normal x contact weight) + a small share of the own normal, normalized: one
     direction per contact area that fades back to the own normal away from it                          sp_dir
  3. depth ray along that direction, from inside the skin outward and bounded (open and zero-thickness
     colliders work, nothing behind the far side is ever reached)                                       sp_h
  4. pad: a probe lowered to a fixed depth under the vertex; the vertex goes down by that depth minus the
     probe's distance to the collider. A distance field: exact for every vertex on its own, never steeper
     than 45 degrees and never above the collider, so a steep collider wall leaves no mesh-sized steps   sp_e
  5. shoulder: (contact, depth) blurred; the dent is the larger of required depth and blurred depth; a short
     second diffusion of that, again only allowed to deepen. Nothing is cut back after smoothing         sp_dent
The bulge ring = (wide blur - narrow blur) of the contact indicator x local mean depth: zero at the contact edge,
linear in the depth, so one global amplitude gives every contact a bulge in proportion to its own volume. No
islands, no nearest-vertex lookups.

Only nodes that exist in Blender 4.2 are used. Sockets are looked up by name AND type. A field that contains a
raycast, a proximity query or a blur is stored exactly once (Store Named Attribute) and read back as an attribute.
"""
import bpy

GROUP_VERSION = 8
COLLIDER_NODE = "SP_Colliders"
CORE_NAME = "SP_DentCore"
BULGE_NAME = "SP_Bulge"
SNAP_NAME = "SP_Snap"
SNAP_SELECT = 0.002      # blurred contact indicator below this: no closing, and the collider search is skipped
BULGE_SOFT = 1.0         # blur of the ridge weight, as a share of Ring Iterations: no mesh staircase in the ridge
SOFT_P = 16.0      # exponent of the power mean used as a soft maximum over edge neighbours (one neighbour of four: 0.90)
PAD_REACH = 0.25   # the pad probe is lowered to this x Max Depth: depth and width of the slope beside a steep collider wall

# name -> default. All floats (booleans are 0/1).
CORE_PARAMS = {
    "Dent": 1.0,
    "Max Depth": 0.03,
    "Gap": 0.0002,
    "Backface": 1.0,           # 1 = closed colliders: back faces are not a surface to rest on, and a back face seen by the probe means "inside"
    "Back Reach": 0.2,         # extra probe length used to detect "origin is inside a closed collider"
    "Deep Reach": 2.0,         # rays start at min(this x Max Depth, 0.45 x thickness): open colliders fade out, no pop
    "Normal Blur": 3.0,        # iterations, own normal
    "Dir Iterations": 12.0,    # blur of the contact-weighted normals (0 = every vertex along its own normal); set by setup
    "Dir Bias": 0.05,          # share of the own normal in the push direction
    "Front Soft": 0.0015,      # depth over which a vertex goes from "no contact" to "contact" (set by setup: 0.5 edge)
    "Pad": 1.0,                # 1 = geometric pad around the contact (0 skips the proximity query)
    "Pad Outer": 0.004,        # pad probe margin under a flat collider face, and depth of full contact (setup: 1.4 edges)
    "Smooth Iterations": 6.0,  # shoulder diffusion (set by setup from Smooth and the edge length)
    "Repair Iterations": 2.0,  # short second diffusion of the dent
}
BULGE_PARAMS = {
    "Bulge": 1.3,              # share of the displaced volume that comes back in the ring
    "Bulge Clamp": 1.0,        # ridge height <= about this x the local dent depth
    "Ring Iterations": 24.0,   # further blur of the shoulder field (set by setup from Bulge Width)
    "Ring Gain": 5.0,          # 1 / peak of the ring weight beside a straight edge (set by setup)
    "Simple Bulge": 0.0,       # 1 = fixed amplitude, no volume sums
}
WRAP_PARAMS = {
    "Use Presser": 0.0,        # 1 = faces whose vertices all have sp_presser = 1 act as collider
    "Bulge Width": 0.03,       # scene units; kept as a setting, setup converts it to Ring Iterations
}
SNAP_PARAMS = {                # sideways closing; setup converts them from the edge length L
    "Snap Inner": 0.0024,      # distance to the collider up to which a vertex moves fully (0.6 L)
    "Snap Outer": 0.0056,      # ... and beyond which it does not move (1.4 L)
    "Snap Stop": 0.0011,       # sideways distance left to the collider (0.28 L)
}
WOBBLE_PARAMS = {              # full build only: damped spring on the dent offset (simulation zone)
    "Wobble": 0.0,             # 0 = off (output equals the spring-free dent), 1 = full spring motion
    "Wobble Frequency": 3.0,   # oscillations per second of the spring
    "Wobble Damping": 0.6,     # damping ratio: 0 = rings forever, 1 = no overshoot
    "Wobble Ripples": 0.0,     # 0 = every vertex swings alone, 1 = full coupling to the neighbours: waves run outward
    "Ripple Speed": 0.3,       # how fast a wave front runs, scene units per second (setup divides by the object scale)
    "Ripple Edge": 0.005,      # mean edge length (set by setup); speed x frame time / edge = blur iterations per frame
}
PARAMS = {**CORE_PARAMS, **BULGE_PARAMS, **WRAP_PARAMS, **SNAP_PARAMS, **WOBBLE_PARAMS}
# settings a user of the full build may change; the free build keeps them at the defaults above
FREE_LOCKED = ("Dent", "Max Depth", "Gap", "Deep Reach", "Back Reach", "Dir Bias", "Pad", "Normal Blur")

_SOCK_TYPE = {"FLOAT": "VALUE", "INT": "INT", "FLOAT_VECTOR": "VECTOR", "BOOLEAN": "BOOLEAN"}


def pick(socks, name, typ=None):
    """Socket by name or identifier, optionally by socket type; enabled ones first."""
    c = [s for s in socks if s.name == name or s.identifier == name]
    if typ:
        ct = [s for s in c if s.type == typ]
        if ct:
            c = ct
        elif c:
            print("NODEWARN socket '%s' has no variant of type %s on %s, using %s" % (name, typ, c[0].node.bl_idname, c[0].type))
    if not c:
        have = ["%s/%s/%s" % (s.name, s.identifier, s.type) for s in socks]
        raise RuntimeError("SkinPress node build: no socket '%s' (type %s). Available: %s" % (name, typ, have))
    en = [s for s in c if s.enabled]
    return (en or c)[0]


def by_type(socks, typ, what):
    """First enabled socket of a type, for nodes whose socket names changed between versions."""
    c = [s for s in socks if s.type == typ]
    if not c:
        have = ["%s/%s/%s" % (s.name, s.identifier, s.type) for s in socks]
        raise RuntimeError("SkinPress node build: no %s socket for %s. Available: %s" % (typ, what, have))
    en = [s for s in c if s.enabled]
    return (en or c)[0]


class _B:
    def __init__(self, tree):
        self.t = tree
        self.n = 0

    def node(self, idname, **props):
        nd = self.t.nodes.new(idname)
        nd.location = ((self.n % 14) * 190, -(self.n // 14) * 260)
        self.n += 1
        for k, v in props.items():
            if not hasattr(nd, k):
                print("NODEWARN %s has no property %s (wanted %r)" % (idname, k, v))
                continue
            try:
                setattr(nd, k, v)
            except Exception as e:  # noqa: BLE001
                print("NODEWARN %s.%s = %r failed: %s" % (idname, k, v, e))
        return nd

    def set(self, inp, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, inp)
        elif v is not None:
            inp.default_value = v

    def math(self, op, a, b=None, c=None):
        nd = self.node("ShaderNodeMath", operation=op)
        self.set(nd.inputs[0], a)
        self.set(nd.inputs[1], b)
        self.set(nd.inputs[2], c)
        return nd.outputs[0]

    def clamp01(self, a):
        return self.math("MINIMUM", self.math("MAXIMUM", a, 0.0), 1.0)

    def vmath(self, op, a, b=None, scale=None):
        nd = self.node("ShaderNodeVectorMath", operation=op)
        self.set(nd.inputs[0], a)
        self.set(nd.inputs[1], b)
        if scale is not None:
            self.set(pick(nd.inputs, "Scale"), scale)
        if op in {"DOT_PRODUCT", "LENGTH", "DISTANCE"}:
            return pick(nd.outputs, "Value")
        return pick(nd.outputs, "Vector")

    def combine(self, x, y, z=0.0):
        nd = self.node("ShaderNodeCombineXYZ")
        self.set(pick(nd.inputs, "X"), x)
        self.set(pick(nd.inputs, "Y"), y)
        self.set(pick(nd.inputs, "Z"), z)
        return pick(nd.outputs, "Vector")

    def xyz(self, vec):
        nd = self.node("ShaderNodeSeparateXYZ")
        self.set(pick(nd.inputs, "Vector"), vec)
        return pick(nd.outputs, "X"), pick(nd.outputs, "Y"), pick(nd.outputs, "Z")

    def attr(self, name, dtype="FLOAT"):
        nd = self.node("GeometryNodeInputNamedAttribute", data_type=dtype)
        pick(nd.inputs, "Name").default_value = name
        return pick(nd.outputs, "Attribute", _SOCK_TYPE[dtype])

    def store(self, geo, name, dtype, value):
        nd = self.node("GeometryNodeStoreNamedAttribute", data_type=dtype, domain="POINT")
        self.t.links.new(geo, pick(nd.inputs, "Geometry"))
        pick(nd.inputs, "Name").default_value = name
        self.set(pick(nd.inputs, "Value", _SOCK_TYPE[dtype]), value)
        return pick(nd.outputs, "Geometry")

    def blur(self, dtype, value, iterations):
        nd = self.node("GeometryNodeBlurAttribute", data_type=dtype)
        self.set(pick(nd.inputs, "Value", _SOCK_TYPE[dtype]), value)
        self.set(pick(nd.inputs, "Iterations"), iterations)
        return pick(nd.outputs, "Value", _SOCK_TYPE[dtype])

    def total(self, value):
        """Sum of a point field over the whole mesh."""
        nd = self.node("GeometryNodeAccumulateField", data_type="FLOAT", domain="POINT")
        self.set(pick(nd.inputs, "Value", "VALUE"), value)
        return pick(nd.outputs, "Total", "VALUE")

    def switch(self, condition, false, true):
        """Float switch on a single value: the branch that is not chosen is not evaluated."""
        nd = self.node("GeometryNodeSwitch", input_type="FLOAT")
        self.set(pick(nd.inputs, "Switch"), condition)
        self.set(pick(nd.inputs, "False", "VALUE"), false)
        self.set(pick(nd.inputs, "True", "VALUE"), true)
        return pick(nd.outputs, "Output", "VALUE")

    def vswitch(self, condition, false, true):
        """Vector switch on a single value. The branch not chosen is dropped, so a non-finite value there cannot leak."""
        nd = self.node("GeometryNodeSwitch", input_type="VECTOR")
        self.set(pick(nd.inputs, "Switch"), condition)
        self.set(pick(nd.inputs, "False", "VECTOR"), false)
        self.set(pick(nd.inputs, "True", "VECTOR"), true)
        return pick(nd.outputs, "Output", "VECTOR")

    def nearest_on(self, target, position):
        """Nearest point on the faces of `target` to `position` (Geometry Proximity)."""
        nd = self.node("GeometryNodeProximity", target_element="FACES")
        self.t.links.new(target, by_type(nd.inputs, "GEOMETRY", "proximity target"))
        self.set(by_type(nd.inputs, "VECTOR", "proximity sample position"), position)
        return pick(nd.outputs, "Position", "VECTOR")

    def set_position(self, geo, offset):
        nd = self.node("GeometryNodeSetPosition")
        self.t.links.new(geo, pick(nd.inputs, "Geometry"))
        self.set(pick(nd.inputs, "Offset"), offset)
        return pick(nd.outputs, "Geometry")

    def separate(self, geo, domain, selection):
        nd = self.node("GeometryNodeSeparateGeometry", domain=domain)
        self.t.links.new(geo, pick(nd.inputs, "Geometry"))
        self.set(pick(nd.inputs, "Selection"), selection)
        return pick(nd.outputs, "Selection")


LIP_ROUNDS = 6         # blur-and-put-back rounds on the finished dent
LIP_SHARE = 0.2        # blur passes per round, as a share of the shoulder's iterations

def _new_group(name, geo_inputs, float_inputs):
    t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for g in geo_inputs:
        t.interface.new_socket(name=g, in_out="INPUT", socket_type="NodeSocketGeometry")
    for k in float_inputs:
        t.interface.new_socket(name=k, in_out="INPUT", socket_type="NodeSocketFloat")
    t.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    t["skinpress_version"] = GROUP_VERSION
    b = _B(t)
    gin = b.node("NodeGroupInput")
    gout = b.node("NodeGroupOutput")
    P = {k: pick(gin.outputs, k, "VALUE") for k in float_inputs}
    G = {g: pick(gin.outputs, g, "GEOMETRY") for g in geo_inputs}
    return t, b, G, P, pick(gout.inputs, "Geometry", "GEOMETRY")


# ----------------------------------------------------------------------------- dent core
def build_core(name=CORE_NAME):
    """Dent only. Reads sp_thick, sp_m. Leaves sp_n, sp_p0, sp_dir, sp_h1, sp_h, sp_e, sp_c, sp_f1, sp_t, sp_dent."""
    t, b, G, P, out = _new_group(name, ("Geometry", "Colliders"), list(CORE_PARAMS))
    geo0, colliders = G["Geometry"], G["Colliders"]
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    nrm = b.node("GeometryNodeInputNormal").outputs[0]
    thick = b.attr("sp_thick")
    m = b.attr("sp_m")
    front_soft = b.math("MAXIMUM", P["Front Soft"], 1e-6)

    # own normal, lightly blurred
    g = b.store(geo0, "sp_n", "FLOAT_VECTOR", b.vmath("NORMALIZE", b.blur("FLOAT_VECTOR", nrm, P["Normal Blur"])))
    N0 = b.attr("sp_n", "FLOAT_VECTOR")

    # depth limits per vertex: never deeper than Max Depth or 0.45 x rest thickness; rays start at depth Din
    half_thick = b.math("MULTIPLY", thick, 0.45)
    Dm = b.math("MINIMUM", P["Max Depth"], half_thick)
    Din = b.math("MAXIMUM", Dm, b.math("MINIMUM", b.math("MULTIPLY", P["Max Depth"], P["Deep Reach"]), half_thick))
    DG = b.math("ADD", Dm, P["Gap"])
    DinG = b.math("ADD", Din, P["Gap"])
    fade_len = b.math("MAXIMUM", b.math("MULTIPLY", b.math("SUBTRACT", Din, Dm), 0.5), 1e-6)
    closed = b.math("GREATER_THAN", P["Backface"], 0.5)
    scale = b.math("MULTIPLY", P["Dent"], m)

    def cast(direction, length):
        """Ray from depth Din under the vertex outward along `direction`.
        Returns (depth the vertex has to go down along -direction to clear the first surface, incl. Gap;
                 1 where the first hit is a back face of a closed collider;
                 1 where the hit face lies across the ray, 0 where it is a steep wall)."""
        rc = b.node("GeometryNodeRaycast")
        t.links.new(colliders, pick(rc.inputs, "Target Geometry"))
        b.set(pick(rc.inputs, "Source Position"), b.vmath("SUBTRACT", pos, b.vmath("SCALE", direction, scale=Din)))
        b.set(pick(rc.inputs, "Ray Direction"), direction)
        b.set(pick(rc.inputs, "Ray Length"), length)
        is_hit = b.math("MULTIPLY", pick(rc.outputs, "Is Hit"), 1.0)
        t_hit = pick(rc.outputs, "Hit Distance")
        along = b.vmath("DOT_PRODUCT", pick(rc.outputs, "Hit Normal"), direction)
        facing = b.math("MULTIPLY", b.math("GREATER_THAN", along, 0.0), P["Backface"])
        front = b.math("MULTIPLY", is_hit, b.math("SUBTRACT", 1.0, facing))
        back = b.math("MULTIPLY", is_hit, facing)
        pen = b.math("MINIMUM", b.math("MAXIMUM", b.math("SUBTRACT", DinG, t_hit), 0.0), DG)
        # open colliders deeper than Max Depth: held, then faded out as the surface nears the ray origin (no pop)
        fade = b.math("MINIMUM", b.math("DIVIDE", b.math("MAXIMUM", t_hit, 0.0), fade_len), 1.0)
        fade = b.math("MAXIMUM", fade, closed)
        flat = b.clamp01(b.math("MULTIPLY_ADD", b.math("MULTIPLY", along, along), 3.0, -0.6))
        return b.math("MULTIPLY", front, b.math("MULTIPLY", pen, fade)), back, flat

    # --- 1. probe along the own normal: contact weight, and "the origin is inside a closed collider" -----------
    # Only this ray is long (Back Reach) and only this one may answer "inside": it runs along the plain normal, so
    # it cannot lean into the open end of a strap or tube the way a shared direction can.
    d0, back0, _flat0 = cast(N0, b.math("ADD", DinG, b.math("MULTIPLY", P["Back Reach"], P["Backface"])))
    g = b.store(g, "sp_p0", "FLOAT_VECTOR", b.combine(b.math("MULTIPLY", d0, scale),
                                                       b.math("MULTIPLY", b.math("MULTIPLY", back0, Dm), scale)))
    p0x, p0y, _ = b.xyz(b.attr("sp_p0", "FLOAT_VECTOR"))

    # --- 2. one push direction per contact area ------------------------------------------------------------------
    c0 = b.math("MINIMUM", b.math("DIVIDE", b.math("MAXIMUM", p0x, p0y), front_soft), 1.0)
    shared = b.blur("FLOAT_VECTOR", b.vmath("SCALE", N0, scale=c0), P["Dir Iterations"])
    g = b.store(g, "sp_dir", "FLOAT_VECTOR",
                b.vmath("NORMALIZE", b.vmath("ADD", shared, b.vmath("SCALE", N0, scale=P["Dir Bias"]))))
    Dv = b.attr("sp_dir", "FLOAT_VECTOR")

    # --- 3. required depth along the shared direction (ends Gap above the rest surface) ----------------------------
    # A leaning ray whose first hit is a back face (it started inside another part of a closed collider, or slipped
    # into an open end) has no answer of its own: the probe's depth stands in.
    d1, back1, flat1 = cast(Dv, DinG)
    g = b.store(g, "sp_h1", "FLOAT_VECTOR", b.combine(
        b.math("MAXIMUM", b.math("MAXIMUM", b.math("MULTIPLY", d1, scale), p0y), b.math("MULTIPLY", back1, p0x)), flat1))
    hA, flatA, _ = b.xyz(b.attr("sp_h1", "FLOAT_VECTOR"))
    g = b.store(g, "sp_h", "FLOAT", hA)
    hA = b.attr("sp_h")

    # --- 4. geometric pad --------------------------------------------------------------------------------------------
    # The required depth sp_h is exact but as steep as the collider: beside a wall that runs almost along the push
    # direction it changes by centimetres from one vertex row to the next, and every later blur turns those steps
    # into a chain of bumps along the rim that crawls when the collider moves. The pad is the same collider seen
    # as a distance field: a probe is lowered to depth Z under the vertex, the vertex goes down by Z minus the
    # probe's distance to the collider. That is exact for every vertex on its own (no neighbours involved), never
    # above the collider, and never steeper than 45 degrees, so the mesh can carry it.
    # Z is PAD_REACH x Max Depth. Only a vertex beside the edge of a flat collider face (a box, a strap) that is
    # deeper than that lowers its probe to just under its neighbours' depth, so no skin edge cuts the corner.
    Hn = b.math("ADD", P["Max Depth"], P["Gap"])
    xp = b.math("POWER", b.math("MAXIMUM", b.math("DIVIDE", b.math("MULTIPLY", hA, flatA), Hn), 0.0), SOFT_P)
    xs = b.math("MULTIPLY", b.math("POWER", b.blur("FLOAT", xp, 1), 1.0 / SOFT_P), Hn)
    outside = b.math("SUBTRACT", 1.0, b.math("MINIMUM", b.math("DIVIDE", hA, front_soft), 1.0))
    Z = b.math("MINIMUM", b.math("MAXIMUM", b.math("MULTIPLY", Hn, PAD_REACH),
                                 b.math("MULTIPLY", b.math("ADD", xs, P["Pad Outer"]), outside)), DG)
    probe = b.vmath("SUBTRACT", pos, b.vmath("SCALE", Dv, scale=Z))
    free = b.vmath("DISTANCE", probe, b.nearest_on(colliders, probe))
    pad = b.math("MULTIPLY", b.math("MAXIMUM", b.math("SUBTRACT", Z, free), 0.0), scale)
    g = b.store(g, "sp_e", "FLOAT", b.switch(b.math("GREATER_THAN", P["Pad"], 0.5), hA, b.math("MAXIMUM", hA, pad)))
    eA = b.attr("sp_e")

    # --- 5. shoulder by diffusion; the dent is the larger of required and diffused depth -------------------------
    # the contact flag rises over the width of a vertex row, not at one vertex: no staircase in the bulge ring
    g = b.store(g, "sp_c", "FLOAT", b.math("MINIMUM", b.math("DIVIDE", eA, b.math("MAXIMUM", P["Pad Outer"], 1e-6)), 1.0))
    g = b.store(g, "sp_f1", "FLOAT_VECTOR",
                b.blur("FLOAT_VECTOR", b.combine(b.attr("sp_c"), eA), P["Smooth Iterations"]))
    _c1, e1, _ = b.xyz(b.attr("sp_f1", "FLOAT_VECTOR"))
    g = b.store(g, "sp_t", "FLOAT", b.math("MAXIMUM", eA, b.math("MULTIPLY", e1, m)))
    t2 = b.math("MULTIPLY", b.blur("FLOAT", b.attr("sp_t"), P["Repair Iterations"]), m)
    g = b.store(g, "sp_dent", "FLOAT", b.math("MAXIMUM", eA, t2))

    g = b.set_position(g, b.vmath("SCALE", Dv, scale=b.math("MULTIPLY", b.attr("sp_dent"), -1.0)))
    t.links.new(g, out)
    return t




# ----------------------------------------------------------------------------- sideways closing
def build_snap(name=SNAP_NAME):
    """Closes the slit between skin and collider: vertices beside a contact move toward the nearest collider point,
    only across the push direction, and stop Snap Stop short of it. Reads sp_dir, sp_f1, sp_m."""
    t, b, G, P, out = _new_group(name, ("Geometry", "Colliders"), list(SNAP_PARAMS))
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    Dv = b.attr("sp_dir", "FLOAT_VECTOR")
    v = b.vmath("SUBTRACT", b.nearest_on(G["Colliders"], pos), pos)
    dist = b.vmath("LENGTH", v)
    lat = b.vmath("SUBTRACT", v, b.vmath("SCALE", Dv, scale=b.vmath("DOT_PRODUCT", v, Dv)))
    ll = b.vmath("LENGTH", lat)
    tf = b.clamp01(b.math("DIVIDE", b.math("SUBTRACT", P["Snap Outer"], dist),
                          b.math("MAXIMUM", b.math("SUBTRACT", P["Snap Outer"], P["Snap Inner"]), 1e-6)))
    fall = b.math("MULTIPLY", b.math("MULTIPLY", tf, tf), b.math("SUBTRACT", 3.0, b.math("MULTIPLY", tf, 2.0)))
    c1 = b.xyz(b.attr("sp_f1", "FLOAT_VECTOR"))[0]      # blurred contact indicator: only skin in or beside a contact
    near = b.clamp01(b.math("MULTIPLY", b.math("SUBTRACT", c1, SNAP_SELECT), 20.0))
    keep = b.clamp01(b.math("DIVIDE", b.math("SUBTRACT", ll, P["Snap Stop"]), b.math("MAXIMUM", ll, 1e-6)))
    w = b.math("MULTIPLY", b.math("MULTIPLY", fall, near),
               b.math("MULTIPLY", keep, b.math("MULTIPLY", b.attr("sp_m"), 0.75)))
    g = b.store(G["Geometry"], "sp_snap", "FLOAT_VECTOR", b.vmath("SCALE", lat, scale=w))
    # the nearest-point search is the costly part: run it only on vertices in or beside a contact
    sel = b.math("MULTIPLY", b.math("GREATER_THAN", c1, SNAP_SELECT), b.math("GREATER_THAN", b.attr("sp_m"), 0.0))
    t.links.new(sel, pick(g.node.inputs, "Selection"))
    g = b.set_position(g, b.attr("sp_snap", "FLOAT_VECTOR"))
    t.links.new(g, out)
    return t


def _shared(name, builder):
    """The core and bulge groups hold no settings, so every modifier group shares one copy."""
    g = bpy.data.node_groups.get(name)
    if g is not None and g.get("skinpress_version") == GROUP_VERSION:
        return g
    return builder(name)


# ----------------------------------------------------------------------------- wobble


# ----------------------------------------------------------------------------- modifier group
def add_lip_smooth(b, rest_geo, g, P, rounds=LIP_ROUNDS):
    """Takes the per-vertex steps out of the rim of a dent. The whole displacement is blurred, then every vertex that
    a pressing object needs deeper (sp_h along sp_dir) is put back down; a few rounds give a smooth lip that still
    does not cross the collider."""
    t = b.t
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    nd = b.node("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
    t.links.new(rest_geo, pick(nd.inputs, "Geometry", "GEOMETRY"))
    b.set(pick(nd.inputs, "Value", "VECTOR"), pos)
    t.links.new(pick(b.node("GeometryNodeInputIndex").outputs, "Index"), pick(nd.inputs, "Index"))
    rest = pick(nd.outputs, "Value", "VECTOR")
    g = b.store(g, "sp_q", "FLOAT_VECTOR", rest)
    g = b.store(g, "sp_d", "FLOAT_VECTOR", b.vmath("SUBTRACT", pos, b.attr("sp_q", "FLOAT_VECTOR")))
    n_it = b.math("MAXIMUM", b.math("CEIL", b.math("MULTIPLY", P["Smooth Iterations"], LIP_SHARE)), 1.0)
    d_dir = b.attr("sp_dir", "FLOAT_VECTOR")
    for _ in range(rounds):
        g = b.store(g, "sp_ds", "FLOAT_VECTOR", b.blur("FLOAT_VECTOR", b.attr("sp_d", "FLOAT_VECTOR"), n_it))
        ds = b.attr("sp_ds", "FLOAT_VECTOR")
        depth = b.math("MULTIPLY", b.vmath("DOT_PRODUCT", ds, d_dir), -1.0)
        need = b.attr("sp_h")
        short = b.math("MULTIPLY", b.math("MAXIMUM", b.math("SUBTRACT", need, depth), 0.0),
                       b.math("GREATER_THAN", need, 1e-6))
        ds = b.vmath("SUBTRACT", ds, b.vmath("SCALE", d_dir, scale=short))
        g = b.store(g, "sp_d", "FLOAT_VECTOR", ds)
    # masked vertices stay where they were
    delta = b.vmath("SCALE", b.attr("sp_d", "FLOAT_VECTOR"), scale=b.attr("sp_m"))
    new = b.vmath("ADD", b.attr("sp_q", "FLOAT_VECTOR"), delta)
    return b.set_position(g, b.vmath("SUBTRACT", new, pos))


def build(name="SkinPress", variant="full"):
    """Create and return a new modifier node group. Geometry in, geometry out. variant: "full" or "free"."""
    if variant not in ("full", "free"):
        raise ValueError("SkinPress: variant must be 'full' or 'free', not %r" % (variant,))
    t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    t.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    try:
        t.is_modifier = True
    except Exception:  # noqa: BLE001
        pass
    t["skinpress_version"] = GROUP_VERSION
    t["skinpress_variant"] = variant
    b = _B(t)
    gin = b.node("NodeGroupInput")
    gout = b.node("NodeGroupOutput")
    geo0 = gin.outputs[0]

    names = list(CORE_PARAMS) + list(WRAP_PARAMS) + list(SNAP_PARAMS) + (
        list(BULGE_PARAMS) + list(WOBBLE_PARAMS) if variant == "full" else [])
    P = {}
    for key in names:
        nd = b.node("ShaderNodeValue")
        nd.name = nd.label = "P_" + key
        nd.outputs[0].default_value = PARAMS[key]
        P[key] = nd.outputs[0]

    # collider geometry: collection (relative) + Presser faces of the incoming mesh
    ci = b.node("GeometryNodeCollectionInfo", transform_space="RELATIVE")
    ci.name = COLLIDER_NODE
    ri = b.node("GeometryNodeRealizeInstances")
    t.links.new(ci.outputs[0], pick(ri.inputs, "Geometry"))
    presser_sel = b.math("MULTIPLY", b.math("GREATER_THAN", b.attr("sp_presser"), 0.99), P["Use Presser"])
    presser_geo = b.separate(geo0, "FACE", presser_sel)
    join = b.node("GeometryNodeJoinGeometry")
    t.links.new(pick(ri.outputs, "Geometry"), join.inputs[0])
    t.links.new(presser_geo, join.inputs[0])

    core = b.node("GeometryNodeGroup", node_tree=_shared(CORE_NAME, build_core))
    core.name = "SP_Core"
    t.links.new(geo0, pick(core.inputs, "Geometry", "GEOMETRY"))
    t.links.new(join.outputs[0], pick(core.inputs, "Colliders", "GEOMETRY"))
    for key in CORE_PARAMS:
        t.links.new(P[key], pick(core.inputs, key, "VALUE"))
    g = pick(core.outputs, "Geometry", "GEOMETRY")


    g = add_lip_smooth(b, geo0, g, P)

    snap = b.node("GeometryNodeGroup", node_tree=_shared(SNAP_NAME, build_snap))
    snap.name = "SP_Snap"
    t.links.new(g, pick(snap.inputs, "Geometry", "GEOMETRY"))
    t.links.new(join.outputs[0], pick(snap.inputs, "Colliders", "GEOMETRY"))
    for key in SNAP_PARAMS:
        t.links.new(P[key], pick(snap.inputs, key, "VALUE"))
    g = pick(snap.outputs, "Geometry", "GEOMETRY")
    t.links.new(g, gout.inputs[0])
    return t


def has_param(group, name):
    return group.nodes.get("P_" + name) is not None


def set_param(group, name, value, force=False):
    """force=True is for setup's own density conversions; user code leaves it off."""
    nd = group.nodes.get("P_" + name)
    if nd is None:
        raise KeyError("SkinPress: unknown parameter %r (this group has %s)" % (
            name, sorted(n.name[2:] for n in group.nodes if n.name.startswith("P_"))))
    if not force and group.get("skinpress_variant") == "free" and name in FREE_LOCKED:
        raise PermissionError("SkinPress Free: setting %r is locked" % name)
    nd.outputs[0].default_value = float(value)


def get_param(group, name):
    return group.nodes["P_" + name].outputs[0].default_value


def set_colliders(group, collection):
    group.nodes[COLLIDER_NODE].inputs[0].default_value = collection
