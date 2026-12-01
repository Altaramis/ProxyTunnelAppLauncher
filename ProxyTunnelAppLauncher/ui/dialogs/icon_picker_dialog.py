# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import sys
from typing import List, Optional

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QListView, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from ...icon_utils import (
    auto_icon, default_icon, executable_from_command, icon_from_b64,
    load_icons_from_file, pixmap_to_b64,
)

_WIN_LIBRARIES = ("shell32.dll", "imageres.dll", "ddores.dll", "moricons.dll")


class IconPickerDialog(QDialog):
    """Choisir l'icône d'une application depuis un exe/dll/ico/image.

    Après acceptation, `result_b64` contient le PNG base64 ("" = icône automatique)."""

    def __init__(self, parent=None, current_b64: str = "", command: str = "",
                 global_vars: Optional[dict] = None, console: bool = False):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Choisir une icône"))
        self.setMinimumSize(560, 460)
        self.setModal(True)
        self.result_b64: str = current_b64
        self._command = command
        self._global_vars = global_vars or {}
        self._console = console
        self._pixmaps: List[QPixmap] = []

        layout = QVBoxLayout(self)

        # ── Source ─────────────────────────────────────────────────────────
        src_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(self.tr("Fichier exe, dll, icl, ico ou image…"))
        self.path_edit.returnPressed.connect(lambda: self._load(self.path_edit.text().strip()))
        browse = QPushButton(self.tr("Parcourir…"))
        browse.clicked.connect(self._browse)
        src_row.addWidget(self.path_edit, 1)
        src_row.addWidget(browse)
        layout.addLayout(src_row)

        quick_row = QHBoxLayout()
        self._exe = executable_from_command(command, self._global_vars)
        from_exe = QPushButton(self.tr("Depuis l'exécutable de la commande"))
        from_exe.setEnabled(bool(self._exe))
        if self._exe:
            from_exe.setToolTip(self._exe)
        from_exe.clicked.connect(lambda: self._load(self._exe))
        quick_row.addWidget(from_exe)
        if sys.platform == "win32":
            sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
            for lib in _WIN_LIBRARIES:
                p = os.path.join(sysdir, lib)
                if os.path.isfile(p):
                    b = QPushButton(lib)
                    b.setToolTip(self.tr("Bibliothèque d'icônes Windows"))
                    b.clicked.connect(lambda _, path=p: self._load(path))
                    quick_row.addWidget(b)
        quick_row.addStretch()
        layout.addLayout(quick_row)

        # ── Grille ─────────────────────────────────────────────────────────
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setIconSize(QSize(48, 48))
        self.grid.setGridSize(QSize(64, 64))
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.currentRowChanged.connect(self._on_selected)
        self.grid.itemDoubleClicked.connect(lambda *_: self._accept_selected())
        layout.addWidget(self.grid, 1)

        self.info_lbl = QLabel()
        self.info_lbl.setStyleSheet("color:gray;font-style:italic;")
        layout.addWidget(self.info_lbl)

        # ── Aperçu + boutons ───────────────────────────────────────────────
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel(self.tr("Aperçu :")))
        self.preview = QLabel()
        self.preview.setFixedSize(52, 52)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bottom.addWidget(self.preview)
        auto_btn = QPushButton(self.tr("Icône automatique"))
        auto_btn.setToolTip(self.tr("Icône de l'exécutable de la commande, ou icône par défaut"))
        auto_btn.clicked.connect(self._use_auto)
        bottom.addWidget(auto_btn)
        bottom.addStretch()
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._accept_selected)
        btns.rejected.connect(self.reject)
        bottom.addWidget(btns)
        layout.addLayout(bottom)

        self._set_preview(icon_from_b64(current_b64) or self._auto_preview())
        if self._exe:
            self._load(self._exe)

    # ── Helpers ───────────────────────────────────────────────────────────

    def _auto_preview(self) -> QIcon:
        return auto_icon(self._command, self._global_vars) or default_icon(self._console)

    def _set_preview(self, icon: QIcon):
        self.preview.setPixmap(icon.pixmap(48, 48))

    def _browse(self):
        start = os.path.dirname(self.path_edit.text()) or (os.path.dirname(self._exe) if self._exe else "")
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr("Choisir un fichier d'icônes"), start,
            self.tr("Icônes et exécutables (*.exe *.dll *.icl *.cpl *.ico *.png *.svg *.jpg *.jpeg *.bmp *.gif);;"
                    "Tous les fichiers (*)")
        )
        if path:
            self._load(path)

    def _load(self, path: Optional[str]):
        if not path:
            return
        self.path_edit.setText(path)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._pixmaps = load_icons_from_file(path)
        finally:
            QApplication.restoreOverrideCursor()
        self.grid.clear()
        for i, pix in enumerate(self._pixmaps):
            item = QListWidgetItem(QIcon(pix), "")
            item.setToolTip(f"#{i}  {pix.width()}×{pix.height()}")
            self.grid.addItem(item)
        if self._pixmaps:
            self.info_lbl.setText(self.tr("{} icône(s) trouvée(s)").format(len(self._pixmaps)))
            self.grid.setCurrentRow(0)
        else:
            self.info_lbl.setText(self.tr("Aucune icône trouvée dans ce fichier."))

    def _on_selected(self, row: int):
        if 0 <= row < len(self._pixmaps):
            self._set_preview(QIcon(self._pixmaps[row]))

    def _use_auto(self):
        self.result_b64 = ""
        self.accept()

    def _accept_selected(self):
        row = self.grid.currentRow()
        if 0 <= row < len(self._pixmaps):
            self.result_b64 = pixmap_to_b64(self._pixmaps[row])
        self.accept()
