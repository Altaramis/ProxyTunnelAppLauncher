# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
"""Vues des applications (liste / icônes).

Les vues ne modifient jamais la configuration elles-mêmes : elles lisent
`ctl.app_config` et délèguent toutes les actions au contrôleur `ctl`
(la MainWindow), qui expose :

    app_config, settings
    cmd_visible(cmd) -> bool          filtre actif
    filter_active() -> bool
    is_running(name) -> bool
    proxy_missing(cmd) -> bool
    cmd_icon(cmd) -> QIcon
    cmd_tooltip(cmd) -> str           HTML
    group_counts(path) -> (actives, total)   récursif
    make_status_widget(cmd) / make_action_widget(cmd)
    update_row_widgets(status_w, action_w, cmd)
    list_sort() -> (key, reverse) | None
    activate_command(name)            double-clic
    show_command_menu(name, QPoint) / show_group_menu(path, QPoint)
    show_empty_menu(group, QPoint)
    move_command(name, group, index) / move_group(path, new_parent, index)
    set_group_collapsed(path, collapsed)
"""
