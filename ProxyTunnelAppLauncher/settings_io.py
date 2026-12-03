# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import logging
import os

from .models import AppSettings

SETTINGS_FILE = "settings.json"
logger = logging.getLogger(__name__)


class SettingsLoadError(Exception):
    """settings.json présent mais illisible."""


def load_settings(path: str = SETTINGS_FILE, strict: bool = False) -> AppSettings:
    """Fichier absent = réglages par défaut. Fichier illisible : réglages par
    défaut, ou SettingsLoadError si `strict`."""
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return AppSettings.from_dict(data)
        except Exception as e:
            logger.error("Impossible de charger %s : %s", path, e)
            if strict:
                raise SettingsLoadError(str(e)) from e
    return AppSettings()


def save_settings(settings: AppSettings, path: str = SETTINGS_FILE):
    from .config_io import write_json_atomic
    try:
        write_json_atomic(settings.to_dict(), path)
    except Exception as e:
        logger.error("Impossible d'enregistrer %s : %s", path, e)
