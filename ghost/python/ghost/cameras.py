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

"""Keep LOP cameras in the viewport camera list without wiring them in.

Houdini can pin a camera to the Scene Viewer (hou.SceneViewer.pinCamera). A
pinned camera shows up in the viewport camera menu whatever node you are
looking at. This module finds the cameras in the selected LOP nodes, pins the
ones you pick, remembers them per scene file, and pins them again when a scene
is loaded.
"""

import json
import os

import hou
from pxr import Usd, UsdGeom

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

STORE_NAME = "ghostCameras.json"
NODE_ROLE = QtCore.Qt.UserRole + 1
PRIM_ROLE = QtCore.Qt.UserRole + 2

_dialog = None
_callback_installed = False


# ---------------------------------------------------------------- storage

def _store_path():
    return os.path.join(hou.text.expandString("$HOUDINI_USER_PREF_DIR"), STORE_NAME)


def _read_all():
    try:
        with open(_store_path(), "r") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_all(data):
    try:
        with open(_store_path(), "w") as f:
            json.dump(data, f, indent=2, sort_keys=True)
    except Exception as e:
        hou.ui.setStatusMessage("Ghost cameras: could not save the list (%s)" % e,
                                severity=hou.severityType.Warning)


def _scene_key():
    return hou.hipFile.path()


def pinned():
    """The pinned cameras of this scene file, as a list of (node path, prim path)."""
    return [tuple(e) for e in _read_all().get(_scene_key(), []) if len(e) == 2]


def _set_pinned(entries):
    data = _read_all()
    if entries:
        data[_scene_key()] = [list(e) for e in entries]
    else:
        data.pop(_scene_key(), None)
    _write_all(data)


def _camera_id(node_path, prim_path):
    return "%s:%s" % (node_path, prim_path)


# ---------------------------------------------------------------- pinning

def pin(node_path, prim_path):
    hou.SceneViewer.pinCamera(_camera_id(node_path, prim_path), True)
    entries = pinned()
    if (node_path, prim_path) not in entries:
        entries.append((node_path, prim_path))
        _set_pinned(entries)


def unpin(node_path, prim_path):
    try:
        hou.SceneViewer.pinCamera(_camera_id(node_path, prim_path), False)
    except Exception:
        pass
    _set_pinned([e for e in pinned() if e != (node_path, prim_path)])


def restore(*args):
    """Pin again every saved camera whose node still exists."""
    for node_path, prim_path in pinned():
        if hou.node(node_path) is None:
            continue
        try:
            hou.SceneViewer.pinCamera(_camera_id(node_path, prim_path), True)
        except Exception:
            pass


def install_callback():
    """Pin the saved cameras again whenever a scene is loaded or cleared."""
    global _callback_installed
    if _callback_installed:
        return

    def on_event(event_type):
        if event_type in (hou.hipFileEventType.AfterLoad, hou.hipFileEventType.AfterClear):
            restore()

    hou.hipFile.addEventCallback(on_event)
    _callback_installed = True


# ---------------------------------------------------------------- finding

def find_cameras(nodes):
    """Camera prims in the stage of each LOP node, as a list of (node path, prim path)."""
    found = []
    for node in nodes:
        try:
            stage = node.stage()
        except Exception:
            continue
        if stage is None:
            continue
        it = iter(Usd.PrimRange.Stage(stage))
        for prim in it:
            if prim.IsA(UsdGeom.Camera):
                found.append((node.path(), str(prim.GetPath())))
            elif prim.IsA(UsdGeom.Gprim) or prim.IsA(UsdGeom.PointInstancer):
                it.PruneChildren()
    return found


def _selected_lop_nodes():
    return [n for n in hou.selectedNodes() if isinstance(n, hou.LopNode)]


# ---------------------------------------------------------------- dialog

def _icon(name):
    try:
        return hou.qt.Icon(name)
    except Exception:
        return QtGui.QIcon()


class CameraDialog(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super(CameraDialog, self).__init__(parent)
        self.setWindowTitle("Ghost Cameras")
        self.setStyleSheet(hou.qt.styleSheet())
        self.setWindowFlag(QtCore.Qt.Tool, True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(hou.ui.scaledSize(6))

        head = QtWidgets.QHBoxLayout()
        self.found_label = QtWidgets.QLabel()
        head.addWidget(self.found_label, 1)
        rescan = QtWidgets.QToolButton()
        rescan.setIcon(_icon("BUTTONS_reload"))
        rescan.setAutoRaise(True)
        rescan.setToolTip("Look for cameras in the selected nodes again")
        rescan.clicked.connect(self.rescan)
        head.addWidget(rescan)
        layout.addLayout(head)

        self.found = self._make_tree()
        self.found.itemDoubleClicked.connect(lambda item, column: self.pin_selected())
        self.found.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.found, 1)

        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.pin_button = QtWidgets.QPushButton("Always Show in Camera List")
        self.pin_button.setToolTip("Pin the selected cameras to the viewport camera menu")
        self.pin_button.clicked.connect(self.pin_selected)
        row.addWidget(self.pin_button)
        layout.addLayout(row)

        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setFrameShadow(QtWidgets.QFrame.Sunken)
        layout.addWidget(line)

        self.pinned_label = QtWidgets.QLabel()
        layout.addWidget(self.pinned_label)
        self.pinned = self._make_tree()
        self.pinned.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.pinned, 1)

        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.remove_button = QtWidgets.QPushButton("Remove from Camera List")
        self.remove_button.setToolTip("Unpin the selected cameras")
        self.remove_button.clicked.connect(self.remove_selected)
        row.addWidget(self.remove_button)
        layout.addLayout(row)

        self.resize(hou.ui.scaledSize(420), hou.ui.scaledSize(520))
        self.rescan()

    def _make_tree(self):
        tree = QtWidgets.QTreeWidget()
        tree.setColumnCount(2)
        tree.setHeaderLabels(["Camera", "Node"])
        tree.setRootIsDecorated(False)
        tree.setUniformRowHeights(True)
        tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        tree.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        return tree

    def _item(self, node_path, prim_path, dim=False, missing=False):
        node = hou.node(node_path)
        item = QtWidgets.QTreeWidgetItem([prim_path, node.name() if node else node_path.rsplit("/", 1)[-1]])
        item.setIcon(0, _icon("LOP_camera"))
        item.setData(0, NODE_ROLE, node_path)
        item.setData(0, PRIM_ROLE, prim_path)
        item.setToolTip(0, "%s\n%s" % (prim_path, node_path))
        if dim:
            item.setForeground(0, QtGui.QBrush(QtGui.QColor(140, 140, 140)))
            item.setForeground(1, QtGui.QBrush(QtGui.QColor(140, 140, 140)))
        if missing:
            item.setToolTip(0, "The node %s does not exist in this scene." % node_path)
        return item

    @staticmethod
    def _entries(tree):
        return [(i.data(0, NODE_ROLE), i.data(0, PRIM_ROLE)) for i in tree.selectedItems()]

    def rescan(self):
        nodes = _selected_lop_nodes()
        already = set(pinned())
        self.found.clear()
        if not nodes:
            self.found_label.setText("Select LOP nodes, then click rescan.")
        else:
            hou.ui.setStatusMessage("Ghost cameras: looking in %d node%s..." % (len(nodes), "" if len(nodes) == 1 else "s"))
            cams = find_cameras(nodes)
            for node_path, prim_path in cams:
                self.found.addTopLevelItem(self._item(node_path, prim_path, dim=(node_path, prim_path) in already))
            self.found_label.setText("%d camera%s in %d selected node%s" % (
                len(cams), "" if len(cams) == 1 else "s", len(nodes), "" if len(nodes) == 1 else "s"))
            hou.ui.setStatusMessage("")
        self._refill_pinned()
        self._update_buttons()

    def _refill_pinned(self):
        self.pinned.clear()
        entries = pinned()
        for node_path, prim_path in entries:
            self.pinned.addTopLevelItem(self._item(node_path, prim_path, missing=hou.node(node_path) is None))
        self.pinned_label.setText("Always in the camera list (%d)" % len(entries))

    def _update_buttons(self):
        self.pin_button.setEnabled(bool(self.found.selectedItems()))
        self.remove_button.setEnabled(bool(self.pinned.selectedItems()))

    def pin_selected(self):
        for node_path, prim_path in self._entries(self.found):
            pin(node_path, prim_path)
        self.rescan()

    def remove_selected(self):
        for node_path, prim_path in self._entries(self.pinned):
            unpin(node_path, prim_path)
        self.rescan()

    def closeEvent(self, event):
        global _dialog
        _dialog = None
        super(CameraDialog, self).closeEvent(event)


def open_dialog():
    """Show the Ghost Cameras window (one at a time)."""
    global _dialog
    install_callback()
    if _dialog is not None:
        try:
            _dialog.rescan()
            _dialog.show()
            _dialog.raise_()
            _dialog.activateWindow()
            return _dialog
        except RuntimeError:
            _dialog = None
    _dialog = CameraDialog(hou.qt.mainWindow())
    _dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
    _dialog.show()
    return _dialog
