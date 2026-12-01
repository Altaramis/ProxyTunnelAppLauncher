# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
from typing import List, Optional

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget,
)

from ...models import (
    CommandEntry, ProxyProfile, format_env_text, normalize_group_path,
    parse_env_text, resolve_text,
)


class CommandDialog(QDialog):
    """Créer ou modifier une commande avec tunnel SOCKS5 automatique."""

    def __init__(self, parent=None, initial: Optional[CommandEntry] = None,
                 proxies: Optional[List[ProxyProfile]] = None,
                 global_vars: Optional[dict] = None,
                 existing_names: Optional[List[str]] = None,
                 groups: Optional[List[str]] = None,
                 default_group: str = ""):
        super().__init__(parent)
        self.result_command: Optional[CommandEntry] = None
        self._icon_b64: str = initial.icon if initial else ""
        # Copies : proxies / variables créés depuis ce dialogue, relus par l'appelant
        # (proxies, global_vars) même si la commande est annulée.
        self.proxies: List[ProxyProfile] = list(proxies or [])
        self.global_vars: dict = dict(global_vars or {})
        self.proxies_changed = False
        self.variables_changed = False
        self._proxies = self.proxies
        self._global_vars = self.global_vars
        self._existing_names = existing_names or []
        self._initial_name = initial.name if initial else None
        c = initial

        self.setWindowTitle(
            self.tr("Nouvelle commande") if not c
            else self.tr("Modifier — {}").format(c.name)
        )
        self.setMinimumWidth(520)
        self.setModal(True)

        layout = QVBoxLayout(self)

        # ── Identification ─────────────────────────────────────────────────
        grp_id = QGroupBox(self.tr("Identification"))
        form_id = QFormLayout(grp_id)
        self.name_edit = QLineEdit(c.name if c else "")
        form_id.addRow(self.tr("Nom (label)"), self.name_edit)

        self.group_combo = QComboBox()
        self.group_combo.setEditable(True)
        self.group_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.group_combo.addItem("")
        for g in groups or []:
            self.group_combo.addItem(g)
        self.group_combo.setCurrentText(c.group if c else default_group)
        self.group_combo.lineEdit().setPlaceholderText(self.tr("(aucun groupe)"))
        self.group_combo.setToolTip(self.tr(
            "Groupe de l'application. Saisir un nouveau nom pour le créer,\n"
            "« / » pour un sous-groupe (ex : Clients/ACME)."
        ))
        form_id.addRow(self.tr("Groupe"), self.group_combo)

        icon_row = QWidget()
        icon_lay = QHBoxLayout(icon_row)
        icon_lay.setContentsMargins(0, 0, 0, 0)
        icon_lay.setSpacing(6)
        self.icon_preview = QLabel()
        self.icon_preview.setFixedSize(36, 36)
        icon_lay.addWidget(self.icon_preview)
        icon_choose = QPushButton(self.tr("Choisir…"))
        icon_choose.clicked.connect(self._choose_icon)
        icon_lay.addWidget(icon_choose)
        icon_auto = QPushButton(self.tr("Automatique"))
        icon_auto.setToolTip(self.tr("Icône de l'exécutable de la commande, ou icône par défaut"))
        icon_auto.clicked.connect(self._auto_icon)
        icon_lay.addWidget(icon_auto)
        icon_lay.addStretch()
        form_id.addRow(self.tr("Icône"), icon_row)
        layout.addWidget(grp_id)

        # ── Connexion cible ────────────────────────────────────────────────
        grp_target = QGroupBox(self.tr("Connexion cible"))
        form_target = QFormLayout(grp_target)

        self.target_host_edit = QLineEdit(c.target_host if c else "192.168.0.1")
        self.target_host_edit.textChanged.connect(self._update_preview)
        form_target.addRow(self.tr("IP distante"), self.target_host_edit)

        self.target_port_spin = QSpinBox()
        self.target_port_spin.setRange(1, 65535)
        self.target_port_spin.setValue(c.target_port if c else 3389)
        self.target_port_spin.valueChanged.connect(self._update_preview)
        form_target.addRow(self.tr("Port distant"), self.target_port_spin)

        local_port_row = QWidget()
        local_port_lay = QHBoxLayout(local_port_row)
        local_port_lay.setContentsMargins(0, 0, 0, 0)
        local_port_lay.setSpacing(6)
        self.local_port_chk = QCheckBox(self.tr("Fixer le port local"))
        self.local_port_spin = QSpinBox()
        self.local_port_spin.setRange(1, 65535)
        self.local_port_spin.setValue(c.local_port if (c and c.local_port) else 1080)
        self.local_port_spin.setEnabled(bool(c and c.local_port))
        self.local_port_chk.setChecked(bool(c and c.local_port))
        self.local_port_chk.toggled.connect(self.local_port_spin.setEnabled)
        local_port_lay.addWidget(self.local_port_chk)
        local_port_lay.addWidget(self.local_port_spin)
        local_port_lay.addWidget(QLabel(self.tr("— dynamique si décoché")))
        local_port_lay.addStretch()
        form_target.addRow(self.tr("Port local"), local_port_row)

        self.proxy_combo = QComboBox()
        self.proxy_combo.addItem(self.tr("— Aucun proxy —"), "")
        for proxy in self._proxies:
            self.proxy_combo.addItem(proxy.name, proxy.name)
        if c and c.proxy:
            idx = self.proxy_combo.findData(c.proxy)
            if idx >= 0:
                self.proxy_combo.setCurrentIndex(idx)
            else:
                # proxy introuvable — item rouge
                self.proxy_combo.insertItem(1, self.tr("!! Proxy manquant: {}").format(c.proxy), c.proxy)
                self.proxy_combo.setCurrentIndex(1)
                self.proxy_combo.setItemData(1, "#e74c3c",
                                              Qt.ItemDataRole.ForegroundRole
                                              if hasattr(Qt, 'ItemDataRole') else 33)
        self.proxy_combo.currentIndexChanged.connect(self._on_proxy_changed)
        proxy_row = QWidget()
        proxy_lay = QHBoxLayout(proxy_row)
        proxy_lay.setContentsMargins(0, 0, 0, 0)
        proxy_lay.setSpacing(4)
        new_proxy_btn = QPushButton(self.tr("Nouveau…"))
        new_proxy_btn.setToolTip(self.tr("Créer un nouveau profil proxy SOCKS5"))
        new_proxy_btn.clicked.connect(self._new_proxy)
        proxy_lay.addWidget(self.proxy_combo, 1)
        proxy_lay.addWidget(new_proxy_btn)
        form_target.addRow(self.tr("Proxy SOCKS5"), proxy_row)

        self.direct_lbl = QLabel(self.tr(
            "Sans proxy : la commande est lancée directement, sans tunnel. "
            "{bind_ip} et {bind_port} valent alors l'IP et le port distants."
        ))
        self.direct_lbl.setStyleSheet("color:gray;font-style:italic;")
        self.direct_lbl.setWordWrap(True)
        form_target.addRow("", self.direct_lbl)

        layout.addWidget(grp_target)

        # ── Commande ───────────────────────────────────────────────────────
        grp_cmd = QGroupBox(self.tr("Commande"))
        form_cmd = QFormLayout(grp_cmd)

        exe_row = QWidget()
        exe_lay = QHBoxLayout(exe_row)
        exe_lay.setContentsMargins(0, 0, 0, 0)
        exe_lay.setSpacing(4)
        self.cmd_edit = QLineEdit(c.command if c else "")
        self.cmd_edit.setPlaceholderText(self.tr("ex : mstsc /v:{bind_ip}:{bind_port}"))
        self.cmd_edit.textChanged.connect(self._update_preview)
        browse_btn = QPushButton("…")
        browse_btn.setFixedWidth(32)
        browse_btn.setToolTip(self.tr("Parcourir…"))
        browse_btn.clicked.connect(self._browse_executable)
        exe_lay.addWidget(self.cmd_edit)
        exe_lay.addWidget(browse_btn)
        form_cmd.addRow(self.tr("Template"), exe_row)

        # Boutons d'insertion de variables
        var_row = QWidget()
        var_lay = QHBoxLayout(var_row)
        var_lay.setContentsMargins(0, 0, 0, 0)
        var_lay.setSpacing(4)
        var_lay.addWidget(QLabel(self.tr("Insérer :")))
        for var, tip in (("{bind_ip}", self.tr("IP locale du tunnel (127.0.0.1)")),
                         ("{bind_port}", self.tr("Port local alloué automatiquement"))):
            btn = QPushButton(var)
            btn.setToolTip(tip)
            btn.setFixedHeight(22)
            btn.setStyleSheet("font-family:monospace;padding:0 6px;background:#2980b9;color:white;border-radius:2px;")
            btn.clicked.connect(lambda _, v=var: self._insert_var(v))
            var_lay.addWidget(btn)
        # Boutons des variables globales, reconstruits après édition
        self._gvar_box = QWidget()
        self._gvar_lay = QHBoxLayout(self._gvar_box)
        self._gvar_lay.setContentsMargins(0, 0, 0, 0)
        self._gvar_lay.setSpacing(4)
        var_lay.addWidget(self._gvar_box)
        var_lay.addStretch()
        vars_btn = QPushButton(self.tr("Variables…"))
        vars_btn.setFixedHeight(22)
        vars_btn.setToolTip(self.tr("Gérer les variables globales"))
        vars_btn.clicked.connect(self._edit_variables)
        var_lay.addWidget(vars_btn)
        form_cmd.addRow("", var_row)
        self._rebuild_gvar_buttons()

        # Preview
        self.preview_edit = QLineEdit()
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setPlaceholderText(self.tr("Aperçu de la commande résolue…"))
        self.preview_edit.setStyleSheet("color:gray;")
        form_cmd.addRow(self.tr("Aperçu"), self.preview_edit)

        cwd_row = QWidget()
        cwd_lay = QHBoxLayout(cwd_row)
        cwd_lay.setContentsMargins(0, 0, 0, 0)
        cwd_lay.setSpacing(4)
        self.cwd_edit = QLineEdit(c.cwd if c else "")
        self.cwd_edit.setPlaceholderText(self.tr("Dossier du lanceur si vide"))
        cwd_btn = QPushButton("…")
        cwd_btn.setFixedWidth(32)
        cwd_btn.setToolTip(self.tr("Parcourir…"))
        cwd_btn.clicked.connect(self._browse_cwd)
        cwd_lay.addWidget(self.cwd_edit)
        cwd_lay.addWidget(cwd_btn)
        form_cmd.addRow(self.tr("Dossier de travail"), cwd_row)

        self.env_edit = QPlainTextEdit(format_env_text(c.env) if c else "")
        self.env_edit.setPlaceholderText(self.tr("CLE=valeur (une par ligne)\nex : DISPLAY={localhost}:0.0"))
        self.env_edit.setToolTip(self.tr(
            "Variables d'environnement de l'application, ajoutées à celles du lanceur\n"
            "et à l'environnement global. « CLE= » (vide) supprime la variable.\n"
            "Variables {bind_ip}, {bind_port} et globales utilisables."
        ))
        self.env_edit.setFixedHeight(70)
        form_cmd.addRow(self.tr("Environnement"), self.env_edit)

        self.console_chk = QCheckBox(self.tr("Ouvrir dans une fenêtre console (SSH, telnet…)"))
        self.console_chk.setChecked(c.console if c else False)
        form_cmd.addRow("", self.console_chk)

        self.keep_alive_chk = QCheckBox(self.tr("Maintenir le tunnel ouvert"))
        self.keep_alive_chk.setChecked(c.keep_alive if c else False)
        form_cmd.addRow("", self.keep_alive_chk)

        self.no_auto_cmd_chk = QCheckBox(self.tr("Démarrer le tunnel sans lancer la commande"))
        self.no_auto_cmd_chk.setChecked(bool(c and c.no_auto_cmd))
        self.no_auto_cmd_chk.setToolTip(self.tr(
            "Au premier Lancer, seul le tunnel démarre.\n"
            "Utiliser Relancer pour ouvrir l'application."
        ))
        self.no_auto_cmd_chk.toggled.connect(self._on_no_auto_cmd_toggled)
        form_cmd.addRow("", self.no_auto_cmd_chk)

        self.keep_app_on_kill_chk = QCheckBox(self.tr("Ne pas fermer l'application au Tuer"))
        self.keep_app_on_kill_chk.setChecked(bool(c and c.keep_app_on_kill))
        self.keep_app_on_kill_chk.setToolTip(self.tr(
            "Seul le tunnel est arrêté. L'application continue de tourner."
        ))
        form_cmd.addRow("", self.keep_app_on_kill_chk)

        if c and c.no_auto_cmd:
            self.keep_alive_chk.setChecked(True)
            self.keep_alive_chk.setEnabled(False)

        layout.addWidget(grp_cmd)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        self._on_proxy_changed()
        self.cmd_edit.textChanged.connect(self._update_icon_preview)
        self.console_chk.toggled.connect(self._update_icon_preview)
        self._update_icon_preview()

    # ── Icône ─────────────────────────────────────────────────────────────

    def _update_icon_preview(self, *_):
        from ...icon_utils import auto_icon, default_icon, icon_from_b64
        icon = (icon_from_b64(self._icon_b64)
                or auto_icon(self.cmd_edit.text(), self._global_vars)
                or default_icon(self.console_chk.isChecked()))
        self.icon_preview.setPixmap(icon.pixmap(32, 32))
        self.icon_preview.setToolTip(self.tr("Icône personnalisée") if self._icon_b64
                                     else self.tr("Icône automatique"))

    def _choose_icon(self):
        from .icon_picker_dialog import IconPickerDialog
        dlg = IconPickerDialog(self, self._icon_b64, self.cmd_edit.text(),
                               self._global_vars, self.console_chk.isChecked())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._icon_b64 = dlg.result_b64
            self._update_icon_preview()

    def _auto_icon(self):
        self._icon_b64 = ""
        self._update_icon_preview()

    def _is_direct(self) -> bool:
        return not self.proxy_combo.currentData()

    def _on_proxy_changed(self, *_):
        """Sans proxy : pas de tunnel, donc pas de port local ni d'options liées au tunnel."""
        direct = self._is_direct()
        if direct:
            self.no_auto_cmd_chk.setChecked(False)
            self.keep_app_on_kill_chk.setChecked(False)
        self.local_port_chk.setEnabled(not direct)
        self.local_port_spin.setEnabled(not direct and self.local_port_chk.isChecked())
        self.no_auto_cmd_chk.setEnabled(not direct)
        self.keep_app_on_kill_chk.setEnabled(not direct)
        self.direct_lbl.setVisible(direct)
        self._update_preview()

    def _new_proxy(self):
        from .proxy_dialog import ProxyProfileDialog
        dlg = ProxyProfileDialog(self, existing_names=[p.name for p in self.proxies])
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_proxy:
            proxy = dlg.result_proxy
            self.proxies.append(proxy)
            self.proxies_changed = True
            self.proxy_combo.addItem(proxy.name, proxy.name)
            self.proxy_combo.setCurrentIndex(self.proxy_combo.count() - 1)

    def _edit_variables(self):
        from .variables_dialog import VariablesDialog
        dlg = VariablesDialog(self, self.global_vars)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.global_vars.clear()
            self.global_vars.update(dlg.get_result())
            self.variables_changed = True
            self._rebuild_gvar_buttons()
            self._update_preview()

    def _rebuild_gvar_buttons(self):
        while self._gvar_lay.count():
            w = self._gvar_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not self._global_vars:
            return
        sep = QLabel("  |")
        sep.setStyleSheet("color:gray;")
        self._gvar_lay.addWidget(sep)
        for vname in sorted(self._global_vars.keys()):
            raw = self._global_vars[vname]
            resolved = resolve_text(raw, self._global_vars)
            tip = (f"= {resolved}" if resolved == raw
                   else self.tr("Template : {}\nRésolu   : {}").format(raw, resolved))
            btn = QPushButton(f"{{{vname}}}")
            btn.setToolTip(tip)
            btn.setFixedHeight(22)
            btn.setStyleSheet("font-family:monospace;padding:0 4px;font-weight:bold;font-style:italic;")
            btn.clicked.connect(lambda _, v=f"{{{vname}}}": self._insert_var(v))
            self._gvar_lay.addWidget(btn)

    def _on_no_auto_cmd_toggled(self, checked: bool):
        if checked:
            self.keep_alive_chk.setChecked(True)
            self.keep_alive_chk.setEnabled(False)
        else:
            self.keep_alive_chk.setEnabled(True)

    def _insert_var(self, var: str):
        pos = self.cmd_edit.cursorPosition()
        text = self.cmd_edit.text()
        self.cmd_edit.setText(text[:pos] + var + text[pos:])
        self.cmd_edit.setCursorPosition(pos + len(var))
        self.cmd_edit.setFocus()

    def _update_preview(self, *_):
        if self._is_direct():
            bind_ip = resolve_text(self.target_host_edit.text().strip(), self._global_vars)
            bind_port = str(self.target_port_spin.value())
        else:
            bind_ip, bind_port = "127.0.0.1", "20000"
        resolved = resolve_text(self.cmd_edit.text(), self._global_vars, bind_ip, bind_port)
        self.preview_edit.setText(resolved)

    def _browse_executable(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr("Sélectionner l'exécutable"), "",
            self.tr("Exécutables (*.exe *.bat *.cmd);;Tous les fichiers (*)")
        )
        if path:
            current = self.cmd_edit.text().strip()
            if not current:
                self.cmd_edit.setText(f'"{path}" {{local_ip}} {{local_port}}'
                                      if " " in path else f"{path} {{local_ip}} {{local_port}}")
            else:
                pos = self.cmd_edit.cursorPosition()
                text = self.cmd_edit.text()
                insert = f'"{path}"' if " " in path else path
                self.cmd_edit.setText(text[:pos] + insert + text[pos:])

    def _browse_cwd(self):
        path = QFileDialog.getExistingDirectory(
            self, self.tr("Sélectionner le dossier de travail"), self.cwd_edit.text()
        )
        if path:
            self.cwd_edit.setText(path)

    def _on_accept(self):
        from PyQt6.QtCore import Qt as _Qt
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, self.tr("Erreur"), self.tr("Le nom ne peut pas être vide."))
            return
        if name != self._initial_name and name in self._existing_names:
            QMessageBox.warning(self, self.tr("Erreur"),
                                self.tr("Le nom « {} » est déjà utilisé par une autre commande.").format(name))
            return
        target_host = self.target_host_edit.text().strip()
        direct = self._is_direct()
        if not target_host and not direct:
            QMessageBox.warning(self, self.tr("Erreur"), self.tr("L'IP distante ne peut pas être vide."))
            return
        cmd = self.cmd_edit.text().strip()
        if not cmd:
            QMessageBox.warning(self, self.tr("Erreur"), self.tr("La commande ne peut pas être vide."))
            return
        try:
            env = parse_env_text(self.env_edit.toPlainText())
        except ValueError as e:
            QMessageBox.warning(self, self.tr("Erreur"), self.tr("Ligne d'environnement invalide (attendu CLE=valeur) : {}").format(e))
            return
        proxy = self.proxy_combo.currentData() or ""
        local_port = (self.local_port_spin.value()
                      if self.local_port_chk.isChecked() and not direct else None)
        no_auto_cmd = self.no_auto_cmd_chk.isChecked()
        self.result_command = CommandEntry(
            name=name,
            target_host=target_host,
            target_port=self.target_port_spin.value(),
            proxy=proxy,
            command=cmd,
            order=0,
            console=self.console_chk.isChecked(),
            keep_alive=self.keep_alive_chk.isChecked() or no_auto_cmd,
            local_port=local_port,
            keep_app_on_kill=self.keep_app_on_kill_chk.isChecked(),
            no_auto_cmd=no_auto_cmd,
            env=env,
            cwd=self.cwd_edit.text().strip(),
            group=normalize_group_path(self.group_combo.currentText()),
            icon=self._icon_b64,
        )
        self.accept()


# Import here to avoid circular at module level
try:
    from PyQt6.QtCore import Qt
except ImportError:
    pass
