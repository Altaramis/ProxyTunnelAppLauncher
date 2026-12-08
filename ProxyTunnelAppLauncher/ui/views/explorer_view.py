# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
"""Vue « Explorateur » : arbre des groupes et applications à gauche (icône,
pastille d'état), applications en cours à droite (icônes ou liste simple)."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QScrollArea, QSplitter, QStackedWidget, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ...icon_utils import folder_icon
from ...models import child_groups, group_commands, group_name, is_in_group
from .icon_view import AppTile, FlowLayout
from .list_view import COL_NAME, ROLE, ROLE_KIND, CommandListView

COLOR_RUNNING = QColor("#27ae60")
COLOR_MISSING = QColor("#e74c3c")
COLOR_STOPPED = QColor("#95a5a6")

COL_DOT = 1

_dot_cache: Dict[Tuple[str, bool], QIcon] = {}


def dot_icon(color: QColor, filled: bool) -> QIcon:
    """Pastille d'état dessinée (plus lisible qu'un caractère ●)."""
    key = (color.name(), filled)
    if key not in _dot_cache:
        size = 32
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(color, 4))
        p.setBrush(QBrush(color) if filled else Qt.BrushStyle.NoBrush)
        p.drawEllipse(7, 7, size - 14, size - 14)
        p.end()
        _dot_cache[key] = QIcon(pix)
    return _dot_cache[key]


# ── Arbre de gauche ───────────────────────────────────────────────────────────

class ExplorerTree(CommandListView):
    """Arbre groupes + applications (nom, icône, pastille d'état).
    Hérite de la vue liste : menus contextuels, double-clic, glisser-déposer."""

    def __init__(self, ctl, view: "ExplorerView"):
        super().__init__(ctl)
        self.view = view
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        hdr = self.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(COL_DOT, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(COL_DOT, 24)
        self.currentItemChanged.connect(lambda *_: self.view.on_tree_selection())

    def rebuild(self):
        cfg = self.ctl.app_config
        current = self.currentItem()
        keep = (current.data(COL_NAME, ROLE_KIND), current.data(COL_NAME, ROLE)) if current else None
        self._rebuilding = True
        scroll = self.verticalScrollBar().value()
        self.blockSignals(True)
        self.clear()
        filtering = self.ctl.filter_active()
        restore: Optional[QTreeWidgetItem] = None

        def fill(parent_item: Optional[QTreeWidgetItem], path: str):
            nonlocal restore
            for g in child_groups(cfg, path):
                if filtering and not self._group_has_visible(g.path):
                    continue
                gi = self._make_group_item(g.path)
                self._add(parent_item, gi)
                fill(gi, g.path)
                gi.setExpanded(filtering or not g.collapsed)
                self._update_group_item(gi)
                if keep == ("group", g.path):
                    restore = gi
            for cmd in group_commands(cfg, path):
                if not self.ctl.cmd_visible(cmd):
                    continue
                item = self._make_command_item(cmd)
                self._add(parent_item, item)
                if keep == ("cmd", cmd.name):
                    restore = item

        fill(None, "")
        if restore is not None:
            self.setCurrentItem(restore)
        self.blockSignals(False)
        self._rebuilding = False
        self.verticalScrollBar().setValue(scroll)

    def _add(self, parent_item, item):
        if parent_item is None:
            self.addTopLevelItem(item)
        else:
            parent_item.addChild(item)

    def _make_group_item(self, path: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        item.setData(COL_NAME, ROLE, path)
        item.setData(COL_NAME, ROLE_KIND, "group")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                      Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        item.setIcon(COL_NAME, folder_icon())
        item.setToolTip(COL_NAME, path)
        font = QFont(self.font())
        font.setBold(True)
        item.setFont(COL_NAME, font)
        self._update_group_item(item)
        return item

    def _update_group_item(self, item: QTreeWidgetItem):
        path = item.data(COL_NAME, ROLE)
        running, total = self.ctl.group_counts(path)
        text = f"{group_name(path)}  ({running}/{total})"
        if item.text(COL_NAME) != text:
            item.setText(COL_NAME, text)
        # Pastille sur un groupe seulement s'il est replié : ses applications sont cachées
        state = "run" if running and not item.isExpanded() else ""
        if item.data(COL_DOT, ROLE) != state:
            item.setData(COL_DOT, ROLE, state)
            if state:
                item.setIcon(COL_DOT, dot_icon(COLOR_RUNNING, True))
            else:
                # setIcon(QIcon()) est ignoré par Qt : effacer le rôle explicitement
                item.setData(COL_DOT, Qt.ItemDataRole.DecorationRole, None)

    def _on_expand_changed(self, item, collapsed: bool):
        super()._on_expand_changed(item, collapsed)
        if item.data(COL_NAME, ROLE_KIND) == "group":
            self._update_group_item(item)

    def _make_command_item(self, cmd) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        item.setData(COL_NAME, ROLE, cmd.name)
        item.setData(COL_NAME, ROLE_KIND, "cmd")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                      Qt.ItemFlag.ItemIsDragEnabled)
        item.setText(COL_NAME, cmd.name)
        item.setIcon(COL_NAME, self.ctl.cmd_icon(cmd))
        self._update_command_item(item, cmd)
        return item

    def _update_command_item(self, item: QTreeWidgetItem, cmd):
        if self.ctl.is_running(cmd.name):
            state, icon = "run", dot_icon(COLOR_RUNNING, True)
        elif self.ctl.proxy_missing(cmd):
            state, icon = "missing", dot_icon(COLOR_MISSING, True)
        else:
            state, icon = "stop", dot_icon(COLOR_STOPPED, False)
        if item.data(COL_DOT, ROLE) != state:
            item.setData(COL_DOT, ROLE, state)
            item.setIcon(COL_DOT, icon)
        tip = self.ctl.cmd_tooltip(cmd)
        if item.toolTip(COL_NAME) != tip:
            item.setToolTip(COL_NAME, tip)
            item.setToolTip(COL_DOT, tip)

    def refresh_status(self):
        cmds = {c.name: c for c in self.ctl.app_config.commands}
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            stack.extend(item.child(i) for i in range(item.childCount()))
            if item.data(COL_NAME, ROLE_KIND) == "group":
                self._update_group_item(item)
            else:
                cmd = cmds.get(item.data(COL_NAME, ROLE))
                if cmd is not None:
                    self._update_command_item(item, cmd)

    def selected_group(self) -> str:
        """Groupe sélectionné (groupe de l'application si une application est sélectionnée)."""
        return self.current_group()


# ── Liste simple des applications en cours ────────────────────────────────────

class RunningList(QTreeWidget):
    COLS = ("Nom", "Statut", "Cible", "Proxy", "Groupe")

    def __init__(self, view: "ExplorerView"):
        super().__init__()
        self.view = view
        self.ctl = view.ctl
        self.setColumnCount(len(self.COLS))
        self.setHeaderLabels([view.tr(c) for c in self.COLS])
        self.setRootIsDecorated(False)
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(True)
        self.setUniformRowHeights(True)
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        hdr = self.header()
        hdr.setSectionsMovable(False)
        for i, w in enumerate((170, 250, 125, 105)):
            self.setColumnWidth(i, w)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)
        self.itemDoubleClicked.connect(lambda it, _c: self.ctl.activate_command(it.data(0, ROLE)))

    def fill(self, cmds: list):
        self.setSortingEnabled(False)
        self.clear()
        for cmd in cmds:
            item = QTreeWidgetItem()
            item.setData(0, ROLE, cmd.name)
            item.setText(0, cmd.name)
            item.setIcon(0, self.ctl.cmd_icon(cmd))
            item.setText(2, f"{cmd.target_host}:{cmd.target_port}" if cmd.target_host else "—")
            item.setText(3, cmd.proxy or "—")
            if self.ctl.proxy_missing(cmd):
                item.setForeground(3, QBrush(COLOR_MISSING))
            item.setText(4, cmd.group.replace("/", " › ") if cmd.group else "—")
            self._update_item(item, cmd)
            self.addTopLevelItem(item)
        self.setSortingEnabled(True)

    def _update_item(self, item: QTreeWidgetItem, cmd):
        text = self.ctl.running_text(cmd.name).strip()
        if item.text(1) != text:
            item.setText(1, text)
            item.setForeground(1, QBrush(COLOR_RUNNING))
            f = QFont(self.font())
            f.setBold(True)
            item.setFont(1, f)
        tip = self.ctl.cmd_tooltip(cmd)
        if item.toolTip(0) != tip:
            for col in range(self.columnCount()):
                item.setToolTip(col, tip)

    def refresh_status(self, cmds: Dict[str, object]):
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            cmd = cmds.get(item.data(0, ROLE))
            if cmd is not None:
                self._update_item(item, cmd)

    def _on_menu(self, pos):
        item = self.itemAt(pos)
        if item is not None:
            self.ctl.show_command_menu(item.data(0, ROLE), self.viewport().mapToGlobal(pos))


# ── Vue Explorateur ───────────────────────────────────────────────────────────

class ExplorerView(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._selected: Optional[str] = None
        self._running_key: Optional[Tuple[str, ...]] = None
        self._tiles: List[AppTile] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split)

        self.tree = ExplorerTree(ctl, self)
        split.addWidget(self.tree)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(6, 0, 0, 0)
        rlay.setSpacing(4)

        bar = QHBoxLayout()
        self.title_lbl = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        self.title_lbl.setFont(f)
        bar.addWidget(self.title_lbl)
        bar.addStretch()
        self.group_only_chk = QCheckBox(self.tr("Groupe sélectionné uniquement"))
        self.group_only_chk.setChecked(ctl.settings.explorer_group_only)
        self.group_only_chk.toggled.connect(self._on_group_only)
        bar.addWidget(self.group_only_chk)
        self.btn_icons = QToolButton()
        self.btn_icons.setText(self.tr("Icônes"))
        self.btn_list = QToolButton()
        self.btn_list.setText(self.tr("Liste"))
        group = QButtonGroup(self)
        for b in (self.btn_icons, self.btn_list):
            b.setCheckable(True)
            group.addButton(b)
            bar.addWidget(b)
        (self.btn_list if ctl.settings.explorer_right == "list" else self.btn_icons).setChecked(True)
        self.btn_icons.toggled.connect(self._on_mode_changed)
        rlay.addLayout(bar)

        self.right_stack = QStackedWidget()
        self.tiles_area = QScrollArea()
        self.tiles_area.setWidgetResizable(True)
        self.tiles_area.setFrameShape(QFrame.Shape.NoFrame)
        self.running_list = RunningList(self)
        self.empty_lbl = QLabel()
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet("color: gray; font-style: italic;")
        for w in (self.tiles_area, self.running_list, self.empty_lbl):
            self.right_stack.addWidget(w)
        rlay.addWidget(self.right_stack, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 760])

    # ── Interface commune aux vues ────────────────────────────────────────

    @property
    def icon_size(self) -> int:
        return int(self.ctl.settings.icon_size)

    def drag_enabled(self) -> bool:
        return False   # le panneau droit n'est pas un emplacement : pas de glisser

    def rebuild(self):
        self.tree.rebuild()
        self._rebuild_right()

    def refresh_status(self):
        self.tree.refresh_status()
        if self._running_names() != self._running_key:
            self._rebuild_right()
            return
        cmds = {c.name: c for c in self.ctl.app_config.commands}
        for tile in self._tiles:
            cmd = cmds.get(tile.name)
            if cmd is not None:
                tile.update_state(cmd)
        self.running_list.refresh_status(cmds)

    def current_group(self) -> str:
        return self.tree.selected_group()

    def select(self, name: Optional[str]):
        self._selected = name
        for t in self._tiles:
            t.set_selected(t.name == name)

    # ── Panneau droit ─────────────────────────────────────────────────────

    def _scope(self) -> Optional[str]:
        return self.tree.selected_group() if self.group_only_chk.isChecked() else None

    def _running_cmds(self) -> list:
        scope = self._scope()
        return [c for c in self.ctl.app_config.commands
                if self.ctl.is_running(c.name) and self.ctl.cmd_visible(c)
                and (scope is None or is_in_group(c.group, scope))]

    def _running_names(self) -> Tuple[str, ...]:
        return tuple(c.name for c in self._running_cmds()) + (str(self._scope()), self._mode())

    def _mode(self) -> str:
        return "list" if self.btn_list.isChecked() else "icons"

    def _rebuild_right(self):
        cmds = self._running_cmds()
        self._running_key = self._running_names()
        scope = self._scope()
        where = (f" — {scope.replace('/', ' › ')}" if scope
                 else (f" — {self.tr('racine')}" if scope == "" else ""))
        self.title_lbl.setText(self.tr("Applications en cours ({})").format(len(cmds)) + where)

        self._tiles = []
        container = QWidget()
        flow = FlowLayout(container)
        for cmd in cmds:
            tile = AppTile(self, cmd)
            tile.set_selected(tile.name == self._selected)
            flow.addWidget(tile)
            self._tiles.append(tile)
        old = self.tiles_area.takeWidget()
        if old is not None:
            old.deleteLater()
        self.tiles_area.setWidget(container)
        self.running_list.fill(cmds)

        if not cmds:
            self.empty_lbl.setText(self.tr("Aucune application en cours")
                                   + ("\n" + self.tr("dans ce groupe") if scope is not None else ""))
            self.right_stack.setCurrentWidget(self.empty_lbl)
        elif self._mode() == "list":
            self.right_stack.setCurrentWidget(self.running_list)
        else:
            self.right_stack.setCurrentWidget(self.tiles_area)

    def on_tree_selection(self):
        if self.group_only_chk.isChecked():
            self._rebuild_right()

    def _on_group_only(self, checked: bool):
        self.ctl.settings.explorer_group_only = checked
        self._rebuild_right()

    def _on_mode_changed(self, *_):
        self.ctl.settings.explorer_right = self._mode()
        self._rebuild_right()
