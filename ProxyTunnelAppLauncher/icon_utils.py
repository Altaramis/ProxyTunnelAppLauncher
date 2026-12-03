# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
"""Icônes des applications : extraction depuis exe/dll/ico/images, encodage base64."""
from __future__ import annotations

import base64
import logging
import os
import shlex
import shutil
import sys
from typing import Dict, List, Optional

from PyQt6.QtCore import QBuffer, QByteArray, QFileInfo, QIODevice, Qt
from PyQt6.QtGui import QIcon, QImage, QImageReader, QPixmap
from PyQt6.QtWidgets import QApplication, QFileIconProvider, QStyle

logger = logging.getLogger(__name__)

STORE_SIZE = 128   # taille max (px) de l'icône stockée dans configs.json

# Fichiers pouvant contenir plusieurs icônes (Windows uniquement)
ICON_LIBRARY_EXT = (".exe", ".dll", ".icl", ".cpl", ".scr", ".ocx", ".mun")
ICON_FILE_EXT = (".ico", ".cur")
IMAGE_EXT = (".png", ".svg", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".xpm")

_b64_cache: Dict[str, QIcon] = {}
_auto_cache: Dict[str, Optional[QIcon]] = {}
# Résolution commande -> exécutable (shutil.which parcourt tout le PATH : coûteux)
_exe_cache: Dict[tuple, Optional[str]] = {}
# Icônes standard du style : QStyle.standardIcon interroge le shell Windows (~30 ms/appel)
_std_cache: Dict[QStyle.StandardPixmap, QIcon] = {}


# ── Extraction ────────────────────────────────────────────────────────────────

def _win_extract_icons(path: str, size: int = STORE_SIZE, limit: int = 2000) -> List[QPixmap]:
    import ctypes
    from ctypes import wintypes

    shell32 = ctypes.windll.shell32
    user32 = ctypes.windll.user32
    shell32.ExtractIconExW.restype = wintypes.UINT
    shell32.ExtractIconExW.argtypes = [wintypes.LPCWSTR, ctypes.c_int,
                                       ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    user32.PrivateExtractIconsW.restype = wintypes.UINT
    user32.PrivateExtractIconsW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT),
        wintypes.UINT, wintypes.UINT,
    ]
    user32.DestroyIcon.argtypes = [wintypes.HICON]

    count = shell32.ExtractIconExW(path, -1, None, None, 0)
    if count in (0, 0xFFFFFFFF):
        return []
    count = min(int(count), limit)

    out: List[QPixmap] = []
    for i in range(count):
        hicon = wintypes.HICON()
        icon_id = wintypes.UINT()
        n = user32.PrivateExtractIconsW(path, i, size, size,
                                        ctypes.byref(hicon), ctypes.byref(icon_id), 1, 0)
        if n in (0, 0xFFFFFFFF) or not hicon.value:
            continue
        try:
            img = QImage.fromHICON(int(hicon.value))
            if not img.isNull():
                out.append(QPixmap.fromImage(img))
        finally:
            user32.DestroyIcon(hicon)
    return out


def _ico_largest(path: str) -> Optional[QPixmap]:
    """Un .ico contient plusieurs tailles de la même icône : garde la plus grande."""
    reader = QImageReader(path)
    best: Optional[QImage] = None
    for _ in range(max(1, reader.imageCount())):
        img = reader.read()
        if not img.isNull() and (best is None or img.width() > best.width()):
            best = img
        if not reader.jumpToNextImage():
            break
    return QPixmap.fromImage(best) if best is not None else None


def load_icons_from_file(path: str) -> List[QPixmap]:
    """Toutes les icônes contenues dans `path` (exe/dll/icl sous Windows,
    ico multi-tailles, ou image simple)."""
    if not path or not os.path.isfile(path):
        return []
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in ICON_LIBRARY_EXT:
            if sys.platform == "win32":
                return _win_extract_icons(path)
            icon = QFileIconProvider().icon(QFileInfo(path))
            return [icon.pixmap(64, 64)] if not icon.isNull() else []
        if ext in ICON_FILE_EXT:
            if sys.platform == "win32":
                icons = _win_extract_icons(path)
                if icons:
                    return icons
            pix = _ico_largest(path)
            return [pix] if pix else []
        pix = QPixmap(path)
        return [pix] if not pix.isNull() else []
    except Exception as e:   # extraction best-effort : jamais bloquante
        logger.warning("Extraction d'icônes impossible depuis %s : %s", path, e)
        return []


# ── Encodage ──────────────────────────────────────────────────────────────────

def pixmap_to_b64(pix: QPixmap, size: int = STORE_SIZE) -> str:
    if pix.isNull():
        return ""
    if pix.width() > size or pix.height() > size:
        pix = pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pix.save(buf, "PNG")
    buf.close()
    return base64.b64encode(bytes(data)).decode("ascii")


def icon_from_b64(b64: str) -> Optional[QIcon]:
    if not b64:
        return None
    icon = _b64_cache.get(b64)
    if icon is None:
        pix = QPixmap()
        try:
            pix.loadFromData(base64.b64decode(b64), "PNG")
        except Exception:
            pass
        icon = QIcon(pix) if not pix.isNull() else QIcon()
        _b64_cache[b64] = icon
    return icon if not icon.isNull() else None


# ── Icône automatique ─────────────────────────────────────────────────────────

def executable_from_command(command: str, global_vars: Optional[dict] = None) -> Optional[str]:
    """Chemin de l'exécutable désigné par le premier mot de la commande, s'il existe.
    Résultat mis en cache (vidé par clear_auto_cache)."""
    key = (command or "", tuple(sorted((global_vars or {}).items())))
    if key not in _exe_cache:
        _exe_cache[key] = _find_executable(command, global_vars)
    return _exe_cache[key]


def _find_executable(command: str, global_vars: Optional[dict]) -> Optional[str]:
    from .models import resolve_text
    text = resolve_text(command or "", global_vars or {}).strip()
    if not text:
        return None
    try:
        first = shlex.split(text, posix=(sys.platform != "win32"))[0]
    except (ValueError, IndexError):
        first = text.split()[0]
    first = first.strip('"').strip("'")
    if not first:
        return None
    if os.path.isfile(first):
        return os.path.abspath(first)
    found = shutil.which(first)
    return found or None


def auto_icon(command: str, global_vars: Optional[dict] = None) -> Optional[QIcon]:
    """Icône native de l'exécutable de la commande (cache par chemin)."""
    exe = executable_from_command(command, global_vars)
    if not exe:
        return None
    if exe not in _auto_cache:
        icon = None
        if sys.platform == "win32":
            pixs = _win_extract_icons(exe, limit=1)
            if pixs:
                icon = QIcon(pixs[0])
        if icon is None:
            qicon = QFileIconProvider().icon(QFileInfo(exe))
            icon = qicon if not qicon.isNull() else None
        _auto_cache[exe] = icon
    return _auto_cache[exe]


def standard_icon(pm: QStyle.StandardPixmap) -> QIcon:
    """Icône standard du style, mise en cache."""
    icon = _std_cache.get(pm)
    if icon is None:
        icon = QApplication.style().standardIcon(pm)
        _std_cache[pm] = icon
    return icon


def default_icon(console: bool = False) -> QIcon:
    return standard_icon(QStyle.StandardPixmap.SP_ComputerIcon if console
                         else QStyle.StandardPixmap.SP_DesktopIcon)


def folder_icon() -> QIcon:
    return standard_icon(QStyle.StandardPixmap.SP_DirIcon)


def command_icon(cmd, global_vars: Optional[dict] = None) -> QIcon:
    """Icône à afficher : personnalisée > automatique (exe) > défaut."""
    return (icon_from_b64(cmd.icon)
            or auto_icon(cmd.command, global_vars)
            or default_icon(cmd.console))


def clear_auto_cache() -> None:
    _auto_cache.clear()
    _exe_cache.clear()
