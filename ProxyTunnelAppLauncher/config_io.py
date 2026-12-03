# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import logging
import os
import shutil

from .models import AppConfig, CommandEntry, GroupEntry, ProxyProfile, ensure_groups

CONFIG_FILE = "configs.json"
logger = logging.getLogger(__name__)


class ConfigLoadError(Exception):
    """Fichier de configuration présent mais illisible (JSON invalide, format inattendu…)."""


def load_config(path: str = CONFIG_FILE, strict: bool = False) -> AppConfig:
    """Charge une configuration. Fichier absent = configuration vide.
    Fichier illisible : configuration vide, ou ConfigLoadError si `strict`."""
    if not os.path.exists(path):
        return AppConfig()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        proxies  = [ProxyProfile.from_dict(p) for p in data.get("proxies", [])]
        pr       = data.get("port_range", [20000, 30000])
        commands = [CommandEntry.from_dict(c) for c in data.get("commands", [])]
        commands.sort(key=lambda c: c.order)
        groups   = [GroupEntry.from_dict(g) for g in data.get("groups", [])]
        cfg = AppConfig(
            proxies=proxies,
            port_range=(int(pr[0]), int(pr[1])),
            commands=commands,
            groups=groups,
        )
    except Exception as e:
        logger.error("Impossible de charger %s : %s", path, e)
        if strict:
            raise ConfigLoadError(str(e)) from e
        return AppConfig()

    _validate_proxy_refs(cfg)
    ensure_groups(cfg)
    return cfg


def config_to_dict(cfg: AppConfig) -> dict:
    return {
        "port_range": list(cfg.port_range),
        "proxies": [p.to_dict() for p in cfg.proxies],
        "groups": [g.to_dict() for g in cfg.groups],
        "commands": [c.to_dict() for c in cfg.commands],
    }


def write_json_atomic(data, path: str, backup: bool = False):
    """Écrit dans un fichier temporaire puis le renomme : le fichier cible n'est
    jamais laissé à moitié écrit. Avec `backup`, l'ancienne version est copiée
    en `<fichier>.bak` avant d'être remplacée."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    if backup and os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    os.replace(tmp, path)


def save_config(cfg: AppConfig, path: str = CONFIG_FILE, backup: bool = False):
    write_json_atomic(config_to_dict(cfg), path, backup=backup)


def _validate_proxy_refs(cfg: AppConfig):
    proxy_names = {p.name for p in cfg.proxies}
    for cmd in cfg.commands:
        if cmd.proxy and cmd.proxy not in proxy_names:
            logger.warning(
                "Commande '%s' référence le proxy inexistant '%s' — référence effacée",
                cmd.name, cmd.proxy,
            )
            cmd.proxy = ""
