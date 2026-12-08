# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import copy
import html
import json
import logging
import logging.handlers
import os
import queue
import sys
import time
from typing import List, Optional

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor, QIcon, QKeySequence, QPalette, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
    QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from .. import __version__
from ..config_io import ConfigLoadError, config_to_dict, load_config, save_config
from ..icon_utils import command_icon, folder_icon
from ..models import (
    AppConfig, CommandEntry, GroupEntry, PortRangeExhaustedError, add_group,
    delete_group, ensure_groups, find_group, group_ancestors, group_depth,
    group_join, group_name,
    group_parent, is_in_group, move_command, move_group, normalize_group_path,
    rename_group, walk_groups,
)
from ..settings_io import SettingsLoadError, load_settings, save_settings
from ..tunnel_manager import TunnelManager
from .dialogs.command_dialog import CommandDialog
from .dialogs.icon_picker_dialog import IconPickerDialog
from .dialogs.import_dialog import ImportDialog
from .dialogs.proxy_dialog import ProxyManagerDialog
from .dialogs.settings_dialog import SettingsDialog
from .dialogs.variables_dialog import VariablesDialog
from .log_window import LogWindow
from .tree_delegate import TreeDelegate
from .views.explorer_view import ExplorerView
from .views.icon_view import IconView
from .views.list_view import (COL_ACTIONS, COL_NAME, COL_PROXY, COL_STATUS,
                              COL_TARGET, CommandListView)

logger = logging.getLogger(__name__)


def _action_widget(margins=(4, 2, 4, 2), spacing=4):
    w = QWidget()
    from PyQt6.QtWidgets import QHBoxLayout
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return w, lay


def _dark_palette() -> QPalette:
    p = QPalette()
    dark    = QColor(53,  53,  53)
    darker  = QColor(35,  35,  35)
    mid     = QColor(75,  75,  75)
    text    = QColor(220, 220, 220)
    hi      = QColor(42,  130, 218)
    p.setColor(QPalette.ColorRole.Window,         dark)
    p.setColor(QPalette.ColorRole.WindowText,      text)
    p.setColor(QPalette.ColorRole.Base,            darker)
    p.setColor(QPalette.ColorRole.AlternateBase,   dark)
    p.setColor(QPalette.ColorRole.ToolTipBase,     dark)
    p.setColor(QPalette.ColorRole.ToolTipText,     text)
    p.setColor(QPalette.ColorRole.Text,            text)
    p.setColor(QPalette.ColorRole.Button,          mid)
    p.setColor(QPalette.ColorRole.ButtonText,      text)
    p.setColor(QPalette.ColorRole.BrightText,      QColor(255, 100, 100))
    p.setColor(QPalette.ColorRole.Highlight,       hi)
    p.setColor(QPalette.ColorRole.HighlightedText, Qt.GlobalColor.white)
    p.setColor(QPalette.ColorRole.Link,            hi)
    p.setColor(QPalette.ColorRole.Midlight,        mid)
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(140, 140, 140))
    return p


def _light_palette() -> QPalette:
    p = QPalette()
    white = QColor(255, 255, 255)
    bg    = QColor(245, 245, 245)
    text  = QColor(20,  20,  20)
    hi    = QColor(0,   120, 215)
    p.setColor(QPalette.ColorRole.Window,          bg)
    p.setColor(QPalette.ColorRole.WindowText,       text)
    p.setColor(QPalette.ColorRole.Base,             white)
    p.setColor(QPalette.ColorRole.AlternateBase,    QColor(235, 235, 235))
    p.setColor(QPalette.ColorRole.ToolTipBase,      white)
    p.setColor(QPalette.ColorRole.ToolTipText,      text)
    p.setColor(QPalette.ColorRole.Text,             text)
    p.setColor(QPalette.ColorRole.Button,           bg)
    p.setColor(QPalette.ColorRole.ButtonText,       text)
    p.setColor(QPalette.ColorRole.BrightText,       QColor(200, 0, 0))
    p.setColor(QPalette.ColorRole.Highlight,        hi)
    p.setColor(QPalette.ColorRole.HighlightedText,  white)
    p.setColor(QPalette.ColorRole.Link,             hi)
    # Sans ce rôle, Qt garde un gris quasi blanc : textes indicatifs invisibles
    p.setColor(QPalette.ColorRole.PlaceholderText,  QColor(120, 120, 120))
    return p


class MainWindow(QMainWindow):
    CONFIG_FILE   = "configs.json"
    SETTINGS_FILE = "settings.json"

    def __init__(self):
        super().__init__()
        self._base_title = f"ProxyTunnel AppLauncher  v{__version__}"
        self.setWindowTitle(self._base_title)
        self.resize(1100, 660)
        if getattr(sys, "frozen", False):
            # PyInstaller extrait dans sys._MEIPASS ; Nuitka place les fichiers à côté de l'exe
            _logo_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        else:
            _logo_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        _logo_path = os.path.join(_logo_dir, "logo.png")
        if os.path.exists(_logo_path):
            self.setWindowIcon(QIcon(_logo_path))

        # Fichiers illisibles au démarrage : ne jamais les écraser automatiquement
        self._settings_load_error: Optional[str] = None
        try:
            self.settings = load_settings(self.SETTINGS_FILE, strict=True)
        except SettingsLoadError as e:
            self.settings = load_settings(self.SETTINGS_FILE)   # valeurs par défaut
            self._settings_load_error = str(e)
        self._settings_snapshot = self._settings_dump()
        self.app_config = AppConfig()
        self._config_snapshot: Optional[str] = None     # état enregistré (JSON)
        self._config_stat = None                        # (mtime, taille) au dernier chargement/enregistrement
        self._config_load_error: Optional[str] = None

        self.log_q = queue.Queue()
        self._log_window = LogWindow(self)

        self.tunnel_manager = TunnelManager(
            log_fn=self._log_from_manager,
            port_range=(20000, 30000),
        )
        self.tunnel_manager.session_ended.connect(self._on_session_ended)

        self._file_logger = logging.getLogger("ProxyTunnelAppLauncher")
        self._reconfigure_file_logger()

        self._sort_col: int = -1
        self._sort_dir: int = 1
        self._filter: str = ""
        self._dirty_views: set = set()
        self._build_ui()
        self._apply_theme(self.settings.theme)
        self._load_default_config()

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start(500)

        self._log_timer = QTimer(self)
        self._log_timer.timeout.connect(self._poll_log_queue)
        self._log_timer.start(200)

    # ── Build UI ──────────────────────────────────────────────────────────

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(4)

        # ── Filtre ────────────────────────────────────────────────────────
        top = QHBoxLayout()
        top.setContentsMargins(0, 2, 0, 0)
        self.filter_edit = QLineEdit()
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setPlaceholderText(self.tr("Filtrer (nom, cible, proxy, groupe, commande)…"))
        # Reconstruction différée : une seule fois quand la saisie s'arrête
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(200)
        self._filter_timer.timeout.connect(self._apply_filter)
        self.filter_edit.textChanged.connect(lambda _: self._filter_timer.start())
        top.addWidget(self.filter_edit, 1)
        layout.addLayout(top)

        # ── Vue liste ─────────────────────────────────────────────────────
        self.list_view = CommandListView(self)
        self.list_view.setColumnCount(5)
        self.list_view.setHeaderLabels([
            self.tr("Nom"), self.tr("Statut"), self.tr("Cible"),
            self.tr("Proxy"), self.tr("Actions"),
        ])
        hdr = self.list_view.header()
        hdr.setSectionResizeMode(COL_NAME,    QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(COL_STATUS,  QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(COL_TARGET,  QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(COL_PROXY,   QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(COL_ACTIONS, QHeaderView.ResizeMode.ResizeToContents)
        self.list_view.setColumnWidth(COL_NAME,   200)
        self.list_view.setColumnWidth(COL_STATUS, 230)
        self.list_view.setColumnWidth(COL_TARGET, 160)
        self.list_view.setColumnWidth(COL_PROXY,  140)
        hdr.setSectionsMovable(False)
        hdr.setSectionsClickable(True)
        hdr.sectionClicked.connect(self._on_header_clicked)
        self._delegate = TreeDelegate(self.list_view, self.list_view)
        self.list_view.setItemDelegate(self._delegate)

        # ── Vue icônes ────────────────────────────────────────────────────
        self.icon_view = IconView(self)

        # ── Vue explorateur ───────────────────────────────────────────────
        self.explorer_view = ExplorerView(self)

        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self.list_view)
        self.view_stack.addWidget(self.icon_view)
        self.view_stack.addWidget(self.explorer_view)
        layout.addWidget(self.view_stack, 1)

        # ── Bottom bar ────────────────────────────────────────────────────
        bottom = QWidget()
        bb = QHBoxLayout(bottom)
        bb.setContentsMargins(0, 2, 0, 2)
        bb.setSpacing(6)

        for key, slot, style in [
            ("Ajouter",      lambda: self._add_command(), "background:#27ae60;color:white;border-radius:3px;"),
            ("Nouveau groupe", lambda: self._new_group(self._active_view().current_group()), ""),
            ("Enregistrer",  self._save_config_now,   ""),
            ("Recharger",    self._reload_config,      ""),
            ("Tout arrêter", self._stop_all,           "background:#c0392b;color:white;border-radius:3px;"),
            ("Exporter",     self._export_config,      ""),
            ("Importer",     self._import_config,      ""),
            ("Variables",    self._open_variables,     ""),
            ("Proxies",      self._open_proxy_manager, ""),
            ("Paramètres",   self._open_settings,      ""),
            ("Journal",      self._open_log_window,    ""),
        ]:
            btn = QPushButton(self.tr(key))
            if style:
                btn.setStyleSheet(style)
            btn.clicked.connect(slot)
            bb.addWidget(btn)
            if key == "Enregistrer":
                self._btn_save = btn
                btn.setToolTip(self.tr("Enregistrer la configuration dans {} (Ctrl+S)").format(self.CONFIG_FILE))
            elif key == "Recharger":
                btn.setToolTip(self.tr("Recharger {} depuis le disque (abandonne les modifications non enregistrées)")
                               .format(self.CONFIG_FILE))
            if key in ("Nouveau groupe", "Recharger", "Tout arrêter"):
                sep = QLabel(" | ")
                sep.setStyleSheet("color:gray;")
                bb.addWidget(sep)

        bb.addStretch()

        view_btn = QToolButton()
        view_btn.setText(self.tr("Vue ▾"))
        view_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        view_menu = QMenu(view_btn)
        view_menu.aboutToShow.connect(lambda: self._fill_view_menu(view_menu))
        view_btn.setMenu(view_menu)
        bb.addWidget(view_btn)

        theme_btn = QToolButton()
        theme_btn.setText(self.tr("Thème ▾"))
        theme_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        theme_menu = QMenu(theme_btn)
        for t in ("Système", "Clair", "Sombre"):
            action = theme_menu.addAction(self.tr(t))
            action.triggered.connect(lambda _, th=t: self._apply_theme(th))
        theme_btn.setMenu(theme_menu)
        bb.addWidget(theme_btn)
        layout.addWidget(bottom)

        # ── Status bar ────────────────────────────────────────────────────
        self._sb_cmds    = QLabel()
        self._sb_running = QLabel()
        self._sb_log     = QLabel()
        self._sb_dirty   = QLabel()
        self._sb_dirty.setStyleSheet("color:#e67e22;font-weight:bold;")
        sb = self.statusBar()
        for w in (self._sb_cmds, self._sb_running, self._sb_log, self._sb_dirty):
            sb.addWidget(w)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Save), self, self._save_config_now)
        self._update_status_bar()

    # ── Theme ─────────────────────────────────────────────────────────────

    def _apply_theme(self, theme: str):
        self.settings.theme = theme
        app = QApplication.instance()
        if theme == "Sombre":
            app.setPalette(_dark_palette())
        elif theme == "Clair":
            app.setPalette(_light_palette())
        else:
            app.setPalette(app.style().standardPalette())
        if hasattr(self, "list_view"):
            self._rebuild_views()

    # ── Vues ──────────────────────────────────────────────────────────────

    def _active_view(self):
        return {"icons": self.icon_view, "explorer": self.explorer_view}.get(
            self.settings.view_mode, self.list_view)

    def _all_views(self) -> set:
        return {self.list_view, self.icon_view, self.explorer_view}

    def _rebuild_views(self):
        """Reconstruit la vue affichée ; l'autre sera reconstruite à son affichage."""
        active = self._active_view()
        active.rebuild()
        self._dirty_views = self._all_views() - {active}
        self._update_status_bar()

    def _apply_view_mode(self):
        active = self._active_view()
        self.view_stack.setCurrentWidget(active)
        if active in self._dirty_views:
            active.rebuild()
            self._dirty_views.discard(active)

    def _set_view_mode(self, mode: str):
        self.settings.view_mode = mode
        self._apply_view_mode()

    def _set_icon_layout(self, layout: str):
        self.settings.icon_layout = layout
        self.settings.view_mode = "icons"
        self._dirty_views.add(self.icon_view)
        self._apply_view_mode()

    def _fill_view_menu(self, menu: QMenu):
        menu.clear()
        for mode, label in (("list", self.tr("Liste")), ("icons", self.tr("Icônes")),
                            ("explorer", self.tr("Explorateur"))):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.settings.view_mode == mode)
            act.triggered.connect(lambda _, m=mode: self._set_view_mode(m))
        menu.addSeparator()
        sub = menu.addMenu(self.tr("Groupes en vue icônes"))
        for lay, label in (("sections", self.tr("Sections repliables")),
                           ("tabs", self.tr("Onglets")),
                           ("sidebar", self.tr("Panneau latéral"))):
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.settings.icon_layout == lay)
            act.triggered.connect(lambda _, l=lay: self._set_icon_layout(l))
        sub_size = menu.addMenu(self.tr("Taille des icônes"))
        for size in (32, 48, 64, 96):
            act = sub_size.addAction(self.tr("{} px").format(size))
            act.setCheckable(True)
            act.setChecked(self.settings.icon_size == size)
            act.triggered.connect(lambda _, s=size: self._set_icon_size(s))
        menu.addSeparator()
        menu.addAction(self.tr("Tout déplier")).triggered.connect(lambda: self._set_all_collapsed(False))
        menu.addAction(self.tr("Tout replier")).triggered.connect(lambda: self._set_all_collapsed(True))

    def _set_icon_size(self, size: int):
        self.settings.icon_size = size
        self._dirty_views.add(self.icon_view)
        self._set_view_mode("icons")

    def _apply_filter(self):
        text = self.filter_edit.text().strip().lower()
        if text != self._filter:
            self._filter = text
            self._rebuild_views()

    def _on_header_clicked(self, col: int):
        if col == COL_ACTIONS:
            return
        hdr = self.list_view.header()
        if self._sort_col == col:
            if self._sort_dir == 1:
                self._sort_dir = -1
            else:
                self._sort_col = -1
                hdr.setSortIndicatorShown(False)
                self.list_view.setDragEnabled(True)
                self.list_view.setAcceptDrops(True)
                self.list_view.rebuild()
                return
        else:
            self._sort_col = col
            self._sort_dir = 1
        hdr.setSortIndicatorShown(True)
        hdr.setSortIndicator(col, Qt.SortOrder.AscendingOrder if self._sort_dir == 1
                             else Qt.SortOrder.DescendingOrder)
        self.list_view.setDragEnabled(False)
        self.list_view.setAcceptDrops(False)
        self.list_view.rebuild()

    def _sort_key(self, col):
        if col == COL_NAME:
            return lambda c: c.name.lower()
        if col == COL_STATUS:
            return lambda c: 0 if self.tunnel_manager.is_running(c.name) else 1
        if col == COL_TARGET:
            return lambda c: f"{c.target_host}:{c.target_port:05d}"
        if col == COL_PROXY:
            return lambda c: c.proxy.lower()
        return lambda c: 0

    # ── Interface contrôleur des vues (voir ui/views/__init__.py) ────────

    def list_sort(self):
        if self._sort_col == -1:
            return None
        return self._sort_key(self._sort_col), self._sort_dir == -1

    def filter_active(self) -> bool:
        return bool(self._filter)

    def cmd_visible(self, cmd: CommandEntry) -> bool:
        if not self._filter:
            return True
        hay = " ".join((cmd.name, cmd.target_host, str(cmd.target_port),
                        cmd.proxy, cmd.group, cmd.command)).lower()
        return all(word in hay for word in self._filter.split())

    def is_running(self, name: str) -> bool:
        return self.tunnel_manager.is_running(name)

    def proxy_missing(self, cmd: CommandEntry) -> bool:
        return bool(cmd.proxy) and not any(p.name == cmd.proxy for p in self.app_config.proxies)

    def cmd_icon(self, cmd: CommandEntry) -> QIcon:
        return command_icon(cmd, self.settings.variables)

    def group_counts(self, path: str):
        cmds = [c for c in self.app_config.commands if is_in_group(c.group, path)]
        return sum(1 for c in cmds if self.tunnel_manager.is_running(c.name)), len(cmds)

    def cmd_tooltip(self, cmd: CommandEntry) -> str:
        e = html.escape
        running = self.tunnel_manager.is_running(cmd.name)
        if running:
            port = self.tunnel_manager.get_local_port(cmd.name)
            status = (self.tr("En cours (direct)") if port is None
                      else self.tr("En cours — 127.0.0.1:{}").format(port))
            status += self._instances_suffix(cmd.name)
            status = f"<span style='color:#27ae60'><b>● {e(status)}</b></span>"
        else:
            status = f"<span style='color:#7f8c8d'>○ {e(self.tr('Arrêté'))}</span>"
        if not cmd.proxy:
            proxy = e(self.tr("aucun (lancement direct)"))
        elif self.proxy_missing(cmd):
            proxy = f"<span style='color:#e74c3c'>{e(self.tr('{} (manquant)').format(cmd.proxy))}</span>"
        else:
            proxy = e(cmd.proxy)
        target = f"{cmd.target_host}:{cmd.target_port}" if cmd.target_host else "—"
        rows = [
            (self.tr("Statut"), status),
            (self.tr("Cible"), e(target)),
            (self.tr("Proxy"), proxy),
        ]
        if cmd.group:
            rows.append((self.tr("Groupe"), e(cmd.group.replace("/", " › "))))
        resolved = self._resolve_cmd_tooltip(cmd)
        rows.append((self.tr("Commande"), f"<code>{e(resolved)}</code>"))
        if resolved != cmd.command:
            rows.append((self.tr("Template"), f"<code>{e(cmd.command)}</code>"))
        body = "".join(f"<tr><td style='color:gray;padding-right:8px'>{e(k)}</td><td>{v}</td></tr>"
                       for k, v in rows)
        return f"<b>{e(cmd.name)}</b><table>{body}</table>"

    def _resolve_cmd_tooltip(self, cmd: CommandEntry) -> str:
        from ..models import resolve_text
        if not cmd.proxy:
            return resolve_text(cmd.command, self.settings.variables,
                                resolve_text(cmd.target_host, self.settings.variables),
                                str(cmd.target_port))
        port = self.tunnel_manager.get_local_port(cmd.name)
        if port:
            return resolve_text(cmd.command, self.settings.variables, "127.0.0.1", str(port))
        return resolve_text(cmd.command, self.settings.variables, "127.0.0.1", "?")

    def running_text(self, name: str) -> str:
        return self._running_text(name)

    def _instances_suffix(self, name: str) -> str:
        n = self.tunnel_manager.instance_count(name)
        return self.tr(" — {} instances").format(n) if n > 1 else ""

    def _running_text(self, name: str) -> str:
        port = self.tunnel_manager.get_local_port(name)
        if port is None:
            text = self.tr("  ● En cours  (direct)")
        else:
            text = self.tr("  ● En cours  127.0.0.1:{}").format(port)
        return text + self._instances_suffix(name)

    def make_status_widget(self, cmd: CommandEntry) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.addWidget(QLabel())
        self._update_status_label(w, cmd)
        return w

    def _update_status_label(self, w: Optional[QWidget], cmd: CommandEntry):
        lbl = w.findChild(QLabel) if w else None
        if not lbl:
            return
        if self.tunnel_manager.is_running(cmd.name):
            text = self._running_text(cmd.name)
            style = "color:#27ae60;font-weight:bold;background:transparent;"
        else:
            text = self.tr("  ○ Arrêté")
            style = "color:#7f8c8d;background:transparent;"
        if lbl.text() != text:
            lbl.setText(text)
            lbl.setStyleSheet(style)

    def make_action_widget(self, cmd: CommandEntry) -> QWidget:
        w, lay = _action_widget()
        running = self.tunnel_manager.is_running(cmd.name)

        relaunch_mode = cmd.keep_alive or cmd.no_auto_cmd
        launch_label = self.tr("Relancer") if (relaunch_mode and running) else self.tr("Lancer")
        btn_launch = QPushButton(launch_label)
        btn_launch.setObjectName("btn_launch")
        btn_launch.setEnabled(True if relaunch_mode else not running)
        btn_launch.setStyleSheet(
            "QPushButton { background:#2980b9; color:white; border-radius:3px; }"
            "QPushButton:disabled { background:#95a5a6; color:#ecf0f1; border-radius:3px; }"
        )
        btn_launch.clicked.connect(lambda _, n=cmd.name: self._launch_by_name(n))

        btn_kill = QPushButton(self.tr("Tuer"))
        btn_kill.setObjectName("btn_kill")
        btn_kill.setEnabled(running)
        btn_kill.setStyleSheet(
            "QPushButton { background:#c0392b; color:white; border-radius:3px; }"
            "QPushButton:disabled { background:#95a5a6; color:#ecf0f1; border-radius:3px; }"
        )
        btn_kill.clicked.connect(lambda _, n=cmd.name: self.tunnel_manager.kill(n))

        btn_edit = QPushButton(self.tr("Modifier"))
        btn_edit.setStyleSheet("background:#5d6d7e;color:white;border-radius:3px;")
        btn_edit.clicked.connect(lambda _, n=cmd.name: self._edit_by_name(n))

        for b in (btn_launch, btn_kill, btn_edit):
            lay.addWidget(b)
        return w

    def update_row_widgets(self, status_w: Optional[QWidget], action_w: Optional[QWidget],
                           cmd: CommandEntry):
        self._update_status_label(status_w, cmd)
        if not action_w:
            return
        running = self.tunnel_manager.is_running(cmd.name)
        bl = action_w.findChild(QPushButton, "btn_launch")
        bk = action_w.findChild(QPushButton, "btn_kill")
        if bl:
            if cmd.keep_alive or cmd.no_auto_cmd:
                bl.setEnabled(True)
                bl.setText(self.tr("Relancer") if running else self.tr("Lancer"))
            else:
                bl.setEnabled(not running)
        if bk:
            bk.setEnabled(running)

    def activate_command(self, name: str):
        cmd = self._find_cmd(name)
        if cmd and ((cmd.keep_alive or cmd.no_auto_cmd) or not self.tunnel_manager.is_running(name)):
            self._launch_command(cmd)

    def set_group_collapsed(self, path: str, collapsed: bool):
        g = find_group(self.app_config, path)
        if g is not None and g.collapsed != collapsed:
            g.collapsed = collapsed
            self._dirty_views |= self._all_views() - {self._active_view()}

    def move_command(self, name: str, group: str, index: int = -1):
        if move_command(self.app_config, name, group, index):
            self._rebuild_views()

    def move_group(self, path: str, new_parent: str, index: int = -1):
        new_parent = normalize_group_path(new_parent)
        if new_parent == path or new_parent.startswith(path + "/"):
            return
        if move_group(self.app_config, path, new_parent, index) is None:
            QMessageBox.information(
                self, self.tr("Déplacer le groupe"),
                self.tr("Un groupe « {} » existe déjà à cet endroit.").format(group_name(path)))
            return
        self._rebuild_views()

    # ── Menus contextuels ─────────────────────────────────────────────────

    def show_command_menu(self, name: str, global_pos):
        cmd = self._find_cmd(name)
        if not cmd:
            return
        running = self.tunnel_manager.is_running(name)
        relaunch_mode = cmd.keep_alive or cmd.no_auto_cmd
        menu = QMenu(self)

        act_launch = menu.addAction(self.tr("Relancer") if (relaunch_mode and running)
                                    else self.tr("Lancer"))
        act_launch.setEnabled(relaunch_mode or not running)
        act_launch.triggered.connect(lambda: self._launch_command(cmd))
        act_kill = menu.addAction(self.tr("Tuer"))
        act_kill.setEnabled(running)
        act_kill.triggered.connect(lambda: self.tunnel_manager.kill(name))
        menu.addSeparator()
        menu.addAction(self.tr("Modifier…")).triggered.connect(lambda: self._edit_command(cmd))
        menu.addAction(self.tr("Dupliquer")).triggered.connect(lambda: self._duplicate_command(cmd))
        menu.addAction(self.tr("Changer l'icône…")).triggered.connect(lambda: self._change_icon(cmd))
        if cmd.icon:
            menu.addAction(self.tr("Icône automatique")).triggered.connect(
                lambda: self._set_icon(cmd, ""))
        self._add_move_menu(menu, cmd)
        menu.addSeparator()
        menu.addAction(self.tr("Supprimer")).triggered.connect(lambda: self._delete_command(cmd))
        menu.exec(global_pos)

    def _add_move_menu(self, menu: QMenu, cmd: CommandEntry):
        sub = menu.addMenu(folder_icon(), self.tr("Déplacer vers"))
        act = sub.addAction(self.tr("(Racine)"))
        act.setCheckable(True)
        act.setChecked(cmd.group == "")
        act.triggered.connect(lambda: self.move_command(cmd.name, "", -1))
        groups = walk_groups(self.app_config)
        if groups:
            sub.addSeparator()
        for g in groups:
            act = sub.addAction("    " * (group_depth(g.path) - 1) + group_name(g.path))
            act.setCheckable(True)
            act.setChecked(cmd.group == g.path)
            act.setToolTip(g.path)
            act.triggered.connect(lambda _, p=g.path: self.move_command(cmd.name, p, -1))
        sub.addSeparator()
        sub.addAction(self.tr("Nouveau groupe…")).triggered.connect(
            lambda: self._new_group("", move_cmd=cmd.name))

    def show_group_menu(self, path: str, global_pos):
        if not path:
            self.show_empty_menu("", global_pos)
            return
        running, total = self.group_counts(path)
        menu = QMenu(self)
        act = menu.addAction(self.tr("Lancer tout le groupe"))
        act.setEnabled(total > running)
        act.triggered.connect(lambda: self._launch_group(path))
        act = menu.addAction(self.tr("Tuer tout le groupe"))
        act.setEnabled(running > 0)
        act.triggered.connect(lambda: self._kill_group(path))
        menu.addSeparator()
        menu.addAction(self.tr("Nouvelle application ici…")).triggered.connect(
            lambda: self._add_command(path))
        menu.addAction(self.tr("Nouveau sous-groupe…")).triggered.connect(
            lambda: self._new_group(path))
        menu.addAction(self.tr("Renommer le groupe…")).triggered.connect(
            lambda: self._rename_group(path))
        menu.addAction(self.tr("Supprimer le groupe")).triggered.connect(
            lambda: self._delete_group(path))
        menu.addSeparator()
        menu.addAction(self.tr("Tout déplier")).triggered.connect(lambda: self._set_all_collapsed(False))
        menu.addAction(self.tr("Tout replier")).triggered.connect(lambda: self._set_all_collapsed(True))
        menu.exec(global_pos)

    def show_empty_menu(self, group: str, global_pos):
        menu = QMenu(self)
        if group:
            menu.addAction(self.tr("Nouvelle application ici…")).triggered.connect(
                lambda: self._add_command(group))
            menu.addAction(self.tr("Nouveau sous-groupe…")).triggered.connect(
                lambda: self._new_group(group))
            menu.addSeparator()
            menu.addAction(self.tr("Options du groupe « {} »").format(group_name(group))).setEnabled(False)
            act = menu.addAction(self.tr("Lancer tout le groupe"))
            act.triggered.connect(lambda: self._launch_group(group))
            act = menu.addAction(self.tr("Tuer tout le groupe"))
            act.triggered.connect(lambda: self._kill_group(group))
        else:
            menu.addAction(self.tr("Nouvelle application…")).triggered.connect(
                lambda: self._add_command(""))
            menu.addAction(self.tr("Nouveau groupe…")).triggered.connect(
                lambda: self._new_group(""))
        menu.addSeparator()
        menu.addAction(self.tr("Tout déplier")).triggered.connect(lambda: self._set_all_collapsed(False))
        menu.addAction(self.tr("Tout replier")).triggered.connect(lambda: self._set_all_collapsed(True))
        menu.exec(global_pos)

    # ── Groupes ───────────────────────────────────────────────────────────

    def _new_group(self, parent: str, move_cmd: Optional[str] = None) -> Optional[str]:
        where = parent.replace("/", " › ") if parent else self.tr("(Racine)")
        name, ok = QInputDialog.getText(
            self, self.tr("Nouveau groupe"),
            self.tr("Nom du groupe dans {}\n(« / » pour créer des sous-groupes) :").format(where))
        path = group_join(parent, name) if ok else ""
        if not path:
            return None
        if find_group(self.app_config, path) and not move_cmd:
            QMessageBox.information(self, self.tr("Nouveau groupe"),
                                    self.tr("Le groupe « {} » existe déjà.").format(path))
            return None
        add_group(self.app_config, path)
        if move_cmd:
            move_command(self.app_config, move_cmd, path, -1)
        self._rebuild_views()
        return path

    def _rename_group(self, path: str):
        name, ok = QInputDialog.getText(self, self.tr("Renommer le groupe"),
                                        self.tr("Nouveau nom :"), text=group_name(path))
        name = name.strip() if ok else ""
        if not name or name == group_name(path):
            return
        if "/" in name:
            QMessageBox.warning(self, self.tr("Erreur"),
                                self.tr("Le nom d'un groupe ne peut pas contenir « / »."))
            return
        new_path = group_join(group_parent(path), name)
        if find_group(self.app_config, new_path):
            if QMessageBox.question(
                self, self.tr("Renommer le groupe"),
                self.tr("Le groupe « {} » existe déjà. Fusionner les deux groupes ?").format(new_path),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
        rename_group(self.app_config, path, new_path)
        self._rebuild_views()

    def _delete_group(self, path: str):
        parent = group_parent(path)
        where = parent.replace("/", " › ") if parent else self.tr("(Racine)")
        if QMessageBox.question(
            self, self.tr("Confirmer"),
            self.tr("Supprimer le groupe « {} » ?\n"
                    "Ses applications et sous-groupes seront déplacés dans {}.").format(
                group_name(path), where),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            delete_group(self.app_config, path)
            self._rebuild_views()

    def _launch_group(self, path: str):
        errors: List[str] = []
        for cmd in list(self.app_config.commands):
            if is_in_group(cmd.group, path) and not self.tunnel_manager.is_running(cmd.name):
                self._launch_command(cmd, errors)
        if errors:
            QMessageBox.warning(self, self.tr("Lancer tout le groupe"), "\n".join(errors))

    def _kill_group(self, path: str):
        for cmd in self.app_config.commands:
            if is_in_group(cmd.group, path) and self.tunnel_manager.is_running(cmd.name):
                self.tunnel_manager.kill(cmd.name)

    def _set_all_collapsed(self, collapsed: bool):
        for g in self.app_config.groups:
            g.collapsed = collapsed
        self._rebuild_views()

    def _group_paths(self) -> List[str]:
        return [g.path for g in walk_groups(self.app_config)]

    # ── Status refresh ────────────────────────────────────────────────────

    def _update_status_bar(self):
        n_cmds    = len(self.app_config.commands)
        n_running = sum(1 for c in self.app_config.commands
                        if self.tunnel_manager.is_running(c.name))
        self._sb_cmds.setText(self.tr("  Commandes : {}  ").format(n_cmds))
        self._sb_running.setText(self.tr("  Actives : {} / {}  ").format(n_running, n_cmds))
        lw_status = self.tr("Journal ouvert") if self._log_window.isVisible() else ""
        self._sb_log.setText(f"  {lw_status}" if lw_status else "")

    def _refresh_status(self):
        self._update_status_bar()
        self._update_dirty_ui()
        self._save_settings()
        self._active_view().refresh_status()

    def _on_session_ended(self, command_name: str):
        self._refresh_status()

    # ── Command actions ───────────────────────────────────────────────────

    def _find_cmd(self, name: str) -> Optional[CommandEntry]:
        return next((c for c in self.app_config.commands if c.name == name), None)

    def _launch_by_name(self, name: str):
        cmd = self._find_cmd(name)
        if cmd:
            self._launch_command(cmd)

    def _edit_by_name(self, name: str):
        cmd = self._find_cmd(name)
        if cmd:
            self._edit_command(cmd)

    def _launch_command(self, cmd: CommandEntry, errors: Optional[List[str]] = None):
        """Lance la commande. Si `errors` est fourni, les erreurs y sont ajoutées
        au lieu d'être affichées (lancement de groupe)."""
        def fail(title: str, msg: str, critical: bool = True):
            if errors is not None:
                errors.append(f"{cmd.name} : {msg}")
            elif critical:
                QMessageBox.critical(self, title, msg)
            else:
                QMessageBox.warning(self, title, msg)

        # proxy vide = lancement direct, sans tunnel
        proxy = next((p for p in self.app_config.proxies if p.name == cmd.proxy), None)
        if cmd.proxy and not proxy:
            fail(self.tr("Proxy manquant"),
                 self.tr("Le profil proxy « {} » est introuvable.\n"
                         "Veuillez configurer un proxy valide pour cette commande."
                         ).format(cmd.proxy or self.tr("(aucun)")), critical=False)
            return
        try:
            self.tunnel_manager.launch(cmd, proxy)
        except PortRangeExhaustedError as e:
            fail(self.tr("Plage de ports épuisée"), str(e))
        except OSError as e:
            fail(self.tr("Erreur tunnel"), str(e))
        except RuntimeError as e:
            fail(self.tr("Erreur"), str(e))
        self._refresh_status()

    def _add_command(self, group: Optional[str] = None):
        existing_names = [c.name for c in self.app_config.commands]
        dlg = CommandDialog(
            self,
            proxies=self.app_config.proxies,
            global_vars=self.settings.variables,
            existing_names=existing_names,
            groups=self._group_paths(),
            default_group=group if group is not None else self._active_view().current_group(),
        )
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        self._apply_command_dialog_extras(dlg)
        if accepted and dlg.result_command:
            cmd = dlg.result_command
            cmd.order = len(self.app_config.commands)
            self.app_config.commands.append(cmd)
            ensure_groups(self.app_config)
            self._rebuild_views()

    def _edit_command(self, cmd: CommandEntry):
        existing_names = [c.name for c in self.app_config.commands if c.name != cmd.name]
        dlg = CommandDialog(
            self,
            initial=cmd,
            proxies=self.app_config.proxies,
            global_vars=self.settings.variables,
            existing_names=existing_names,
            groups=self._group_paths(),
        )
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        self._apply_command_dialog_extras(dlg)
        if accepted and dlg.result_command:
            new_cmd = dlg.result_command
            new_cmd.order = cmd.order
            idx = next((i for i, c in enumerate(self.app_config.commands) if c.name == cmd.name), None)
            if idx is not None:
                self.app_config.commands[idx] = new_cmd
            if cmd.name != new_cmd.name:
                self.tunnel_manager.rename_session(cmd.name, new_cmd.name)
            ensure_groups(self.app_config)
            self._rebuild_views()

    def _apply_command_dialog_extras(self, dlg: CommandDialog):
        """Conserve les proxies / variables créés depuis le dialogue de commande,
        même si la commande elle-même a été annulée."""
        if dlg.proxies_changed:
            self.app_config.proxies = list(dlg.proxies)
            self._rebuild_views()
        if dlg.variables_changed:
            self.settings.variables = dict(dlg.global_vars)
            self.tunnel_manager.global_vars = self.settings.variables
            self._save_settings()
            self._rebuild_views()

    def _change_icon(self, cmd: CommandEntry):
        dlg = IconPickerDialog(self, cmd.icon, cmd.command, self.settings.variables, cmd.console)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._set_icon(cmd, dlg.result_b64)

    def _set_icon(self, cmd: CommandEntry, b64: str):
        cmd.icon = b64
        self._rebuild_views()

    def _duplicate_command(self, cmd: CommandEntry):
        new_cmd = copy.deepcopy(cmd)
        base = cmd.name
        existing = {c.name for c in self.app_config.commands}
        new_name = self.tr("{} (copie)").format(base)
        i = 2
        while new_name in existing:
            new_name = self.tr("{} (copie {})").format(base, i)
            i += 1
        new_cmd.name = new_name
        idx = self.app_config.commands.index(cmd) if cmd in self.app_config.commands \
            else len(self.app_config.commands) - 1
        self.app_config.commands.insert(idx + 1, new_cmd)
        _renumber(self.app_config.commands)
        self._rebuild_views()

    def _delete_command(self, cmd: CommandEntry):
        if self.tunnel_manager.is_running(cmd.name):
            self.tunnel_manager.kill(cmd.name)
        if QMessageBox.question(
            self, self.tr("Confirmer"),
            self.tr("Supprimer « {} » ?").format(cmd.name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.app_config.commands = [c for c in self.app_config.commands if c.name != cmd.name]
            _renumber(self.app_config.commands)
            self._rebuild_views()

    def _stop_all(self):
        self.tunnel_manager.stop_all()
        self._rebuild_views()

    # ── Proxy manager ─────────────────────────────────────────────────────

    def _open_proxy_manager(self):
        commands_by_proxy: dict = {}
        for c in self.app_config.commands:
            if c.proxy:
                commands_by_proxy.setdefault(c.proxy, []).append(c.name)
        dlg = ProxyManagerDialog(self, self.app_config.proxies, commands_by_proxy)
        dlg.exec()
        self.app_config.proxies = dlg.get_proxies()
        renames = dlg.get_renames()
        if renames:
            for cmd in self.app_config.commands:
                if cmd.proxy in renames:
                    cmd.proxy = renames[cmd.proxy]
        self._rebuild_views()

    # ── Settings & variables ──────────────────────────────────────────────

    def _open_variables(self):
        dlg = VariablesDialog(self, self.settings.variables)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.settings.variables = dlg.get_result()
            self.tunnel_manager.global_vars = self.settings.variables
            self.tunnel_manager.global_env = self.settings.env
            self._save_settings()

    def _open_settings(self):
        dlg = SettingsDialog(self, self.settings, self.app_config.port_range)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_range = dlg.get_port_range()
            self.app_config.port_range = new_range
            self.tunnel_manager.set_port_range(*new_range)
            self.tunnel_manager.global_env = self.settings.env
            self._reconfigure_file_logger()
            self._save_settings()
            # disposition / taille des icônes potentiellement modifiées
            self._dirty_views.add(self.icon_view)
            self._apply_view_mode()

    def _reconfigure_file_logger(self):
        for h in list(self._file_logger.handlers):
            h.close()
            self._file_logger.removeHandler(h)
        level = getattr(logging, self.settings.log_file_level, logging.INFO)
        self._file_logger.setLevel(level)
        if not self.settings.log_file_enabled:
            return
        try:
            fh = logging.handlers.RotatingFileHandler(
                self.settings.log_file_path,
                maxBytes=self.settings.log_file_max_mb * 1024 * 1024,
                backupCount=self.settings.log_file_backup_count,
                encoding="utf-8",
            )
            fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            self._file_logger.addHandler(fh)
        except Exception as e:
            self._log(f"Impossible d'ouvrir le fichier de log : {e}", level="ERROR")

    # ── Export / Import ───────────────────────────────────────────────────

    def _export_config(self):
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr("Exporter les configurations"), "configs_export.json",
            self.tr("JSON (*.json)")
        )
        if not path:
            return
        try:
            save_config(self.app_config, path)
            self._log(f"Exporté vers {path}")
        except Exception as e:
            QMessageBox.critical(self, self.tr("Erreur"), str(e))

    def _import_config(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr("Importer des configurations"), "", self.tr("JSON (*.json)")
        )
        if not path:
            return
        try:
            import_cfg = load_config(path)
        except Exception as e:
            QMessageBox.critical(self, self.tr("Erreur"), str(e))
            return

        if not import_cfg.proxies and not import_cfg.commands:
            QMessageBox.information(self, self.tr("Importer"),
                                    self.tr("Aucune donnée trouvée dans le fichier."))
            return

        existing_proxies = {p.name: p for p in self.app_config.proxies}
        existing_cmds    = {c.name: c for c in self.app_config.commands}

        dlg = ImportDialog(self, existing_proxies, existing_cmds,
                           import_cfg.proxies, import_cfg.commands)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        proxy_results, cmd_results = dlg.get_result()

        for proxy, action in proxy_results:
            if action == "add":
                self.app_config.proxies.append(proxy)
            elif action == "overwrite":
                idx = next((i for i, p in enumerate(self.app_config.proxies)
                            if p.name == proxy.name), None)
                if idx is not None:
                    self.app_config.proxies[idx] = proxy
                else:
                    self.app_config.proxies.append(proxy)

        added = overwritten = 0
        for cmd, action in cmd_results:
            if action == "add":
                cmd.order = len(self.app_config.commands)
                self.app_config.commands.append(cmd)
                added += 1
            elif action == "overwrite":
                was_running = self.tunnel_manager.is_running(cmd.name)
                if was_running:
                    self.tunnel_manager.kill(cmd.name)
                idx = next((i for i, c in enumerate(self.app_config.commands)
                            if c.name == cmd.name), None)
                if idx is not None:
                    cmd.order = self.app_config.commands[idx].order
                    self.app_config.commands[idx] = cmd
                else:
                    cmd.order = len(self.app_config.commands)
                    self.app_config.commands.append(cmd)
                overwritten += 1

        # Groupes des commandes importées : reprendre ordre et état replié du fichier
        used = {a for cmd, action in cmd_results if action in ("add", "overwrite")
                for a in group_ancestors(cmd.group)}
        for g in import_cfg.groups:
            if g.path in used and find_group(self.app_config, g.path) is None:
                self.app_config.groups.append(GroupEntry(g.path, g.order, g.collapsed))
        ensure_groups(self.app_config)
        self._rebuild_views()
        self._log(f"Import terminé — {added} ajouté(s), {overwritten} écrasé(s)")

    # ── Logging ───────────────────────────────────────────────────────────

    def _log_from_manager(self, level: str, message: str):
        ts = time.strftime("%H:%M:%S")
        text = f"{ts} {message}"
        self.log_q.put((level, text))
        getattr(self._file_logger, level.lower(), self._file_logger.info)(message)

    def _log(self, *parts, level="INFO"):
        ts = time.strftime("%H:%M:%S")
        text = f"{ts} " + " ".join(map(str, parts))
        self.log_q.put((level, text))
        getattr(self._file_logger, level.lower(), self._file_logger.info)(" ".join(map(str, parts)))

    def _poll_log_queue(self):
        try:
            while True:
                item = self.log_q.get_nowait()
                level, msg = item if isinstance(item, tuple) else ("INFO", item)
                self._log_window.append_entry(level, msg)
        except queue.Empty:
            pass

    def _open_log_window(self):
        self._log_window.show()
        self._log_window.raise_()
        self._log_window.activateWindow()

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def _load_default_config(self):
        self.tunnel_manager.global_vars = self.settings.variables
        self.tunnel_manager.global_env = self.settings.env
        try:
            self.app_config = load_config(self.CONFIG_FILE, strict=True)
            self._log(f"Configurations chargées depuis {self.CONFIG_FILE}")
        except ConfigLoadError as e:
            self.app_config = AppConfig()
            self._config_load_error = str(e)
            self._log(f"Erreur chargement config: {e}", level="ERROR")
        self.tunnel_manager.set_port_range(*self.app_config.port_range)
        self._apply_collapsed_from_settings()
        self._mark_config_saved()
        self.view_stack.setCurrentWidget(self._active_view())
        self._rebuild_views()
        if self._config_load_error or self._settings_load_error:
            QTimer.singleShot(0, self._warn_load_errors)

    def _warn_load_errors(self):
        msgs = []
        if self._config_load_error:
            msgs.append(self.tr("Le fichier {} n'a pas pu être lu :\n{}\n\n"
                                "L'application démarre avec une configuration vide. "
                                "Le fichier ne sera pas écrasé sans votre confirmation.")
                        .format(self.CONFIG_FILE, self._config_load_error))
        if self._settings_load_error:
            msgs.append(self.tr("Le fichier {} n'a pas pu être lu :\n{}\n\n"
                                "Les réglages par défaut sont utilisés et le fichier "
                                "ne sera pas modifié pendant cette session.")
                        .format(self.SETTINGS_FILE, self._settings_load_error))
        QMessageBox.warning(self, self.tr("Fichier de configuration illisible"), "\n\n".join(msgs))

    # ── Enregistrement de la configuration ───────────────────────────────

    def _config_dump(self) -> str:
        return json.dumps(config_to_dict(self.app_config), sort_keys=True, ensure_ascii=False)

    def _config_file_stat(self):
        try:
            st = os.stat(self.CONFIG_FILE)
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def _mark_config_saved(self):
        self._config_snapshot = self._config_dump()
        self._config_stat = self._config_file_stat()
        self._update_dirty_ui()

    def is_config_dirty(self) -> bool:
        return self._config_snapshot is not None and self._config_dump() != self._config_snapshot

    def _update_dirty_ui(self):
        dirty = self.is_config_dirty()
        title = self._base_title + ("  *" if dirty else "")
        if self.windowTitle() != title:
            self.setWindowTitle(title)
        text = self.tr("  ● Modifications non enregistrées  ") if dirty else ""
        if self._sb_dirty.text() != text:
            self._sb_dirty.setText(text)
        if self._btn_save.isEnabled() != dirty:
            self._btn_save.setEnabled(dirty)

    def _save_config_now(self) -> bool:
        """Enregistre configs.json (copie de l'ancienne version en .bak).
        Retourne False si l'enregistrement est annulé ou a échoué."""
        exists = os.path.exists(self.CONFIG_FILE)
        if exists and self._config_load_error:
            if QMessageBox.question(
                self, self.tr("Enregistrer"),
                self.tr("Le fichier {} n'avait pas pu être lu au démarrage.\n"
                        "L'écraser avec la configuration actuelle ?\n"
                        "(une copie sera conservée dans {}.bak)").format(self.CONFIG_FILE, self.CONFIG_FILE),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return False
        elif exists and self._config_stat is not None and self._config_file_stat() != self._config_stat:
            if QMessageBox.question(
                self, self.tr("Enregistrer"),
                self.tr("Le fichier {} a été modifié en dehors de l'application "
                        "depuis son chargement.\nL'écraser quand même ?\n"
                        "(une copie sera conservée dans {}.bak)").format(self.CONFIG_FILE, self.CONFIG_FILE),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return False
        try:
            save_config(self.app_config, self.CONFIG_FILE, backup=True)
        except Exception as e:
            QMessageBox.critical(self, self.tr("Erreur"),
                                 self.tr("Impossible d'enregistrer {} :\n{}").format(self.CONFIG_FILE, e))
            self._log(f"Erreur d'enregistrement de {self.CONFIG_FILE} : {e}", level="ERROR")
            return False
        self._config_load_error = None
        self._mark_config_saved()
        self._log(f"Configuration enregistrée dans {self.CONFIG_FILE}")
        return True

    def _reload_config(self):
        if self.is_config_dirty() and QMessageBox.question(
            self, self.tr("Recharger"),
            self.tr("Abandonner les modifications non enregistrées et recharger {} ?").format(self.CONFIG_FILE),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            cfg = load_config(self.CONFIG_FILE, strict=True)
        except ConfigLoadError as e:
            QMessageBox.warning(self, self.tr("Recharger"),
                                self.tr("Le fichier {} n'a pas pu être lu :\n{}\n\n"
                                        "La configuration actuelle est conservée.").format(self.CONFIG_FILE, e))
            return
        self.app_config = cfg
        self._config_load_error = None
        self.tunnel_manager.set_port_range(*cfg.port_range)
        self._apply_collapsed_from_settings()
        self._mark_config_saved()
        self._rebuild_views()
        self._log(f"Configuration rechargée depuis {self.CONFIG_FILE}")

    # ── Réglages (settings.json) : enregistrés automatiquement s'ils changent

    def _settings_dump(self) -> str:
        return json.dumps(self.settings.to_dict(), sort_keys=True, ensure_ascii=False)

    def _apply_collapsed_from_settings(self):
        if self.settings.collapsed_groups is None:
            # Migration v0.5.x : l'état replié était stocké dans configs.json
            self.settings.collapsed_groups = sorted(g.path for g in self.app_config.groups if g.collapsed)
        collapsed = set(self.settings.collapsed_groups)
        for g in self.app_config.groups:
            g.collapsed = g.path in collapsed

    def _save_settings(self):
        """Écrit settings.json seulement s'il a changé (et s'il était lisible)."""
        self.settings.collapsed_groups = sorted(g.path for g in self.app_config.groups if g.collapsed)
        if self._settings_load_error:
            return
        dump = self._settings_dump()
        if dump != self._settings_snapshot:
            save_settings(self.settings, self.SETTINGS_FILE)
            self._settings_snapshot = dump

    def closeEvent(self, event):
        if self.is_config_dirty():
            box = QMessageBox(QMessageBox.Icon.Question, self.tr("Modifications non enregistrées"),
                              self.tr("La configuration a été modifiée.\n"
                                      "Enregistrer les modifications dans {} ?").format(self.CONFIG_FILE),
                              QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                              QMessageBox.StandardButton.Cancel, self)
            box.button(QMessageBox.StandardButton.Save).setText(self.tr("Enregistrer"))
            box.button(QMessageBox.StandardButton.Discard).setText(self.tr("Ne pas enregistrer"))
            box.button(QMessageBox.StandardButton.Cancel).setText(self.tr("Annuler"))
            box.setDefaultButton(QMessageBox.StandardButton.Save)
            box.setEscapeButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            answer = box.standardButton(box.clickedButton())
            if answer not in (QMessageBox.StandardButton.Save, QMessageBox.StandardButton.Discard):
                event.ignore()
                return
            if answer == QMessageBox.StandardButton.Save and not self._save_config_now():
                event.ignore()
                return
        self.tunnel_manager.stop_all()
        self._save_settings()
        event.accept()


def _renumber(commands):
    for i, cmd in enumerate(commands):
        cmd.order = i
