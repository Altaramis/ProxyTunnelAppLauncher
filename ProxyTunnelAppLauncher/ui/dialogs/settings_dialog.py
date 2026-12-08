# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QVBoxLayout,
)

from ...models import AppSettings, format_env_text, parse_env_text


class SettingsDialog(QDialog):
    def __init__(self, parent, settings: AppSettings, port_range: tuple):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Paramètres"))
        self.setMinimumWidth(460)
        self.setModal(True)
        self._settings = settings
        self._port_range = list(port_range)

        layout = QVBoxLayout(self)

        # ── Affichage ──────────────────────────────────────────────────────
        grp_view = QGroupBox(self.tr("Affichage"))
        form_view = QFormLayout(grp_view)

        self.view_combo = QComboBox()
        self.view_combo.addItem(self.tr("Liste"), "list")
        self.view_combo.addItem(self.tr("Icônes"), "icons")
        self.view_combo.addItem(self.tr("Explorateur"), "explorer")
        self.view_combo.setCurrentIndex(max(0, self.view_combo.findData(settings.view_mode)))
        form_view.addRow(self.tr("Vue"), self.view_combo)

        self.layout_combo = QComboBox()
        self.layout_combo.addItem(self.tr("Sections repliables"), "sections")
        self.layout_combo.addItem(self.tr("Onglets"), "tabs")
        self.layout_combo.addItem(self.tr("Panneau latéral"), "sidebar")
        self.layout_combo.setCurrentIndex(max(0, self.layout_combo.findData(settings.icon_layout)))
        form_view.addRow(self.tr("Groupes en vue icônes"), self.layout_combo)

        self.icon_size_combo = QComboBox()
        for size in (32, 48, 64, 96):
            self.icon_size_combo.addItem(self.tr("{} px").format(size), size)
        self.icon_size_combo.setCurrentIndex(max(0, self.icon_size_combo.findData(settings.icon_size)))
        form_view.addRow(self.tr("Taille des icônes"), self.icon_size_combo)

        layout.addWidget(grp_view)

        # ── Journal fichier ────────────────────────────────────────────────
        grp_log = QGroupBox(self.tr("Journal fichier (log)"))
        form_log = QFormLayout(grp_log)

        self.enabled_chk = QCheckBox(self.tr("Activer le journal fichier"))
        self.enabled_chk.setChecked(settings.log_file_enabled)
        self.enabled_chk.toggled.connect(self._update_enabled)
        form_log.addRow("", self.enabled_chk)

        path_row = _hrow()
        self.path_edit = QLineEdit(settings.log_file_path)
        browse_btn = QPushButton("…")
        browse_btn.setFixedWidth(32)
        browse_btn.clicked.connect(self._browse_log_file)
        path_row.layout().addWidget(self.path_edit)
        path_row.layout().addWidget(browse_btn)
        form_log.addRow(self.tr("Fichier"), path_row)

        self.max_mb_spin = QSpinBox()
        self.max_mb_spin.setRange(1, 500)
        self.max_mb_spin.setSuffix(self.tr(" Mo"))
        self.max_mb_spin.setValue(settings.log_file_max_mb)
        form_log.addRow(self.tr("Taille max"), self.max_mb_spin)

        self.backup_spin = QSpinBox()
        self.backup_spin.setRange(0, 20)
        self.backup_spin.setSuffix(self.tr(" fichier(s) de rotation"))
        self.backup_spin.setValue(settings.log_file_backup_count)
        form_log.addRow(self.tr("Rotation"), self.backup_spin)

        self.debug_chk = QCheckBox(self.tr("Mode DEBUG (journal très détaillé)"))
        self.debug_chk.setChecked(settings.log_file_level == "DEBUG")
        form_log.addRow(self.tr("Niveau"), self.debug_chk)

        layout.addWidget(grp_log)

        # ── Plage de ports locaux ──────────────────────────────────────────
        grp_ports = QGroupBox(self.tr("Plage de ports locaux"))
        form_ports = QFormLayout(grp_ports)

        self.port_min_spin = QSpinBox()
        self.port_min_spin.setRange(1024, 65534)
        self.port_min_spin.setValue(port_range[0])
        form_ports.addRow(self.tr("Port min"), self.port_min_spin)

        self.port_max_spin = QSpinBox()
        self.port_max_spin.setRange(1025, 65535)
        self.port_max_spin.setValue(port_range[1])
        form_ports.addRow(self.tr("Port max"), self.port_max_spin)

        info = QLabel(self.tr("Utilisée pour allouer automatiquement un port local à chaque tunnel."))
        info.setStyleSheet("color:gray;font-style:italic;")
        form_ports.addRow("", info)

        layout.addWidget(grp_ports)

        # ── Environnement global ───────────────────────────────────────────
        grp_env = QGroupBox(self.tr("Environnement global"))
        form_env = QFormLayout(grp_env)
        self.env_edit = QPlainTextEdit(format_env_text(settings.env))
        self.env_edit.setPlaceholderText(self.tr("CLE=valeur (une par ligne)\nex : DISPLAY={localhost}:0.0"))
        self.env_edit.setFixedHeight(70)
        form_env.addRow(self.env_edit)
        env_info = QLabel(self.tr("Variables d'environnement appliquées à toutes les commandes "
                                  "(l'environnement de la commande a priorité)."))
        env_info.setStyleSheet("color:gray;font-style:italic;")
        env_info.setWordWrap(True)
        form_env.addRow(env_info)
        layout.addWidget(grp_env)

        # ── Langue / Language ──────────────────────────────────────────────
        grp_lang = QGroupBox(self.tr("Langue / Language"))
        form_lang = QFormLayout(grp_lang)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Français (défaut)", "fr_FR")
        self.lang_combo.addItem("English", "en_US")
        idx = self.lang_combo.findData(settings.language)
        if idx >= 0:
            self.lang_combo.setCurrentIndex(idx)
        form_lang.addRow(self.tr("Langue"), self.lang_combo)

        restart_lbl = QLabel(
            self.tr("⚠ Redémarrer l'application pour appliquer / Restart the app to apply")
        )
        restart_lbl.setStyleSheet("color:gray;font-style:italic;")
        restart_lbl.setWordWrap(True)
        form_lang.addRow("", restart_lbl)

        layout.addWidget(grp_lang)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        self._update_enabled(self.enabled_chk.isChecked())

    def _update_enabled(self, enabled: bool):
        for w in (self.path_edit, self.max_mb_spin, self.backup_spin, self.debug_chk):
            w.setEnabled(enabled)

    def _browse_log_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr("Choisir le fichier de log"), self.path_edit.text(),
            self.tr("Fichiers log (*.log);;Tous les fichiers (*)")
        )
        if path:
            self.path_edit.setText(path)

    def _on_accept(self):
        try:
            env = parse_env_text(self.env_edit.toPlainText())
        except ValueError as e:
            QMessageBox.warning(self, self.tr("Erreur"), self.tr("Ligne d'environnement invalide (attendu CLE=valeur) : {}").format(e))
            return
        pmin = self.port_min_spin.value()
        pmax = self.port_max_spin.value()
        if pmin >= pmax:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, self.tr("Erreur"),
                                self.tr("Le port min doit être inférieur au port max."))
            return
        if pmax - pmin < 100:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, self.tr("Avertissement"),
                                self.tr("La plage de ports est très réduite (< 100 ports). "
                                        "Certaines commandes simultanées pourraient échouer."))
        self._settings.log_file_enabled      = self.enabled_chk.isChecked()
        self._settings.log_file_path         = self.path_edit.text().strip() or "ProxyTunnelAppLauncher.log"
        self._settings.log_file_max_mb       = self.max_mb_spin.value()
        self._settings.log_file_backup_count = self.backup_spin.value()
        self._settings.log_file_level        = "DEBUG" if self.debug_chk.isChecked() else "INFO"
        self._settings.env                   = env
        self._settings.language              = self.lang_combo.currentData()
        self._settings.view_mode             = self.view_combo.currentData()
        self._settings.icon_layout           = self.layout_combo.currentData()
        self._settings.icon_size             = self.icon_size_combo.currentData()
        self._port_range = [pmin, pmax]
        self.accept()

    def get_port_range(self) -> tuple:
        return (self._port_range[0], self._port_range[1])


def _hrow():
    from PyQt6.QtWidgets import QWidget
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    return w
