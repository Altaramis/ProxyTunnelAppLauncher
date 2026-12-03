# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
"""Vue icônes « bureau » : tuiles icône + titre, groupes en sections, onglets
ou panneau latéral (selon `settings.icon_layout`)."""
from __future__ import annotations

from typing import Dict, List, Optional

from PyQt6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QBrush, QColor, QDrag, QFont, QFontMetrics, QPainter, QPalette, QPen,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QLayout, QScrollArea,
    QSizePolicy, QSplitter, QTabBar, QTabWidget, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget, QWidgetItem,
)

from ...icon_utils import default_icon, folder_icon
from ...models import (
    child_groups, group_ancestors, group_commands, group_depth, group_name,
    is_in_group, walk_groups,
)

MIME_CMD   = "application/x-ptal-command"
MIME_GROUP = "application/x-ptal-group"

COLOR_RUNNING = QColor("#27ae60")
COLOR_MISSING = QColor("#e74c3c")


def _mime_kind(mime: QMimeData) -> Optional[str]:
    if mime.hasFormat(MIME_CMD):
        return "cmd"
    if mime.hasFormat(MIME_GROUP):
        return "group"
    return None


def _mime_value(mime: QMimeData, kind: str) -> str:
    return bytes(mime.data(MIME_CMD if kind == "cmd" else MIME_GROUP)).decode("utf-8")


def _start_drag(source: QWidget, kind: str, value: str):
    mime = QMimeData()
    mime.setData(MIME_CMD if kind == "cmd" else MIME_GROUP, value.encode("utf-8"))
    drag = QDrag(source)
    drag.setMimeData(mime)
    pix = source.grab()
    if pix.width() > 240:
        pix = pix.scaledToWidth(240, Qt.TransformationMode.SmoothTransformation)
    drag.setPixmap(pix)
    drag.setHotSpot(QPoint(min(pix.width(), 20), min(pix.height(), 20)))
    drag.exec(Qt.DropAction.MoveAction)


def _later(fn, *args):
    """Les actions de déplacement reconstruisent la vue : les différer après l'événement."""
    QTimer.singleShot(0, lambda: fn(*args))


# ── FlowLayout ────────────────────────────────────────────────────────────────

class FlowLayout(QLayout):
    """Layout qui place les widgets en ligne avec retour à la ligne."""

    def __init__(self, parent=None, spacing: int = 8):
        super().__init__(parent)
        self._items: List[QWidgetItem] = []
        self.setSpacing(spacing)
        self.setContentsMargins(4, 4, 4, 4)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = eff.x(), eff.y(), 0
        sp = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + sp
            if next_x - sp > eff.right() + 1 and line_h > 0:
                x = eff.x()
                y += line_h + sp
                next_x = x + hint.width() + sp
                line_h = 0
            if not test:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


# ── Tuile d'application ───────────────────────────────────────────────────────

class AppTile(QWidget):
    def __init__(self, view: "IconView", cmd):
        super().__init__()
        self.view = view
        self.ctl = view.ctl
        self.name = cmd.name
        self.group = cmd.group
        self.icon = self.ctl.cmd_icon(cmd)
        self.running = False
        self.missing = False
        self.selected = False
        self._hover = False
        self._press_pos: Optional[QPoint] = None
        size = view.icon_size
        fm = QFontMetrics(self.font())
        self._text_h = fm.height() * 2
        self.setFixedSize(max(88, size + 40), size + self._text_h + 22)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.update_state(cmd)

    def update_state(self, cmd):
        running = self.ctl.is_running(cmd.name)
        missing = self.ctl.proxy_missing(cmd)
        tip = self.ctl.cmd_tooltip(cmd)
        if (running, missing) != (self.running, self.missing):
            self.running, self.missing = running, missing
            self.update()
        if self.toolTip() != tip:
            self.setToolTip(tip)

    def set_selected(self, selected: bool):
        if selected != self.selected:
            self.selected = selected
            self.update()

    # ── Dessin ────────────────────────────────────────────────────────────

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        hi = pal.color(QPalette.ColorRole.Highlight)
        rect = self.rect().adjusted(2, 2, -2, -2)

        bg = QColor(0, 0, 0, 0)
        if self.running:
            bg = QColor(COLOR_RUNNING.red(), COLOR_RUNNING.green(), COLOR_RUNNING.blue(), 50)
        if self.selected:
            bg = QColor(hi.red(), hi.green(), hi.blue(), 80)
        elif self._hover:
            bg = QColor(hi.red(), hi.green(), hi.blue(), 35) if not self.running \
                else QColor(COLOR_RUNNING.red(), COLOR_RUNNING.green(), COLOR_RUNNING.blue(), 80)

        if self.running:
            pen = QPen(COLOR_RUNNING, 3)
        elif self.missing:
            pen = QPen(COLOR_MISSING, 2)
        elif self.selected:
            pen = QPen(hi, 2)
        else:
            mid = pal.color(QPalette.ColorRole.Mid)
            pen = QPen(mid if self._hover else QColor(mid.red(), mid.green(), mid.blue(), 110), 1)
        p.setPen(pen)
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(rect, 8, 8)

        size = self.view.icon_size
        ix = (self.width() - size) // 2
        iy = 8
        self.icon.paint(p, QRect(ix, iy, size, size))

        if self.running:
            d = max(10, size // 4)
            badge = QRect(ix + size - d + 3, iy - 3, d, d)
            p.setPen(QPen(pal.color(QPalette.ColorRole.Base), 2))
            p.setBrush(QBrush(COLOR_RUNNING))
            p.drawEllipse(badge)

        text_rect = QRect(4, iy + size + 4, self.width() - 8, self._text_h)
        fm = QFontMetrics(self.font())
        text = self._elide_two_lines(fm, self.name, text_rect.width())
        p.setPen(pal.color(QPalette.ColorRole.Text))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop |
                   Qt.TextFlag.TextWordWrap, text)
        p.end()

    @staticmethod
    def _elide_two_lines(fm: QFontMetrics, text: str, width: int) -> str:
        if fm.horizontalAdvance(text) <= width:
            return text
        words = text.split(" ")
        first = ""
        while words:
            candidate = (first + " " + words[0]).strip()
            if fm.horizontalAdvance(candidate) > width:
                break
            first = candidate
            words.pop(0)
        if not first:   # premier mot trop long : coupe brute
            return fm.elidedText(text, Qt.TextElideMode.ElideRight, width * 2 - fm.averageCharWidth())
        rest = fm.elidedText(" ".join(words), Qt.TextElideMode.ElideRight, width)
        return first + "\n" + rest if rest else first

    # ── Souris ────────────────────────────────────────────────────────────

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self.view.select(self.name)
        event.accept()

    def mouseMoveEvent(self, event):
        if (self._press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton and
                (event.position().toPoint() - self._press_pos).manhattanLength()
                >= QApplication.startDragDistance() and self.view.drag_enabled()):
            self._press_pos = None
            _start_drag(self, "cmd", self.name)

    def mouseReleaseEvent(self, event):
        self._press_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.ctl.activate_command(self.name)

    def contextMenuEvent(self, event):
        self.view.select(self.name)
        self.ctl.show_command_menu(self.name, event.globalPos())


# ── Grille de tuiles d'un groupe ──────────────────────────────────────────────

class TileGrid(QWidget):
    def __init__(self, view: "IconView", group: str, cmds: list):
        super().__init__()
        self.view = view
        self.group = group
        self.setAcceptDrops(True)
        self._flow = FlowLayout(self)
        self.tiles: List[AppTile] = []
        for cmd in cmds:
            tile = AppTile(view, cmd)
            self._flow.addWidget(tile)
            self.tiles.append(tile)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        if not cmds:
            self.setMinimumHeight(30)

    def paintEvent(self, event):
        if not self.tiles:
            p = QPainter(self)
            c = self.palette().color(QPalette.ColorRole.PlaceholderText)
            p.setPen(c)
            f = QFont(self.font())
            f.setItalic(True)
            p.setFont(f)
            p.drawText(self.rect().adjusted(12, 0, 0, 0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       self.tr("(vide — déposer des applications ici)"))
            p.end()
        super().paintEvent(event)

    def contextMenuEvent(self, event):
        self.view.ctl.show_empty_menu(self.group, event.globalPos())

    def mousePressEvent(self, event):
        self.view.select(None)
        super().mousePressEvent(event)

    def dragEnterEvent(self, event):
        if _mime_kind(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if _mime_kind(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        kind = _mime_kind(event.mimeData())
        if not kind:
            return
        value = _mime_value(event.mimeData(), kind)
        event.acceptProposedAction()
        ctl = self.view.ctl
        if kind == "group":
            _later(ctl.move_group, value, self.group, -1)
            return
        pos = event.position().toPoint()
        idx = -1
        for tile in self.tiles:
            if tile.geometry().contains(pos) and tile.name != value:
                names = [c.name for c in group_commands(ctl.app_config, self.group) if c.name != value]
                if tile.name in names:
                    idx = names.index(tile.name) + (1 if pos.x() > tile.geometry().center().x() else 0)
                break
        _later(ctl.move_command, value, self.group, idx)


# ── En-tête de groupe (sections) ──────────────────────────────────────────────

class GroupHeader(QWidget):
    def __init__(self, view: "IconView", path: str, indent: int, relative_to: str):
        super().__init__()
        self.view = view
        self.path = path
        self._relative_to = relative_to
        self._press_pos: Optional[QPoint] = None
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4 + indent * 18, 6, 4, 2)
        lay.setSpacing(6)
        self.arrow = QLabel()
        self.arrow.setFixedWidth(12)
        lay.addWidget(self.arrow)
        ic = QLabel()
        ic.setPixmap(folder_icon().pixmap(16, 16))
        lay.addWidget(ic)
        self.label = QLabel()
        f = QFont(self.font())
        f.setBold(True)
        self.label.setFont(f)
        lay.addWidget(self.label)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        lay.addWidget(line, 1)
        self.setToolTip(path)
        self.refresh()

    def _title(self) -> str:
        if self._relative_to and self.path.startswith(self._relative_to + "/"):
            shown = self.path[len(self._relative_to) + 1:]
        else:
            shown = self.path
        return shown.replace("/", " › ")

    def refresh(self):
        running, total = self.view.ctl.group_counts(self.path)
        self.label.setText(f"{self._title()}   ({running}/{total})")
        g = next((g for g in self.view.ctl.app_config.groups if g.path == self.path), None)
        collapsed = bool(g and g.collapsed) and not self.view.ctl.filter_active()
        self.arrow.setText("▸" if collapsed else "▾")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        event.accept()

    def mouseMoveEvent(self, event):
        if (self._press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton and
                (event.position().toPoint() - self._press_pos).manhattanLength()
                >= QApplication.startDragDistance()):
            self._press_pos = None
            _start_drag(self, "group", self.path)

    def mouseReleaseEvent(self, event):
        if self._press_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = None
            if not self.view.ctl.filter_active():
                g = next((g for g in self.view.ctl.app_config.groups if g.path == self.path), None)
                if g is not None:
                    self.view.ctl.set_group_collapsed(self.path, not g.collapsed)
                    self.view.update_visibility()

    def contextMenuEvent(self, event):
        self.view.ctl.show_group_menu(self.path, event.globalPos())

    def dragEnterEvent(self, event):
        if _mime_kind(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        kind = _mime_kind(event.mimeData())
        if not kind:
            return
        value = _mime_value(event.mimeData(), kind)
        event.acceptProposedAction()
        if kind == "cmd":
            _later(self.view.ctl.move_command, value, self.path, -1)
        elif value != self.path:
            _later(self.view.ctl.move_group, value, self.path, -1)


# ── Panneau défilant : grille racine + sections de sous-groupes ───────────────

class SectionsPanel(QScrollArea):
    def __init__(self, view: "IconView", root: str, recursive: bool):
        super().__init__()
        self.view = view
        self.root = root
        self.recursive = recursive
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.headers: Dict[str, GroupHeader] = {}
        self.grids: Dict[str, TileGrid] = {}

        container = _DropContainer(view, root)
        lay = QVBoxLayout(container)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(2)
        ctl = view.ctl
        cfg = ctl.app_config
        filtering = ctl.filter_active()

        def show_empty_grid(path: str) -> bool:
            # Un groupe sans application mais avec des sous-groupes affichés n'a pas
            # besoin de la zone « (vide — déposer…) » : son en-tête accepte le dépôt.
            return not filtering and not (recursive and child_groups(cfg, path))

        root_cmds = [c for c in group_commands(cfg, root) if ctl.cmd_visible(c)]
        if root_cmds or (root and show_empty_grid(root)):
            grid = TileGrid(view, root, root_cmds)
            self.grids[root] = grid
            lay.addWidget(grid)

        if recursive:
            base_depth = group_depth(root)
            for g in walk_groups(cfg, root):
                if filtering and not any(is_in_group(c.group, g.path) and ctl.cmd_visible(c)
                                         for c in cfg.commands):
                    continue
                header = GroupHeader(view, g.path, group_depth(g.path) - base_depth - 1, root)
                self.headers[g.path] = header
                lay.addWidget(header)
                cmds = [c for c in group_commands(cfg, g.path) if ctl.cmd_visible(c)]
                if not cmds and not show_empty_grid(g.path):
                    continue
                grid = TileGrid(view, g.path, cmds)
                grid.setContentsMargins((group_depth(g.path) - base_depth - 1) * 18, 0, 0, 0)
                self.grids[g.path] = grid
                lay.addWidget(grid)
        lay.addStretch(1)
        self.setWidget(container)
        self.update_visibility()

    def tiles(self) -> List[AppTile]:
        return [t for g in self.grids.values() for t in g.tiles]

    def update_visibility(self):
        ctl = self.view.ctl
        filtering = ctl.filter_active()
        collapsed = {g.path for g in ctl.app_config.groups if g.collapsed} if not filtering else set()
        base = set(group_ancestors(self.root))
        for path, header in self.headers.items():
            hidden = any(a in collapsed for a in group_ancestors(path)[:-1] if a not in base)
            header.setVisible(not hidden)
            header.refresh()
        for path, grid in self.grids.items():
            if path == self.root:
                continue
            hidden = any(a in collapsed for a in group_ancestors(path) if a not in base)
            grid.setVisible(not hidden)

    def refresh_status(self, cmds: dict):
        for tile in self.tiles():
            cmd = cmds.get(tile.name)
            if cmd is not None:
                tile.update_state(cmd)
        for header in self.headers.values():
            header.refresh()


class _DropContainer(QWidget):
    """Fond du panneau : dépôt = déplacer vers le groupe racine du panneau."""

    def __init__(self, view: "IconView", group: str):
        super().__init__()
        self.view = view
        self.group = group
        self.setAcceptDrops(True)

    def mousePressEvent(self, event):
        self.view.select(None)
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        self.view.ctl.show_empty_menu(self.group, event.globalPos())

    def dragEnterEvent(self, event):
        if _mime_kind(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        kind = _mime_kind(event.mimeData())
        if not kind:
            return
        value = _mime_value(event.mimeData(), kind)
        event.acceptProposedAction()
        if kind == "cmd":
            _later(self.view.ctl.move_command, value, self.group, -1)
        else:
            _later(self.view.ctl.move_group, value, self.group, -1)


# ── Onglets ───────────────────────────────────────────────────────────────────

class _DropTabBar(QTabBar):
    """Survoler un onglet pendant un glisser l'active ; déposer dessus = déplacer dans le groupe."""

    def __init__(self, view: "IconView"):
        super().__init__()
        self.view = view
        self.groups: List[str] = []
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)

    def _on_menu(self, pos):
        idx = self.tabAt(pos)
        if 0 <= idx < len(self.groups):
            gpos = self.mapToGlobal(pos)
            path = self.groups[idx]
            if path:
                self.view.ctl.show_group_menu(path, gpos)
            else:
                self.view.ctl.show_empty_menu("", gpos)

    def dragEnterEvent(self, event):
        if _mime_kind(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if _mime_kind(event.mimeData()):
            idx = self.tabAt(event.position().toPoint())
            if idx >= 0 and idx != self.currentIndex():
                self.setCurrentIndex(idx)
            event.acceptProposedAction()

    def dropEvent(self, event):
        kind = _mime_kind(event.mimeData())
        idx = self.tabAt(event.position().toPoint())
        if not kind or not (0 <= idx < len(self.groups)):
            return
        value = _mime_value(event.mimeData(), kind)
        event.acceptProposedAction()
        if kind == "cmd":
            _later(self.view.ctl.move_command, value, self.groups[idx], -1)
        elif value != self.groups[idx]:
            _later(self.view.ctl.move_group, value, self.groups[idx], -1)


# ── Arbre des groupes (panneau latéral) ───────────────────────────────────────

class _GroupTree(QTreeWidget):
    ROLE = Qt.ItemDataRole.UserRole

    def __init__(self, view: "IconView"):
        super().__init__()
        self.view = view
        self.setHeaderHidden(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)

    def _on_menu(self, pos):
        item = self.itemAt(pos)
        gpos = self.viewport().mapToGlobal(pos)
        path = item.data(0, self.ROLE) if item else ""
        if path:
            self.view.ctl.show_group_menu(path, gpos)
        else:
            self.view.ctl.show_empty_menu("", gpos)

    def dragEnterEvent(self, event):
        if _mime_kind(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if _mime_kind(event.mimeData()) and self.itemAt(event.position().toPoint()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        kind = _mime_kind(event.mimeData())
        item = self.itemAt(event.position().toPoint())
        if not kind or item is None:
            return
        value = _mime_value(event.mimeData(), kind)
        path = item.data(0, self.ROLE)
        event.acceptProposedAction()
        if kind == "cmd":
            _later(self.view.ctl.move_command, value, path, -1)
        elif value != path:
            _later(self.view.ctl.move_group, value, path, -1)


# ── Vue icônes ────────────────────────────────────────────────────────────────

class IconView(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._content: Optional[QWidget] = None
        self._panels: List[SectionsPanel] = []
        self._selected: Optional[str] = None
        self._tab_group: str = ""        # onglet actif (mode onglets)
        self._tab_recursive: bool = True
        self._side_group: str = ""       # groupe sélectionné (mode panneau latéral)
        self._scrolls: Dict[tuple, int] = {}
        self._tabs: Optional[QTabWidget] = None
        self._tab_bar: Optional[_DropTabBar] = None
        self._side_tree: Optional[_GroupTree] = None
        self._side_right: Optional[QWidget] = None

    @property
    def icon_size(self) -> int:
        return int(self.ctl.settings.icon_size)

    def drag_enabled(self) -> bool:
        return True

    # ── Construction ──────────────────────────────────────────────────────

    def rebuild(self):
        self._save_scrolls()
        if self._content is not None:
            self._lay.removeWidget(self._content)
            self._content.hide()
            self._content.setParent(None)
            self._content.deleteLater()
        self._panels = []
        self._tabs = self._tab_bar = self._side_tree = self._side_right = None
        mode = self.ctl.settings.icon_layout
        if mode == "tabs":
            self._content = self._build_tabs()
        elif mode == "sidebar":
            self._content = self._build_sidebar()
        else:
            panel = SectionsPanel(self, "", True)
            self._panels = [panel]
            self._content = panel
        self._lay.addWidget(self._content)
        self._restore_scrolls()
        self._apply_selection()

    def _save_scrolls(self):
        for p in self._panels:
            self._scrolls[(p.root, p.recursive)] = p.verticalScrollBar().value()

    def _restore_scrolls(self):
        def apply():
            for p in self._panels:
                v = self._scrolls.get((p.root, p.recursive))
                if v is not None:
                    p.verticalScrollBar().setValue(v)
        QTimer.singleShot(0, apply)

    def _build_tabs(self) -> QWidget:
        cfg = self.ctl.app_config
        tabs = QTabWidget()
        bar = _DropTabBar(self)
        tabs.setTabBar(bar)
        tabs.setDocumentMode(True)
        self._tabs, self._tab_bar = tabs, bar

        entries = [("", self.tr("Toutes"), True)]
        if any(c.group == "" for c in cfg.commands):
            entries.append(("", self.tr("Sans groupe"), False))
        entries += [(g.path, group_name(g.path), True) for g in child_groups(cfg, "")]

        current = 0
        for i, (path, title, recursive) in enumerate(entries):
            panel = SectionsPanel(self, path, recursive)
            self._panels.append(panel)
            tabs.addTab(panel, folder_icon() if path else self.ctl_root_icon(), title)
            bar.groups.append(path)
            if path == self._tab_group and recursive == self._tab_recursive:
                current = i
        tabs.setCurrentIndex(current)
        tabs.currentChanged.connect(self._on_tab_changed)
        self._refresh_tab_titles()
        return tabs

    def ctl_root_icon(self):
        return default_icon(False)

    def _on_tab_changed(self, idx: int):
        if 0 <= idx < len(self._panels):
            self._tab_group = self._panels[idx].root
            self._tab_recursive = self._panels[idx].recursive

    def _refresh_tab_titles(self):
        if not self._tabs:
            return
        for i, panel in enumerate(self._panels):
            if panel.root:
                running, total = self.ctl.group_counts(panel.root)
                title = f"{group_name(panel.root)} ({running}/{total})"
            else:
                title = self._tabs.tabText(i).split(" (")[0]
                cmds = [c for c in self.ctl.app_config.commands
                        if panel.recursive or c.group == ""]
                running = sum(1 for c in cmds if self.ctl.is_running(c.name))
                title = f"{title} ({running}/{len(cmds)})"
            if self._tabs.tabText(i) != title:
                self._tabs.setTabText(i, title)

    def _build_sidebar(self) -> QWidget:
        cfg = self.ctl.app_config
        if self._side_group and not any(g.path == self._side_group for g in cfg.groups):
            self._side_group = ""
        split = QSplitter(Qt.Orientation.Horizontal)
        tree = _GroupTree(self)
        self._side_tree = tree
        root_item = QTreeWidgetItem([self.tr("Toutes les applications")])
        root_item.setIcon(0, self.ctl_root_icon())
        root_item.setData(0, _GroupTree.ROLE, "")
        tree.addTopLevelItem(root_item)
        items = {"": root_item}
        for g in walk_groups(cfg, ""):
            parent = items.get(g.path.rpartition("/")[0], root_item)
            it = QTreeWidgetItem([group_name(g.path)])
            it.setIcon(0, folder_icon())
            it.setData(0, _GroupTree.ROLE, g.path)
            it.setToolTip(0, g.path)
            parent.addChild(it)
            items[g.path] = it
        tree.expandAll()
        tree.setCurrentItem(items.get(self._side_group, root_item))
        tree.currentItemChanged.connect(self._on_side_changed)
        split.addWidget(tree)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        chk = QCheckBox(self.tr("Inclure les sous-groupes"))
        chk.setChecked(self.ctl.settings.sidebar_include_sub)
        chk.toggled.connect(self._on_include_sub)
        rlay.addWidget(chk)
        self._side_right = right
        panel = SectionsPanel(self, self._side_group, self.ctl.settings.sidebar_include_sub)
        self._panels = [panel]
        rlay.addWidget(panel, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 800])
        self._refresh_side_counts()
        return split

    def _refresh_side_counts(self):
        if not self._side_tree:
            return
        stack = [self._side_tree.topLevelItem(i) for i in range(self._side_tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            stack.extend(it.child(i) for i in range(it.childCount()))
            path = it.data(0, _GroupTree.ROLE)
            base = group_name(path) if path else self.tr("Toutes les applications")
            running, total = self.ctl.group_counts(path)
            text = f"{base} ({running}/{total})"
            if it.text(0) != text:
                it.setText(0, text)

    def _replace_side_panel(self):
        if not self._side_right:
            return
        lay = self._side_right.layout()
        for p in self._panels:
            lay.removeWidget(p)
            p.hide()
            p.setParent(None)
            p.deleteLater()
        panel = SectionsPanel(self, self._side_group, self.ctl.settings.sidebar_include_sub)
        self._panels = [panel]
        lay.addWidget(panel, 1)
        self._apply_selection()

    def _on_side_changed(self, current, _previous):
        self._side_group = current.data(0, _GroupTree.ROLE) if current else ""
        self._replace_side_panel()

    def _on_include_sub(self, checked: bool):
        self.ctl.settings.sidebar_include_sub = checked
        self._replace_side_panel()

    # ── État ──────────────────────────────────────────────────────────────

    def refresh_status(self):
        cmds = {c.name: c for c in self.ctl.app_config.commands}
        for p in self._panels:
            p.refresh_status(cmds)
        self._refresh_tab_titles()
        self._refresh_side_counts()

    def update_visibility(self):
        for p in self._panels:
            p.update_visibility()

    def select(self, name: Optional[str]):
        self._selected = name
        self._apply_selection()

    def _apply_selection(self):
        for p in self._panels:
            for t in p.tiles():
                t.set_selected(t.name == self._selected)

    def current_group(self) -> str:
        if self._selected:
            cmd = next((c for c in self.ctl.app_config.commands if c.name == self._selected), None)
            if cmd:
                return cmd.group
        mode = self.ctl.settings.icon_layout
        if mode == "tabs":
            return self._tab_group
        if mode == "sidebar":
            return self._side_group
        return ""
