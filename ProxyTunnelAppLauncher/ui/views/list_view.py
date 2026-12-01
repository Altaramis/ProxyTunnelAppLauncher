# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
"""Vue liste : arbre Nom / Statut / Cible / Proxy / Actions avec groupes imbriqués."""
from typing import Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QTreeWidget, QTreeWidgetItem,
)

from ...icon_utils import folder_icon
from ...models import (
    child_groups, group_commands, group_name, group_parent, is_in_group,
)

COL_NAME    = 0
COL_STATUS  = 1
COL_TARGET  = 2
COL_PROXY   = 3
COL_ACTIONS = 4

ROLE      = Qt.ItemDataRole.UserRole       # nom de commande ou chemin de groupe
ROLE_KIND = Qt.ItemDataRole.UserRole + 1   # "cmd" | "group"


class CommandListView(QTreeWidget):

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._rebuilding = False
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setIndentation(16)
        self.setUniformRowHeights(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
        self.itemDoubleClicked.connect(self._on_double_clicked)
        self.itemExpanded.connect(lambda it: self._on_expand_changed(it, False))
        self.itemCollapsed.connect(lambda it: self._on_expand_changed(it, True))

    # ── Construction ──────────────────────────────────────────────────────

    def rebuild(self):
        cfg = self.ctl.app_config
        self._rebuilding = True
        scroll = self.verticalScrollBar().value()
        self.clear()
        palette = QApplication.instance().palette()
        self._bg_colors = (palette.color(QPalette.ColorRole.Base),
                           palette.color(QPalette.ColorRole.AlternateBase))
        self._group_bg = palette.color(QPalette.ColorRole.Button)
        self._row_idx = 0
        sort = self.ctl.list_sort()
        filtering = self.ctl.filter_active()

        def fill(parent_item: Optional[QTreeWidgetItem], path: str):
            for g in child_groups(cfg, path):
                if filtering and not self._group_has_visible(g.path):
                    continue
                gi = self._make_group_item(g.path)
                self._add(parent_item, gi)
                fill(gi, g.path)
                gi.setExpanded(filtering or not g.collapsed)
            cmds = [c for c in group_commands(cfg, path) if self.ctl.cmd_visible(c)]
            if sort:
                cmds.sort(key=sort[0], reverse=sort[1])
            for cmd in cmds:
                item = self._make_command_item(cmd)
                self._add(parent_item, item)
                self.setItemWidget(item, COL_STATUS, self.ctl.make_status_widget(cmd))
                self.setItemWidget(item, COL_ACTIONS, self.ctl.make_action_widget(cmd))

        fill(None, "")
        self._rebuilding = False
        self.verticalScrollBar().setValue(scroll)

    def _add(self, parent_item, item):
        if parent_item is None:
            self.addTopLevelItem(item)
        else:
            parent_item.addChild(item)
        if item.data(COL_NAME, ROLE_KIND) == "group":
            item.setFirstColumnSpanned(True)

    def _group_has_visible(self, path: str) -> bool:
        return any(is_in_group(c.group, path) and self.ctl.cmd_visible(c)
                   for c in self.ctl.app_config.commands)

    def _group_label(self, path: str) -> str:
        running, total = self.ctl.group_counts(path)
        return f"{group_name(path)}   ({running}/{total})"

    def _make_group_item(self, path: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        item.setData(COL_NAME, ROLE, path)
        item.setData(COL_NAME, ROLE_KIND, "group")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                      Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        item.setText(COL_NAME, self._group_label(path))
        item.setIcon(COL_NAME, folder_icon())
        item.setToolTip(COL_NAME, path)
        font = QFont(self.font())
        font.setBold(True)
        item.setFont(COL_NAME, font)
        for col in range(self.columnCount()):
            item.setBackground(col, QBrush(self._group_bg))
        return item

    def _make_command_item(self, cmd) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        item.setData(COL_NAME, ROLE, cmd.name)
        item.setData(COL_NAME, ROLE_KIND, "cmd")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                      Qt.ItemFlag.ItemIsDragEnabled)
        item.setText(COL_NAME, cmd.name)
        item.setIcon(COL_NAME, self.ctl.cmd_icon(cmd))
        item.setText(COL_TARGET, f"{cmd.target_host}:{cmd.target_port}" if cmd.target_host else "—")
        item.setText(COL_PROXY, cmd.proxy or "—")
        if self.ctl.proxy_missing(cmd):
            item.setForeground(COL_PROXY, QBrush(QColor("#e74c3c")))
        bg = self._bg_colors[self._row_idx % 2]
        self._row_idx += 1
        tip = self.ctl.cmd_tooltip(cmd)
        for col in range(self.columnCount()):
            item.setBackground(col, QBrush(bg))
            item.setToolTip(col, tip)
        return item

    # ── Rafraîchissement d'état (timer) ───────────────────────────────────

    def refresh_status(self):
        cmds = {c.name: c for c in self.ctl.app_config.commands}
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            stack.extend(item.child(i) for i in range(item.childCount()))
            key = item.data(COL_NAME, ROLE)
            if item.data(COL_NAME, ROLE_KIND) == "group":
                label = self._group_label(key)
                if item.text(COL_NAME) != label:
                    item.setText(COL_NAME, label)
                continue
            cmd = cmds.get(key)
            if cmd is None:
                continue
            self.ctl.update_row_widgets(self.itemWidget(item, COL_STATUS),
                                        self.itemWidget(item, COL_ACTIONS), cmd)
            tip = self.ctl.cmd_tooltip(cmd)
            if item.toolTip(COL_NAME) != tip:
                for col in range(self.columnCount()):
                    item.setToolTip(col, tip)

    # ── Sélection courante ────────────────────────────────────────────────

    def current_group(self) -> str:
        item = self.currentItem()
        if item is None or not item.isSelected():
            return ""
        key = item.data(COL_NAME, ROLE)
        if item.data(COL_NAME, ROLE_KIND) == "group":
            return key
        cmd = next((c for c in self.ctl.app_config.commands if c.name == key), None)
        return cmd.group if cmd else ""

    def set_all_expanded(self, expanded: bool):
        self.expandAll() if expanded else self.collapseAll()

    # ── Événements ────────────────────────────────────────────────────────

    def _on_expand_changed(self, item, collapsed: bool):
        if self._rebuilding or self.ctl.filter_active():
            return
        if item.data(COL_NAME, ROLE_KIND) == "group":
            self.ctl.set_group_collapsed(item.data(COL_NAME, ROLE), collapsed)

    def _on_double_clicked(self, item, _column):
        if item.data(COL_NAME, ROLE_KIND) == "cmd":
            self.ctl.activate_command(item.data(COL_NAME, ROLE))

    def _on_context_menu(self, pos):
        gpos = self.viewport().mapToGlobal(pos)
        item = self.itemAt(pos)
        if item is None:
            self.ctl.show_empty_menu("", gpos)
        elif item.data(COL_NAME, ROLE_KIND) == "group":
            self.ctl.show_group_menu(item.data(COL_NAME, ROLE), gpos)
        else:
            self.ctl.show_command_menu(item.data(COL_NAME, ROLE), gpos)

    def mousePressEvent(self, event):
        if self.itemAt(event.pos()) is None:
            self.clearSelection()
        super().mousePressEvent(event)

    def dropEvent(self, event):
        dragged = self.currentItem()
        if dragged is None:
            event.ignore()
            return
        kind = dragged.data(COL_NAME, ROLE_KIND)
        key = dragged.data(COL_NAME, ROLE)
        pos = event.position().toPoint()
        target = self.itemAt(pos)
        # Les items sont reconstruits par le contrôleur : on ne laisse pas Qt les déplacer.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if target is dragged:
            return

        cfg = self.ctl.app_config
        if target is None:
            action = (self.ctl.move_command, key, "", -1) if kind == "cmd" \
                else (self.ctl.move_group, key, "", -1)
        else:
            t_kind = target.data(COL_NAME, ROLE_KIND)
            t_key = target.data(COL_NAME, ROLE)
            rect = self.visualItemRect(target)
            rel = (pos.y() - rect.top()) / max(1, rect.height())
            if t_kind == "group":
                if kind == "cmd":
                    # sur un groupe = dedans ; tout en haut = avant le groupe (dans son parent)
                    action = ((self.ctl.move_command, key, group_parent(t_key), -1) if rel < 0.25
                              else (self.ctl.move_command, key, t_key, 0 if rel > 0.75 else -1))
                else:
                    if rel < 0.25 or rel > 0.75:
                        parent = group_parent(t_key)
                        siblings = [g.path for g in child_groups(cfg, parent) if g.path != key]
                        idx = siblings.index(t_key) + (1 if rel > 0.75 else 0) if t_key in siblings else -1
                        action = (self.ctl.move_group, key, parent, idx)
                    else:
                        action = (self.ctl.move_group, key, t_key, -1)
            else:
                t_cmd = next((c for c in cfg.commands if c.name == t_key), None)
                if t_cmd is None:
                    return
                if kind == "cmd":
                    names = [c.name for c in group_commands(cfg, t_cmd.group) if c.name != key]
                    idx = names.index(t_key) + (1 if rel >= 0.5 else 0)
                    action = (self.ctl.move_command, key, t_cmd.group, idx)
                else:
                    action = (self.ctl.move_group, key, t_cmd.group, -1)
        fn, *args = action
        QTimer.singleShot(0, lambda: fn(*args))
