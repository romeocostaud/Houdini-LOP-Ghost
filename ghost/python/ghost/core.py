# DISCLAIMER: Claude ENTIRELY wrote this. I'm not taking credit for it at all,
# I just had the idea, gave instructions, and mainly complained. I wanted a
# proper solution to the itch, and vibe coding gave me the scratch. Solaris
# has no ghosting (no template flag, SideFX says so), so for years I merged
# stuff in, worked, and unplugged it again. I got bored of that, so this is my
# approach: I asked for a ghost I can toggle without wiring anything, then a
# chooser to find nodes by name or color because I have tons of LOP nodes,
# then Proxy and Bounding Box display per ghost, Clay and Textured looks, an
# opacity slider, and a button to remove everything. Several times I said "no,
# not like that". Then it worked.
#
# Fork it, mod it, reuse it, I don't mind. Found a bug? Tell me, or better,
# break it on purpose and prove you're smarter than the AI.

import time
import hou
from pxr import Sdf, Usd, UsdGeom, UsdUtils, Gf

GHOST_ROOT = "/__ghost"
LOOK_ROOT = GHOST_ROOT + "/__look"
LOOK_MAT = LOOK_ROOT + "/ghostMaterial"
SKIP_ROOTS = {"HoudiniLayerInfo", "Render"}
MODES = ("proxy", "render", "bounds", "hidden")
LIGHT_TYPES = {"DomeLight", "DomeLight_1", "DistantLight", "RectLight", "SphereLight",
               "DiskLight", "CylinderLight", "GeometryLight", "PortalLight", "PluginLight"}
_LEAF_TYPES = {"Mesh", "BasisCurves", "Points", "PointInstancer", "Camera", "Volume",
               "Cube", "Sphere", "Cylinder", "Cone", "Capsule", "Plane", "NurbsPatch"}

_CUSTOM = hou.lopViewportOverridesLayer.Custom
_SELECTABLE = hou.lopViewportOverridesLayer.Selectable


def _safe_name(text):
    out = "".join(c if (c.isalnum() or c == "_") else "_" for c in text.strip("/"))
    if not out or out[0].isdigit():
        out = "n" + out
    return out


def lop_network_for(node):
    while node is not None:
        if isinstance(node, hou.LopNetwork):
            return node
        node = node.parent()
    return None


class Ghost(object):

    def __init__(self, node):
        self.session_id = node.sessionId()
        self.ghost_id = _safe_name(node.path())
        self.enabled = True
        self.auto_refresh = True
        self.look = "ghost"
        self.modes = {}
        self.excluded = set()
        self.rev = 0
        self.roots = []
        self.layer = Sdf.Layer.CreateAnonymous("ghost_%s.usda" % self.ghost_id)
        self.stage = None
        self.dirty_since = None
        self.last_refresh = 0.0
        self.message = ""

    def node(self):
        try:
            return hou.nodeBySessionId(self.session_id)
        except Exception:
            return None

    def label(self):
        n = self.node()
        return n.path() if n else "(deleted)"

    def name(self):
        n = self.node()
        return n.name() if n else "(deleted)"

    @property
    def prim_root(self):
        return "%s/%s" % (GHOST_ROOT, self.ghost_id)

    @property
    def usd_name(self):
        return "%s_v%d" % (self.ghost_id, self.rev)

    def usd_path(self, ghost_path):
        return "%s/%s%s" % (GHOST_ROOT, self.usd_name, str(ghost_path)[len(self.prim_root):])

    def to_ghost_path(self, src_path):
        return self.prim_root + str(src_path)

    def to_source_path(self, ghost_path):
        ghost_path = str(ghost_path)
        if ghost_path.startswith(self.prim_root + "/"):
            return ghost_path[len(self.prim_root):]
        return None

    def source_prim(self, ghost_path):
        src = self.to_source_path(ghost_path)
        if src is None or self.stage is None:
            return None
        prim = self.stage.GetPrimAtPath(src)
        return prim if prim else None

    def snapshot(self):
        node = self.node()
        if node is None:
            self.message = "Node deleted"
            return False
        t0 = time.time()
        try:
            stage = node.stage()
            if stage is None:
                self.message = "Node has no output (errors?)"
                return False
            flat = UsdUtils.FlattenLayerStack(stage)
        except Exception as exc:
            self.message = "Cannot read node: %s" % str(exc).strip().splitlines()[-1][:120]
            return False
        self.layer.TransferContent(flat)
        if self.stage is None:
            self.stage = Usd.Stage.Open(self.layer, Usd.Stage.LoadAll)
        self.roots = [p.name for p in self.layer.rootPrims
                      if p.name not in SKIP_ROOTS and not p.name.startswith("__")]
        self.last_refresh = time.time()
        self.dirty_since = None
        self.message = "Updated in %.2f s" % (self.last_refresh - t0)
        return True

    def light_paths(self):
        out = []

        def visit(spec):
            for child in spec.nameChildren:
                if child.typeName in LIGHT_TYPES:
                    out.append(child.path)
                else:
                    visit(child)
        for root in self.roots:
            spec = self.layer.GetPrimAtPath("/" + root)
            if spec:
                visit(spec)
        return out


class GhostManager(object):

    def __init__(self, network):
        self.network_path = network.path()
        self.ghosts = []
        self.opacity = 0.3
        self.look = "ghost"
        self.suspended = False
        self.tint = (0.55, 0.6, 0.66)
        self.selectable = False
        self.hide_duplicates = True
        self.poly_budget = 5000000
        self.duplicates = {}
        self._display_sid = None
        self._listeners = []

    def network(self):
        return hou.node(self.network_path)

    def display_node(self):
        net = self.network()
        try:
            return net.displayNode() if net is not None else None
        except Exception:
            return None

    def _any_lop(self):
        net = self.network()
        if net is None:
            return None
        disp = self.display_node()
        if disp is not None:
            return disp
        for child in net.children():
            if isinstance(child, hou.LopNode):
                return child
        return None

    def _overrides(self):
        net, lop = self.network(), self._any_lop()
        if net is None or lop is None:
            return None
        return net.viewportOverrides(lop, active_layer=_CUSTOM)

    def add_listener(self, fn):
        if fn not in self._listeners:
            self._listeners.append(fn)

    def remove_listener(self, fn):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _notify(self):
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                pass

    def find(self, node):
        sid = node.sessionId()
        for g in self.ghosts:
            if g.session_id == sid:
                return g
        return None

    def ghost_for_path(self, prim_path):
        prim_path = str(prim_path)
        for g in self.ghosts:
            if prim_path == g.prim_root or prim_path.startswith(g.prim_root + "/"):
                return g
        return None

    def is_downstream_of_display(self, ghost):
        node, disp = ghost.node(), self.display_node()
        if node is None or disp is None or node == disp:
            return False
        try:
            return disp in node.inputAncestors()
        except Exception:
            return False

    def mode_of(self, prim_path):
        prim_path = str(prim_path)
        ghost = self.ghost_for_path(prim_path)
        if ghost is None:
            return ("proxy", False)
        if prim_path == ghost.prim_root:
            found = set(ghost.modes.get(ghost.prim_root + "/" + r, "proxy") for r in ghost.roots)
            return (found.pop() if len(found) == 1 else "proxy", True)
        if prim_path in ghost.modes:
            return (ghost.modes[prim_path], True)
        best = None
        for p, m in ghost.modes.items():
            if prim_path.startswith(p + "/") and (best is None or len(p) > len(best[0])):
                best = (p, m)
        return ((best[1] if best else "proxy"), False)

    def children(self, ghost_path):
        ghost = self.ghost_for_path(ghost_path)
        if ghost is None or ghost.stage is None:
            return []
        if str(ghost_path) == ghost.prim_root:
            out = [ghost.prim_root + "/" + r for r in ghost.roots]
            return [p for p in out if p not in ghost.excluded]
        prim = ghost.source_prim(ghost_path)
        if prim is None or prim.IsInstance():
            return []
        out = [ghost.to_ghost_path(c.GetPath()) for c in prim.GetChildren()
               if c.GetName() != "HoudiniLayerInfo"]
        return [p for p in out if p not in ghost.excluded]

    def has_children(self, ghost_path):
        ghost = self.ghost_for_path(ghost_path)
        if ghost is None:
            return False
        if str(ghost_path) == ghost.prim_root:
            return bool(ghost.roots)
        prim = ghost.source_prim(ghost_path)
        if prim is None or prim.IsInstance():
            return False
        return bool(prim.GetChildren())

    def type_name(self, ghost_path):
        ghost = self.ghost_for_path(ghost_path)
        prim = ghost.source_prim(ghost_path) if ghost else None
        if prim is None:
            return ""
        return "Instance" if prim.IsInstance() else (prim.GetTypeName() or "")

    def add(self, node):
        if not isinstance(node, hou.LopNode):
            raise ValueError("%s is not a LOP node" % node.path())
        net = lop_network_for(node)
        if net is None or net.path() != self.network_path:
            raise ValueError("%s is not in %s" % (node.path(), self.network_path))
        ghost = self.find(node)
        if ghost is None:
            ghost = Ghost(node)
            ghost.look = self.look
            if not ghost.snapshot():
                raise RuntimeError("Cannot ghost %s: %s" % (node.path(), ghost.message))
            self.ghosts.append(ghost)
        else:
            ghost.enabled = True
        self.rebuild()
        return ghost

    def remove(self, ghost):
        if ghost in self.ghosts:
            self.ghosts.remove(ghost)
            self.duplicates.pop(ghost.ghost_id, None)
        self.rebuild()

    def clear(self):
        self.ghosts = []
        self.duplicates = {}
        self._remove_everything()
        self._notify()

    def set_mode(self, prim_paths, mode):
        if mode is not None and mode not in MODES:
            raise ValueError(mode)
        targets = []
        for path in [str(p) for p in prim_paths]:
            ghost = self.ghost_for_path(path)
            if ghost is None:
                continue
            if path == ghost.prim_root:
                targets += [(ghost, ghost.prim_root + "/" + r) for r in ghost.roots]
            else:
                targets.append((ghost, path))
        if not targets:
            return False
        if mode == "render":
            polys = self.render_cost([t for _, t in targets])
            if polys > self.poly_budget and hou.isUIAvailable():
                choice = hou.ui.displayMessage(
                    "Render geometry for this selection adds about %s polygons to the "
                    "viewport (budget %s)." % (format(polys, ","), format(self.poly_budget, ",")),
                    buttons=("Show Render", "Cancel"), default_choice=1, close_choice=1,
                    title="Ghost", severity=hou.severityType.Warning)
                if choice != 0:
                    return False
        for ghost, t in targets:
            for existing in list(ghost.modes):
                if existing.startswith(t + "/"):
                    del ghost.modes[existing]
            ghost.modes.pop(t, None)
            if mode is not None and mode != self.mode_of(t)[0]:
                ghost.modes[t] = mode
        for ghost in set(g for g, _ in targets):
            ghost.rev += 1
        self.rebuild()
        return True

    def exclude(self, prim_paths):
        for path in [str(p) for p in prim_paths]:
            ghost = self.ghost_for_path(path)
            if ghost is None:
                continue
            if path == ghost.prim_root:
                self.ghosts.remove(ghost)
                self.duplicates.pop(ghost.ghost_id, None)
                continue
            for existing in list(ghost.modes):
                if existing == path or existing.startswith(path + "/"):
                    del ghost.modes[existing]
            for existing in list(ghost.excluded):
                if existing.startswith(path + "/"):
                    ghost.excluded.discard(existing)
            ghost.excluded.add(path)
            ghost.rev += 1
        self.rebuild()

    def restore_excluded(self, ghost):
        ghost.excluded = set()
        ghost.rev += 1
        self.rebuild()

    def set_enabled(self, ghost, enabled):
        ghost.enabled = bool(enabled)
        self.rebuild()

    def set_auto_refresh(self, ghost, flag):
        ghost.auto_refresh = bool(flag)
        self._notify()

    def set_global_look(self, look):
        self.look = look
        for g in self.ghosts:
            g.look = look
            g.rev += 1
        self.rebuild()

    def set_opacity(self, value):
        self.opacity = max(0.02, min(1.0, float(value)))
        ov = self._overrides()
        if ov is None or not self.ghosts:
            return
        with ov as edit:
            attr = edit.layer().GetAttributeAtPath(LOOK_MAT + "/surface.inputs:opacity")
            if attr:
                attr.default = self.opacity

    def set_hide_duplicates(self, flag):
        self.hide_duplicates = bool(flag)
        self.rebuild()

    def refresh(self, ghost=None):
        for g in ([ghost] if ghost else list(self.ghosts)):
            g.snapshot()
        self.rebuild()

    def render_cost(self, ghost_paths):
        total, cache = 0, {}
        for path in ghost_paths:
            ghost = self.ghost_for_path(path)
            prim = ghost.source_prim(path) if ghost else None
            if prim is None:
                continue
            it = iter(Usd.PrimRange(prim))
            for p in it:
                if p.IsInstance():
                    key = str(p.GetPrototype().GetPath())
                    if key not in cache:
                        cache[key] = _render_faces(p.GetPrototype())
                    total += cache[key]
                    it.PruneChildren()
                elif _purpose(p, authored_only=True) == "proxy":
                    it.PruneChildren()
                elif p.IsA(UsdGeom.Mesh):
                    total += _faces(p)
        return total

    def _remove_everything(self):
        ov = self._overrides()
        if ov is None:
            return
        with ov as edit:
            layer = edit.layer()
            root = layer.GetPrimAtPath(GHOST_ROOT)
            if root:
                del layer.pseudoRoot.nameChildren[root.name]
            try:
                edit.clear(_SELECTABLE, GHOST_ROOT)
            except Exception:
                pass

    def rebuild(self):
        if not self.ghosts:
            self._remove_everything()
            self._notify()
            return
        ov = self._overrides()
        if ov is None:
            return
        self.suspended = self._rendering()
        self._update_duplicates()
        plans = {g.ghost_id: self._plan(g) for g in self.ghosts if g.enabled}
        with ov as edit:
            layer = edit.layer()
            with Sdf.ChangeBlock():
                root = layer.GetPrimAtPath(GHOST_ROOT) or Sdf.CreatePrimInLayer(layer, GHOST_ROOT)
                root.specifier = Sdf.SpecifierDef
                root.typeName = "Xform"
                root.kind = "group"
                self._author_look(layer)
                keep = set(g.usd_name for g in self.ghosts) | {LOOK_ROOT.rsplit("/", 1)[1]}
                for child in list(root.nameChildren):
                    if child.name not in keep:
                        del root.nameChildren[child.name]
                for g in self.ghosts:
                    self._author_ghost(layer, g, plans.get(g.ghost_id))
        self._apply_selectable()
        self._notify()

    def _author_look(self, layer):
        scope = layer.GetPrimAtPath(LOOK_ROOT) or Sdf.CreatePrimInLayer(layer, LOOK_ROOT)
        scope.specifier = Sdf.SpecifierDef
        scope.typeName = "Scope"
        mat = layer.GetPrimAtPath(LOOK_MAT) or Sdf.CreatePrimInLayer(layer, LOOK_MAT)
        mat.specifier = Sdf.SpecifierDef
        mat.typeName = "Material"
        sh = layer.GetPrimAtPath(LOOK_MAT + "/surface") or Sdf.CreatePrimInLayer(layer, LOOK_MAT + "/surface")
        sh.specifier = Sdf.SpecifierDef
        sh.typeName = "Shader"
        _set_attr(sh, "info:id", Sdf.ValueTypeNames.Token, "UsdPreviewSurface", uniform=True)
        _set_attr(sh, "inputs:diffuseColor", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*self.tint))
        _set_attr(sh, "inputs:opacity", Sdf.ValueTypeNames.Float, self.opacity)
        _set_attr(sh, "inputs:roughness", Sdf.ValueTypeNames.Float, 0.85)
        if not sh.attributes.get("outputs:surface"):
            Sdf.AttributeSpec(sh, "outputs:surface", Sdf.ValueTypeNames.Token)
        mout = mat.attributes.get("outputs:surface") or Sdf.AttributeSpec(
            mat, "outputs:surface", Sdf.ValueTypeNames.Token)
        mout.connectionPathList.explicitItems = [Sdf.Path(LOOK_MAT + "/surface.outputs:surface")]

    def _author_ghost(self, layer, g, plan):
        top = g.usd_path(g.prim_root)
        gr = layer.GetPrimAtPath(top) or Sdf.CreatePrimInLayer(layer, top)
        gr.specifier = Sdf.SpecifierDef
        gr.typeName = "Xform"
        gr.kind = "group"
        rel = gr.relationships.get("material:binding")
        if g.look == "ghost":
            _bind(gr)
        else:
            if rel:
                gr.RemoveProperty(rel)
            gr.ClearInfo("apiSchemas")
        if g.enabled and not self.suspended:
            gr.ClearInfo("active")
        else:
            gr.active = False
        for child in list(gr.nameChildren):
            if child.name not in g.roots:
                del gr.nameChildren[child.name]
        for r in g.roots:
            path = "%s/%s" % (top, r)
            spec = layer.GetPrimAtPath(path) or Sdf.CreatePrimInLayer(layer, path)
            spec.specifier = Sdf.SpecifierDef
            ref = Sdf.Reference(g.layer.identifier, "/" + r)
            if list(spec.referenceList.prependedItems) != [ref]:
                spec.referenceList.ClearEdits()
                spec.referenceList.Prepend(ref)
            for c in list(spec.nameChildren):
                del spec.nameChildren[c.name]
            for prop in list(spec.properties):
                spec.RemoveProperty(prop)
            for key in ("kind", "instanceable", "active"):
                spec.ClearInfo(key)
        if not g.enabled or self.suspended or plan is None:
            return
        for lp in g.light_paths():
            _over(layer, g.usd_path(g.to_ghost_path(lp))).active = False
        for path in plan["group"]:
            _over(layer, g.usd_path(path)).kind = "group"
        for path, fields in plan["edits"].items():
            spec = _over(layer, g.usd_path(path))
            for key, value in fields.items():
                if key == "instanceable":
                    spec.instanceable = value
                elif key == "active":
                    spec.active = value
                elif key == "kind":
                    spec.kind = value
                elif key == "visibility":
                    _set_attr(spec, "visibility", Sdf.ValueTypeNames.Token, value)
                elif key == "purpose":
                    _set_attr(spec, "purpose", Sdf.ValueTypeNames.Token, value, uniform=True)
                elif key == "model:drawMode":
                    _set_attr(spec, "model:drawMode", Sdf.ValueTypeNames.Token, value, uniform=True)
                elif key == "model:applyDrawMode":
                    _set_attr(spec, "model:applyDrawMode", Sdf.ValueTypeNames.Bool, value, uniform=True)

    def _plan(self, g):
        edits, groups = {}, set()
        if self.hide_duplicates:
            for path in self.duplicates.get(g.ghost_id, ()):
                edits.setdefault(path, {})["visibility"] = "invisible"
        for path in g.excluded:
            edits.setdefault(path, {})["active"] = False
        if g.stage is None:
            return {"edits": edits, "group": groups}
        for path, mode in sorted(g.modes.items()):
            prim = g.source_prim(path)
            if prim is None:
                continue
            if mode == "hidden":
                edits.setdefault(path, {})["visibility"] = "invisible"
            elif mode == "bounds":
                self._plan_bounds(g, prim, edits, groups)
            elif mode == "render":
                self._plan_render(g, prim, edits)
        return {"edits": edits, "group": groups}

    def _plan_bounds(self, g, prim, edits, groups):
        anc = prim.GetParent()
        while anc and not anc.IsPseudoRoot():
            if Usd.ModelAPI(anc).GetKind() == "component":
                prim = anc
            anc = anc.GetParent()
        explicit = set(p for p in g.modes if p != g.to_ghost_path(prim.GetPath()))
        assets = []
        it = iter(Usd.PrimRange(prim))
        for p in it:
            gp = g.to_ghost_path(p.GetPath())
            if gp in explicit:
                it.PruneChildren()
                continue
            if p.IsInstance() or Usd.ModelAPI(p).GetKind() == "component":
                assets.append(p)
                it.PruneChildren()
        if not assets:
            assets = [prim]
        for a in assets:
            fields = edits.setdefault(g.to_ghost_path(a.GetPath()), {})
            if Usd.ModelAPI(a).GetKind() != "component":
                fields["kind"] = "component"
            fields["model:drawMode"] = "bounds"
            fields["model:applyDrawMode"] = True
            up = a.GetParent()
            while up and not up.IsPseudoRoot():
                if Usd.ModelAPI(up).GetKind() not in ("group", "assembly"):
                    groups.add(g.to_ghost_path(up.GetPath()))
                up = up.GetParent()

    def _plan_render(self, g, prim, edits):
        own = g.to_ghost_path(prim.GetPath())
        explicit = set(p for p in g.modes if p != own)
        it = iter(Usd.PrimRange(prim))
        for p in it:
            gp = g.to_ghost_path(p.GetPath())
            if gp in explicit:
                it.PruneChildren()
                continue
            if p.IsInstance():
                edits.setdefault(gp, {})["instanceable"] = False
                proto = p.GetPrototype()
                base = len(str(proto.GetPath()))
                for q in Usd.PrimRange(proto):
                    pur = _purpose(q, authored_only=True)
                    if pur == "proxy":
                        edits.setdefault(gp + str(q.GetPath())[base:], {})["visibility"] = "invisible"
                    elif pur == "render":
                        edits.setdefault(gp + str(q.GetPath())[base:], {})["purpose"] = "default"
                it.PruneChildren()
                continue
            pur = _purpose(p, authored_only=True)
            if pur == "proxy":
                edits.setdefault(gp, {})["visibility"] = "invisible"
                it.PruneChildren()
            elif pur == "render":
                edits.setdefault(gp, {})["purpose"] = "default"

    def _update_duplicates(self):
        self.duplicates = {}
        if not self.hide_duplicates:
            return
        disp = self.display_node()
        if disp is None:
            return
        try:
            viewed = disp.stage()
        except Exception:
            viewed = None
        if viewed is None:
            return
        for g in self.ghosts:
            if not g.enabled:
                continue
            hidden = []
            for r in g.roots:
                spec = g.layer.GetPrimAtPath("/" + r)
                if spec:
                    _collect_duplicates(spec, viewed, g, hidden)
            self.duplicates[g.ghost_id] = hidden

    def _apply_selectable(self):
        ov = self._overrides()
        if ov is None:
            return
        with ov as edit:
            try:
                edit.clear(_SELECTABLE, GHOST_ROOT)
            except Exception:
                pass
            if self.ghosts and not self.selectable:
                rule = hou.LopSelectionRule()
                rule.setPathPattern(GHOST_ROOT)
                edit.setSelectable(rule, False)

    def _rendering(self):
        try:
            for tab in hou.ui.paneTabs():
                if not isinstance(tab, hou.SceneViewer):
                    continue
                net = lop_network_for(tab.pwd())
                if net is None or net.path() != self.network_path:
                    continue
                name = tab.currentHydraRenderer()
                if not (name.startswith("Houdini") or name == "Storm"):
                    return True
        except Exception:
            pass
        return False

    def tick(self):
        changed = False
        for g in list(self.ghosts):
            node = g.node()
            if node is None:
                self.ghosts.remove(g)
                changed = True
                continue
            if not (g.enabled and g.auto_refresh):
                continue
            try:
                dirty = node.needsToCook()
            except Exception:
                dirty = False
            if not dirty:
                g.dirty_since = None
                continue
            now = time.time()
            if g.dirty_since is None:
                g.dirty_since = now
                continue
            delay = 1.5 if self.is_downstream_of_display(g) else 0.4
            if now - g.dirty_since >= delay:
                g.snapshot()
                changed = True
        suspended = self._rendering()
        if suspended != self.suspended:
            self.suspended = suspended
            if self.ghosts:
                changed = True
        disp = self.display_node()
        sid = disp.sessionId() if disp is not None else None
        if sid != self._display_sid:
            self._display_sid = sid
            if self.ghosts:
                changed = True
        if changed:
            self.rebuild()


def _bind(spec):
    schemas = Sdf.TokenListOp()
    schemas.prependedItems = ["MaterialBindingAPI"]
    spec.SetInfo("apiSchemas", schemas)
    rel = spec.relationships.get("material:binding") or Sdf.RelationshipSpec(
        spec, "material:binding", custom=False)
    rel.targetPathList.explicitItems = [Sdf.Path(LOOK_MAT)]
    rel.SetInfo("bindMaterialAs", "strongerThanDescendants")


def _over(layer, path):
    return layer.GetPrimAtPath(path) or Sdf.CreatePrimInLayer(layer, path)


def _set_attr(spec, name, tname, value, uniform=False):
    a = spec.attributes.get(name)
    if not a:
        a = Sdf.AttributeSpec(spec, name, tname,
                              Sdf.VariabilityUniform if uniform else Sdf.VariabilityVarying)
    a.default = value


def _purpose(prim, authored_only=False):
    if not prim.IsA(UsdGeom.Imageable):
        return None
    attr = UsdGeom.Imageable(prim).GetPurposeAttr()
    if authored_only and not attr.HasAuthoredValue():
        return None
    return attr.Get()


def _faces(mesh_prim):
    try:
        attr = UsdGeom.Mesh(mesh_prim).GetFaceVertexCountsAttr()
        counts = attr.Get(Usd.TimeCode(hou.frame()))
        if counts is None:
            counts = attr.Get()
        return len(counts) if counts is not None else 0
    except Exception:
        return 0


def _render_faces(root):
    total = 0
    it = iter(Usd.PrimRange(root))
    for p in it:
        if _purpose(p, authored_only=True) == "proxy":
            it.PruneChildren()
            continue
        if p.IsA(UsdGeom.Mesh):
            total += _faces(p)
    return total


def _collect_duplicates(spec, viewed, g, out):
    for child in spec.nameChildren:
        path = child.path
        leafish = (child.typeName in _LEAF_TYPES or child.kind == "component"
                   or child.instanceable or child.hasReferences or child.hasPayloads)
        p = viewed.GetPrimAtPath(path)
        if not p:
            continue
        if leafish:
            if p.IsActive():
                out.append(g.to_ghost_path(path))
            continue
        _collect_duplicates(child, viewed, g, out)


_managers = {}
_timer = None


def manager(network):
    if network is None:
        return None
    key = network.path()
    mgr = _managers.get(key)
    if mgr is None:
        mgr = GhostManager(network)
        _managers[key] = mgr
        _ensure_timer()
    return mgr


def existing_manager(network):
    return _managers.get(network.path()) if network is not None else None


def _tick_all():
    for key, mgr in list(_managers.items()):
        if mgr.network() is None:
            _managers.pop(key, None)
            continue
        try:
            mgr.tick()
        except Exception:
            pass


def _ensure_timer():
    global _timer
    if _timer is not None or not hou.isUIAvailable():
        return
    try:
        from PySide6 import QtCore
    except ImportError:
        from PySide2 import QtCore
    _timer = QtCore.QTimer()
    _timer.setInterval(250)
    _timer.timeout.connect(_tick_all)
    _timer.start()


def clear_all():
    for mgr in list(_managers.values()):
        try:
            mgr.clear()
        except Exception:
            pass


def _on_hip_event(event_type):
    if event_type in (hou.hipFileEventType.BeforeClear, hou.hipFileEventType.BeforeLoad):
        clear_all()
    elif event_type == hou.hipFileEventType.BeforeSave:
        for mgr in list(_managers.values()):
            try:
                mgr._remove_everything()
            except Exception:
                pass
    elif event_type == hou.hipFileEventType.AfterSave:
        for mgr in list(_managers.values()):
            try:
                if mgr.ghosts:
                    mgr.rebuild()
            except Exception:
                pass


def _register_hip_callback():
    try:
        for cb in hou.hipFile.eventCallbacks():
            if getattr(cb, "__name__", "") == "_on_hip_event":
                hou.hipFile.removeEventCallback(cb)
        hou.hipFile.addEventCallback(_on_hip_event)
    except Exception:
        pass


_register_hip_callback()


def ghost_nodes(nodes):
    done, errors = [], []
    for n in nodes:
        if not isinstance(n, hou.LopNode):
            continue
        mgr = manager(lop_network_for(n))
        try:
            mgr.add(n)
            done.append(n.name())
        except Exception as exc:
            errors.append(str(exc))
    if hou.isUIAvailable():
        if errors:
            hou.ui.setStatusMessage("Ghost: " + "; ".join(errors), severity=hou.severityType.Warning)
        elif done:
            hou.ui.setStatusMessage("Ghost: " + ", ".join(done))
    return done


def ghost_selected():
    nodes = [n for n in hou.selectedNodes() if isinstance(n, hou.LopNode)]
    if not nodes:
        hou.ui.setStatusMessage("Ghost: select one or more LOP nodes first.",
                                severity=hou.severityType.Warning)
        return []
    return ghost_nodes(nodes)
