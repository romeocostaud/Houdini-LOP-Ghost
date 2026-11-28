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

import hou

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ghost import core

PATH_ROLE = QtCore.Qt.UserRole + 1
LOADED_ROLE = QtCore.Qt.UserRole + 2
MODE_LABELS = (("proxy", "Proxy"), ("render", "Render"), ("bounds", "Bounding Box"), ("hidden", "Hidden"))
MODE_KEYS = [m for m, _ in MODE_LABELS]


def _icon(name):
    try:
        return hou.qt.Icon(name)
    except Exception:
        return QtGui.QIcon()


def _tool_button(icon, tip, slot):
    b = QtWidgets.QToolButton()
    b.setIcon(_icon(icon))
    b.setToolTip(tip)
    b.setAutoRaise(True)
    size = hou.ui.scaledSize(16)
    b.setIconSize(QtCore.QSize(size, size))
    b.clicked.connect(slot)
    return b


def _short(count):
    if count >= 1000000:
        return "%.1fM" % (count / 1000000.0)
    if count >= 1000:
        return "%.1fK" % (count / 1000.0)
    return str(count)


def _find_lop_network():
    for tab in hou.ui.paneTabs():
        if isinstance(tab, hou.NetworkEditor) and tab.isCurrentTab():
            net = core.lop_network_for(tab.pwd())
            if net is not None:
                return net
    return hou.node("/stage")


def _swatch(rgb, size):
    pix = QtGui.QPixmap(size, size)
    pix.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pix)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 90), 1))
    painter.setBrush(QtGui.QColor.fromRgbF(*rgb))
    radius = size * 0.2
    painter.drawRoundedRect(QtCore.QRectF(0.5, 0.5, size - 1, size - 1), radius, radius)
    painter.end()
    return QtGui.QIcon(pix)


class ChoiceCombo(QtWidgets.QComboBox):

    def __init__(self, labels, value, parent=None):
        super(ChoiceCombo, self).__init__(parent)
        for key, text in labels:
            self.addItem(text, key)
        self.setCurrentIndex([k for k, _ in labels].index(value))
        self.setFocusPolicy(QtCore.Qt.NoFocus)

    def wheelEvent(self, event):
        event.ignore()


class NodeChooser(QtWidgets.QDialog):

    def __init__(self, network, parent=None):
        super(NodeChooser, self).__init__(parent)
        self.setWindowTitle("Choose Nodes to Ghost")
        self.setStyleSheet(hou.qt.styleSheet())
        self._nodes = [n for n in network.children() if isinstance(n, hou.LopNode)]
        self._nodes.sort(key=lambda n: n.name().lower())
        self._colors = set()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(hou.ui.scaledSize(6))

        form = QtWidgets.QGridLayout()
        form.setHorizontalSpacing(hou.ui.scaledSize(8))
        form.setVerticalSpacing(hou.ui.scaledSize(6))
        form.addWidget(QtWidgets.QLabel("Find"), 0, 0)
        self.filter = QtWidgets.QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._refill)
        form.addWidget(self.filter, 0, 1)

        counts = {}
        for n in self._nodes:
            key = tuple(round(v, 3) for v in n.color().rgb())
            counts[key] = counts.get(key, 0) + 1
        form.addWidget(QtWidgets.QLabel("Color"), 1, 0)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(hou.ui.scaledSize(4))
        self._chips = []
        size = hou.ui.scaledSize(18)
        for key, count in sorted(counts.items(), key=lambda kv: kv[1])[:14]:
            chip = QtWidgets.QToolButton()
            chip.setIcon(_swatch(key, size))
            chip.setIconSize(QtCore.QSize(size, size))
            chip.setCheckable(True)
            chip.setAutoRaise(True)
            chip.setToolTip("%d node%s\nShift-click to add, Ctrl-click to remove"
                            % (count, "" if count == 1 else "s"))
            chip.setProperty("rgb", key)
            chip.clicked.connect(lambda checked=False, c=chip: self._pick_color(c))
            self._chips.append(chip)
            row.addWidget(chip)
        row.addStretch(1)
        form.addLayout(row, 1, 1)
        layout.addLayout(form)

        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setFrameShadow(QtWidgets.QFrame.Sunken)
        layout.addWidget(line)

        self.list = QtWidgets.QTreeWidget()
        self.list.setColumnCount(2)
        self.list.setHeaderHidden(True)
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list.header().setStretchLastSection(True)
        self.list.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        self.list.header().resizeSection(0, hou.ui.scaledSize(26))
        self.list.itemDoubleClicked.connect(lambda item, column: self.accept())
        self.list.itemSelectionChanged.connect(self._update_count)
        layout.addWidget(self.list, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.count = QtWidgets.QLabel()
        bottom.addWidget(self.count)
        bottom.addStretch(1)
        select_all = QtWidgets.QPushButton("Select All")
        select_all.clicked.connect(self.list.selectAll)
        bottom.addWidget(select_all)
        self.ok = QtWidgets.QPushButton("Ghost")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        bottom.addWidget(self.ok)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        layout.addLayout(bottom)

        self.resize(hou.ui.scaledSize(360), hou.ui.scaledSize(480))
        self._refill()
        self.filter.setFocus()

    def _pick_color(self, chip):
        key = tuple(chip.property("rgb"))
        mods = QtWidgets.QApplication.keyboardModifiers()
        if mods & QtCore.Qt.ShiftModifier:
            self._colors.add(key)
        elif mods & QtCore.Qt.ControlModifier:
            self._colors.discard(key)
        elif self._colors == {key}:
            self._colors = set()
        else:
            self._colors = {key}
        for other in self._chips:
            other.setChecked(tuple(other.property("rgb")) in self._colors)
        self._refill()
        if self._colors:
            self.list.selectAll()

    def _refill(self):
        text = self.filter.text().strip().lower()
        size = hou.ui.scaledSize(12)
        self.list.clear()
        for n in self._nodes:
            key = tuple(round(v, 3) for v in n.color().rgb())
            if self._colors and key not in self._colors:
                continue
            if text and text not in n.name().lower():
                continue
            item = QtWidgets.QTreeWidgetItem(["", n.name()])
            item.setIcon(0, _swatch(key, size))
            item.setIcon(1, _icon(n.type().icon()))
            item.setData(1, QtCore.Qt.UserRole, n.path())
            self.list.addTopLevelItem(item)
        self._update_count()

    def _update_count(self):
        shown = self.list.topLevelItemCount()
        picked = len(self.list.selectedItems())
        self.count.setText("%d selected" % picked if picked else "%d node%s" % (shown, "" if shown == 1 else "s"))
        self.ok.setEnabled(picked > 0)

    def nodes(self):
        out = [hou.node(i.data(1, QtCore.Qt.UserRole)) for i in self.list.selectedItems()]
        return [n for n in out if n is not None]


class GhostPanel(QtWidgets.QWidget):

    def __init__(self, parent=None):
        super(GhostPanel, self).__init__(parent)
        self._network_path = None
        self._mgr = None
        self._building = False
        self._shown = None

        main = QtWidgets.QVBoxLayout(self)
        m = hou.ui.scaledSize(4)
        main.setContentsMargins(m, m, m, m)
        main.setSpacing(m)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(hou.ui.scaledSize(2))
        self.network_label = QtWidgets.QLabel()
        add = QtWidgets.QPushButton(_icon("BUTTONS_list_add"), "Ghost Selected")
        add.setToolTip("Ghost Selected Nodes")
        add.clicked.connect(self.add_selected)
        header.addWidget(add)
        header.addWidget(_tool_button("BUTTONS_chooser_node", "Choose Nodes to Ghost", self.add_chosen))
        header.addStretch(1)
        header.addWidget(_tool_button("BUTTONS_reload", "Refresh All Ghosts", self.refresh_all))
        header.addWidget(_tool_button("BUTTONS_clear", "Remove All Ghosts", self.clear_all))
        header.addWidget(_tool_button("LOP_camera", "Pin Cameras to the Viewport Camera List", self.pin_cameras))
        main.addLayout(header)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Ghost", "Display", ""])
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QtWidgets.QHeaderView.Fixed)
        self.tree.header().resizeSection(1, hou.ui.scaledSize(120))
        self.tree.header().setSectionResizeMode(2, QtWidgets.QHeaderView.Fixed)
        self.tree.header().resizeSection(2, hou.ui.scaledSize(24))
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemExpanded.connect(self._populate)
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.itemSelectionChanged.connect(self._highlight)
        main.addWidget(self.tree, 1)

        form = QtWidgets.QGridLayout()
        form.setHorizontalSpacing(hou.ui.scaledSize(6))
        form.setVerticalSpacing(hou.ui.scaledSize(2))
        form.addWidget(QtWidgets.QLabel("Material"), 0, 0)
        looks = QtWidgets.QHBoxLayout()
        looks.setSpacing(hou.ui.scaledSize(2))
        self.look_clay = QtWidgets.QPushButton("Clay")
        self.look_clay.setToolTip("See-through clay material on all ghosts")
        self.look_textured = QtWidgets.QPushButton("Textured")
        self.look_textured.setToolTip("Original materials on all ghosts")
        self._looks = QtWidgets.QButtonGroup(self)
        for button in (self.look_clay, self.look_textured):
            button.setCheckable(True)
            self._looks.addButton(button)
            looks.addWidget(button)
        looks.addStretch(1)
        self.look_clay.setChecked(True)
        self.look_clay.clicked.connect(lambda: self._look_changed("ghost"))
        self.look_textured.clicked.connect(lambda: self._look_changed("original"))
        form.addLayout(looks, 0, 1, 1, 2)
        form.addWidget(QtWidgets.QLabel("Opacity"), 1, 0)
        self.opacity = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.opacity.setRange(2, 100)
        self.opacity.setValue(30)
        self.opacity.valueChanged.connect(self._opacity_changed)
        form.addWidget(self.opacity, 1, 1)
        self.opacity_value = QtWidgets.QLabel("0.30")
        self.opacity_value.setMinimumWidth(hou.ui.scaledSize(32))
        form.addWidget(self.opacity_value, 1, 2)
        self.hide_dups = QtWidgets.QCheckBox("Hide what the viewed node already shows")
        self.hide_dups.setChecked(True)
        self.hide_dups.toggled.connect(self._hide_dups_changed)
        form.addWidget(self.hide_dups, 2, 0, 1, 3)
        main.addLayout(form)

        footer = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel()
        footer.addWidget(self.status)
        footer.addStretch(1)
        footer.addWidget(self.network_label)
        main.addLayout(footer)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(700)
        self._timer.timeout.connect(self._follow_network)
        self._timer.start()
        self._follow_network()

    def _follow_network(self):
        net = _find_lop_network()
        path = net.path() if net is not None else None
        if path == self._network_path:
            if self._mgr is None and net is not None and core.existing_manager(net) is not None:
                self._mgr = core.existing_manager(net)
                self._mgr.add_listener(self._rebuild_tree)
                self._sync_options()
                self._rebuild_tree()
            return
        if self._mgr is not None:
            self._mgr.remove_listener(self._rebuild_tree)
        self._network_path = path
        self._mgr = core.existing_manager(net)
        if self._mgr is not None:
            self._mgr.add_listener(self._rebuild_tree)
            self._sync_options()
        self.network_label.setText(path or "No LOP network")
        self._rebuild_tree()

    def _manager(self, create=False):
        if self._mgr is None and create and self._network_path:
            net = hou.node(self._network_path)
            self._mgr = core.manager(net)
            self._mgr.add_listener(self._rebuild_tree)
            self._mgr.set_opacity(self.opacity.value() / 100.0)
            self._mgr.hide_duplicates = self.hide_dups.isChecked()
            self._mgr.look = "original" if self.look_textured.isChecked() else "ghost"
        return self._mgr

    def _sync_options(self):
        mgr = self._mgr
        for w in (self.opacity, self.hide_dups):
            w.blockSignals(True)
        self.opacity.setValue(int(round(mgr.opacity * 100)))
        self.opacity_value.setText("%.2f" % mgr.opacity)
        self.hide_dups.setChecked(mgr.hide_duplicates)
        for w in (self.opacity, self.hide_dups):
            w.blockSignals(False)
        self.look_textured.setChecked(mgr.look == "original")
        self.look_clay.setChecked(mgr.look != "original")
        self.opacity.setEnabled(mgr.look != "original")

    def _expanded_paths(self):
        out = set()
        it = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            if item.isExpanded():
                out.add(item.data(0, PATH_ROLE))
            it += 1
        return out

    def _signature(self):
        mgr = self._mgr
        if mgr is None:
            return None
        return ("",) + tuple(
            (g.ghost_id, g.enabled, g.last_refresh, g.auto_refresh, g.name(), len(g.excluded))
            for g in mgr.ghosts)

    def _highlight(self):
        if self._building:
            return
        paths = []
        if self._mgr is not None:
            for item in self.tree.selectedItems():
                path = item.data(0, PATH_ROLE)
                ghost = self._mgr.ghost_for_path(path) if path else None
                if ghost is not None and ghost.enabled:
                    paths.append(ghost.usd_path(path))
        for tab in hou.ui.paneTabs():
            if isinstance(tab, hou.SceneViewer):
                try:
                    tab.setSceneGraphHighlight(paths)
                except Exception:
                    pass
        self.status.setText(self._status_text())

    def _refresh_combos(self):
        it = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            combo = self.tree.itemWidget(item, 1)
            if combo is not None:
                index = MODE_KEYS.index(self._mgr.mode_of(item.data(0, PATH_ROLE))[0])
                if combo.currentIndex() != index:
                    combo.setCurrentIndex(index)
            it += 1
        self._highlight()

    def _rebuild_tree(self):
        signature = self._signature()
        if signature and len(signature) > 1 and signature == self._shown:
            self._refresh_combos()
            return
        self._shown = signature
        self.tree.setUpdatesEnabled(False)
        expanded = self._expanded_paths()
        selected = set(i.data(0, PATH_ROLE) for i in self.tree.selectedItems())
        scroll = self.tree.verticalScrollBar().value()
        self._building = True
        self.tree.clear()
        mgr = self._mgr
        if mgr is not None:
            for g in mgr.ghosts:
                item = QtWidgets.QTreeWidgetItem([g.name()])
                item.setIcon(0, _icon(g.node().type().icon()) if g.node() else QtGui.QIcon())
                item.setData(0, PATH_ROLE, g.prim_root)
                item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
                item.setCheckState(0, QtCore.Qt.Checked if g.enabled else QtCore.Qt.Unchecked)
                tip = g.label() + ("\n" + g.message if g.message else "")
                if not g.auto_refresh:
                    tip += "\nAuto refresh off"
                item.setToolTip(0, tip)
                self.tree.addTopLevelItem(item)
                self._add_combo(item, g.prim_root)
                self._add_remove(item, g.prim_root, whole=True)
                self._add_placeholder(item)
            self._restore(self.tree.invisibleRootItem(), expanded, selected)
        if mgr is None or not mgr.ghosts:
            hint = QtWidgets.QTreeWidgetItem(["Select LOP nodes, then Ghost Selected"])
            hint.setFlags(QtCore.Qt.NoItemFlags)
            self.tree.addTopLevelItem(hint)
        self._building = False
        self.tree.setUpdatesEnabled(True)
        self.tree.verticalScrollBar().setValue(scroll)
        self._highlight()

    def _restore(self, parent, expanded, selected):
        for i in range(parent.childCount()):
            item = parent.child(i)
            path = item.data(0, PATH_ROLE)
            if path in selected:
                item.setSelected(True)
            if path in expanded:
                self._populate(item)
                item.setExpanded(True)
                self._restore(item, expanded, selected)

    def _status_text(self):
        mgr = self._mgr
        if mgr is None or not mgr.ghosts:
            return ""
        picked = []
        for item in self.tree.selectedItems():
            path = item.data(0, PATH_ROLE)
            ghost = mgr.ghost_for_path(path) if path else None
            if ghost is None:
                continue
            if path == ghost.prim_root:
                picked += [ghost.prim_root + "/" + r for r in ghost.roots]
            else:
                picked.append(path)
        if picked:
            return "Render: %s polygons" % _short(mgr.render_cost(picked))
        n = len(mgr.ghosts)
        return "%d ghost%s" % (n, "" if n == 1 else "s")

    def _add_placeholder(self, item):
        item.addChild(QtWidgets.QTreeWidgetItem(["..."]))
        item.setData(0, LOADED_ROLE, False)

    def _add_combo(self, item, path):
        combo = ChoiceCombo(MODE_LABELS, self._mgr.mode_of(path)[0])
        combo.activated.connect(lambda index, p=path: self._combo_picked(p, MODE_KEYS[index]))
        self.tree.setItemWidget(item, 1, combo)

    def _add_remove(self, item, path, whole=False):
        button = QtWidgets.QToolButton()
        button.setIcon(_icon("BUTTONS_delete"))
        button.setAutoRaise(True)
        button.setToolTip("Remove Ghost" if whole else "Remove from Ghost")
        button.clicked.connect(lambda checked=False, p=path: self._remove_clicked(p))
        self.tree.setItemWidget(item, 2, button)

    def _remove_clicked(self, path):
        paths = [i.data(0, PATH_ROLE) for i in self.tree.selectedItems()]
        if path not in paths:
            paths = [path]
        QtCore.QTimer.singleShot(0, lambda: self._mgr.exclude(paths))

    def _populate(self, item):
        if item.data(0, LOADED_ROLE) or self._mgr is None:
            return
        item.setData(0, LOADED_ROLE, True)
        was = self._building
        self._building = True
        item.takeChildren()
        for path in self._mgr.children(item.data(0, PATH_ROLE)):
            child = QtWidgets.QTreeWidgetItem([path.rsplit("/", 1)[1]])
            child.setData(0, PATH_ROLE, path)
            child.setToolTip(0, self._mgr.type_name(path))
            item.addChild(child)
            self._add_combo(child, path)
            self._add_remove(child, path)
            if self._mgr.has_children(path):
                self._add_placeholder(child)
        self._building = was

    def _item_changed(self, item, column):
        if self._building or column != 0 or item.parent() is not None or self._mgr is None:
            return
        ghost = self._mgr.ghost_for_path(item.data(0, PATH_ROLE))
        if ghost is not None:
            enabled = item.checkState(0) == QtCore.Qt.Checked
            QtCore.QTimer.singleShot(0, lambda: self._mgr.set_enabled(ghost, enabled))

    def _combo_picked(self, path, mode):
        paths = [i.data(0, PATH_ROLE) for i in self.tree.selectedItems()]
        if path not in paths:
            paths = [path]
        QtCore.QTimer.singleShot(0, lambda: self._set_mode(paths, mode))

    def _set_mode(self, paths, mode):
        if self._mgr is None:
            return
        try:
            if not self._mgr.set_mode(paths, mode):
                self._refresh_combos()
        except Exception as exc:
            self.status.setText(str(exc)[:80])

    def _context_menu(self, pos):
        if self._mgr is None:
            return
        items = [i for i in self.tree.selectedItems() if i.parent() is None]
        ghosts = [self._mgr.ghost_for_path(i.data(0, PATH_ROLE)) for i in items]
        ghosts = [g for g in ghosts if g is not None]
        if not ghosts:
            return
        mgr = self._mgr
        menu = QtWidgets.QMenu(self)
        auto = menu.addAction("Auto Refresh")
        auto.setCheckable(True)
        auto.setChecked(all(g.auto_refresh for g in ghosts))
        auto.toggled.connect(lambda on: [mgr.set_auto_refresh(g, on) for g in ghosts])
        menu.addAction("Refresh", lambda: [mgr.refresh(g) for g in ghosts])
        menu.addAction("Select Node", lambda: self._select_nodes(ghosts))
        removed = sum(len(g.excluded) for g in ghosts)
        restore = menu.addAction("Restore Removed Parts")
        restore.setEnabled(removed > 0)
        restore.triggered.connect(lambda: [mgr.restore_excluded(g) for g in ghosts])
        menu.addSeparator()
        menu.addAction("Remove Ghost", lambda: [mgr.remove(g) for g in ghosts])
        menu.exec_(self.tree.viewport().mapToGlobal(pos))

    def _select_nodes(self, ghosts):
        nodes = [g.node() for g in ghosts if g.node() is not None]
        if nodes:
            hou.clearAllSelected()
            for n in nodes:
                n.setSelected(True)

    def add_selected(self):
        nodes = [n for n in hou.selectedNodes() if isinstance(n, hou.LopNode)]
        if not nodes:
            self.status.setText("Select LOP nodes first")
            return
        self._add(nodes)

    def add_chosen(self):
        if not self._network_path:
            return
        dialog = NodeChooser(hou.node(self._network_path), self)
        if dialog.exec_():
            self._add(dialog.nodes())

    def _add(self, nodes):
        mgr = self._manager(create=True)
        if mgr is None:
            return
        errors = []
        for n in nodes:
            net = core.lop_network_for(n)
            if net is None or net.path() != self._network_path:
                errors.append("%s is in another network" % n.name())
                continue
            try:
                mgr.add(n)
            except Exception as exc:
                errors.append(str(exc))
        self.status.setText(errors[0][:80] if errors else self._status_text())

    def refresh_all(self):
        if self._mgr is not None:
            self._mgr.refresh()

    def clear_all(self):
        if self._mgr is not None:
            self._mgr.clear()

    def pin_cameras(self):
        from ghost import cameras
        cameras.open_dialog()

    def _opacity_changed(self, value):
        self.opacity_value.setText("%.2f" % (value / 100.0))
        if self._mgr is not None:
            self._mgr.set_opacity(value / 100.0)

    def _look_changed(self, look):
        self.opacity.setEnabled(look != "original")
        if self._mgr is not None:
            QtCore.QTimer.singleShot(0, lambda: self._mgr.set_global_look(look))

    def _hide_dups_changed(self, flag):
        if self._mgr is not None:
            self._mgr.set_hide_duplicates(flag)

    def closeEvent(self, event):
        self._timer.stop()
        self.tree.clearSelection()
        self._highlight()
        if self._mgr is not None:
            self._mgr.remove_listener(self._rebuild_tree)
        super(GhostPanel, self).closeEvent(event)
