# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List, Dict


DEFAULT_VARIABLES: Dict[str, str] = {
    "localhost": "127.0.0.1",
    "ssh_port": "22",
    "rdp_port": "3389",
}


def resolve_text(text: str, global_vars: dict,
                 bind_ip: str = "", bind_port: str = "") -> str:
    """Résout variables globales puis {bind_ip}/{bind_port} dans un texte.
    Jusqu'à 5 passes pour les variables imbriquées."""
    if not text:
        return text
    for _ in range(5):
        prev = text
        for k, v in global_vars.items():
            text = text.replace(f"{{{k}}}", v)
        text = (text
                .replace("{bind_ip}", bind_ip)
                .replace("{bind_port}", bind_port)
                .replace("{local_ip}", bind_ip)    # alias déprécié
                .replace("{local_port}", bind_port)  # alias déprécié
                .replace("{bind_host}", bind_ip))   # alias v1
        if text == prev:
            break
    return text


def parse_env_text(text: str) -> Dict[str, str]:
    """Parse un texte « CLE=valeur » (une par ligne, # = commentaire).
    Lève ValueError(ligne) si une ligne est invalide."""
    env: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key:
            raise ValueError(line)
        env[key] = value.strip()
    return env


def format_env_text(env: Dict[str, str]) -> str:
    return "\n".join(f"{k}={v}" for k, v in env.items())


class PortRangeExhaustedError(Exception):
    pass


@dataclass
class ProxyProfile:
    name: str
    host: str
    port: int
    user: Optional[str] = None
    password: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
        }

    @staticmethod
    def from_dict(d: dict) -> "ProxyProfile":
        return ProxyProfile(
            name=d["name"],
            host=d["host"],
            port=int(d["port"]),
            user=d.get("user"),
            password=d.get("password"),
        )


@dataclass
class CommandEntry:
    name: str
    target_host: str
    target_port: int
    proxy: str
    command: str
    order: int = 0
    console: bool = False
    keep_alive: bool = False
    local_port: Optional[int] = None
    keep_app_on_kill: bool = False
    no_auto_cmd: bool = False
    env: Dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    group: str = ""   # chemin du groupe « A/B/C », "" = racine
    icon: str = ""    # PNG encodé en base64, "" = icône automatique

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "target_host": self.target_host,
            "target_port": self.target_port,
            "proxy": self.proxy,
            "command": self.command,
            "order": self.order,
            "console": self.console,
            "keep_alive": self.keep_alive,
            "local_port": self.local_port,
            "keep_app_on_kill": self.keep_app_on_kill,
            "no_auto_cmd": self.no_auto_cmd,
            "env": self.env,
            "cwd": self.cwd,
            "group": self.group,
            "icon": self.icon,
        }

    @staticmethod
    def from_dict(d: dict) -> "CommandEntry":
        return CommandEntry(
            name=d["name"],
            target_host=d["target_host"],
            target_port=int(d["target_port"]),
            proxy=d.get("proxy", ""),
            command=d.get("command", ""),
            order=int(d.get("order", 0)),
            console=bool(d.get("console", False)),
            keep_alive=bool(d.get("keep_alive", False)),
            local_port=int(d["local_port"]) if d.get("local_port") else None,
            keep_app_on_kill=bool(d.get("keep_app_on_kill", False)),
            no_auto_cmd=bool(d.get("no_auto_cmd", False)),
            env={str(k): str(v) for k, v in (d.get("env") or {}).items()},
            cwd=d.get("cwd", "") or "",
            group=normalize_group_path(d.get("group", "") or ""),
            icon=d.get("icon", "") or "",
        )


@dataclass
class GroupEntry:
    """Groupe d'applications. `path` = « Parent/Enfant », `order` = rang parmi ses frères.
    `collapsed` est un état d'affichage : il est enregistré dans settings.json
    (AppSettings.collapsed_groups), pas dans configs.json. Il est encore lu ici
    pour migrer les configs v0.5.x."""
    path: str
    order: int = 0
    collapsed: bool = False

    def to_dict(self) -> dict:
        return {"path": self.path, "order": self.order}

    @staticmethod
    def from_dict(d: dict) -> "GroupEntry":
        return GroupEntry(
            path=normalize_group_path(d.get("path", "")),
            order=int(d.get("order", 0)),
            collapsed=bool(d.get("collapsed", False)),
        )


@dataclass
class AppConfig:
    version: int = 2
    proxies: List[ProxyProfile] = field(default_factory=list)
    port_range: tuple = (20000, 30000)
    commands: List[CommandEntry] = field(default_factory=list)
    groups: List[GroupEntry] = field(default_factory=list)


# ── Groupes ───────────────────────────────────────────────────────────────────
# Les groupes sont identifiés par leur chemin complet (« Clients/ACME/Prod »).
# Une commande référence son groupe par ce chemin ; "" = racine.

GROUP_SEP = "/"


def normalize_group_path(path: str) -> str:
    parts = [p.strip() for p in (path or "").split(GROUP_SEP)]
    return GROUP_SEP.join(p for p in parts if p)


def group_parent(path: str) -> str:
    return path.rpartition(GROUP_SEP)[0] if path else ""


def group_name(path: str) -> str:
    return path.rpartition(GROUP_SEP)[2]


def group_join(parent: str, name: str) -> str:
    return normalize_group_path(f"{parent}{GROUP_SEP}{name}" if parent else name)


def group_depth(path: str) -> int:
    return path.count(GROUP_SEP) + 1 if path else 0


def group_ancestors(path: str) -> List[str]:
    """« A/B/C » → ["A", "A/B", "A/B/C"]."""
    parts = path.split(GROUP_SEP) if path else []
    return [GROUP_SEP.join(parts[:i + 1]) for i in range(len(parts))]


def is_in_group(path: str, group: str, recursive: bool = True) -> bool:
    """`path` (groupe d'une commande ou d'un sous-groupe) est-il dans `group` ?"""
    if path == group:
        return True
    if not recursive:
        return False
    return group == "" or path.startswith(group + GROUP_SEP)


def find_group(cfg: AppConfig, path: str) -> Optional[GroupEntry]:
    return next((g for g in cfg.groups if g.path == path), None)


def child_groups(cfg: AppConfig, parent: str) -> List[GroupEntry]:
    return sorted((g for g in cfg.groups if g.path and group_parent(g.path) == parent),
                  key=lambda g: (g.order, g.path.lower()))


def group_commands(cfg: AppConfig, path: str) -> List[CommandEntry]:
    """Commandes directement dans `path`, dans l'ordre global."""
    return [c for c in cfg.commands if c.group == path]


def walk_groups(cfg: AppConfig, parent: str = "") -> List[GroupEntry]:
    """Parcours en profondeur (ordre d'affichage) des groupes sous `parent`."""
    out: List[GroupEntry] = []
    for g in child_groups(cfg, parent):
        out.append(g)
        out.extend(walk_groups(cfg, g.path))
    return out


def ensure_groups(cfg: AppConfig) -> None:
    """Dédoublonne les groupes et crée ceux (et leurs parents) référencés
    par les commandes ou les sous-groupes mais absents de la liste."""
    seen: Dict[str, GroupEntry] = {}
    for g in cfg.groups:
        g.path = normalize_group_path(g.path)
        if g.path and g.path not in seen:
            seen[g.path] = g
    wanted = [c.group for c in cfg.commands] + list(seen.keys())
    for path in wanted:
        for anc in group_ancestors(path):
            if anc not in seen:
                siblings = [s.order for s in seen.values() if group_parent(s.path) == group_parent(anc)]
                seen[anc] = GroupEntry(path=anc, order=(max(siblings) + 1) if siblings else 0)
    cfg.groups = list(seen.values())


def add_group(cfg: AppConfig, path: str) -> str:
    path = normalize_group_path(path)
    if path and not find_group(cfg, path):
        siblings = child_groups(cfg, group_parent(path))
        cfg.groups.append(GroupEntry(path=path, order=(siblings[-1].order + 1) if siblings else 0))
        ensure_groups(cfg)
    return path


def _reprefix(path: str, old: str, new: str) -> str:
    if path == old:
        return new
    if path.startswith(old + GROUP_SEP):
        return normalize_group_path(new + path[len(old):]) if new else path[len(old) + 1:]
    return path


def rename_group(cfg: AppConfig, old: str, new: str) -> bool:
    """Renomme / déplace un groupe et tout son contenu. Fusionne si `new` existe.
    Refuse de déplacer un groupe dans lui-même."""
    new = normalize_group_path(new)
    if not old or not new or old == new or new.startswith(old + GROUP_SEP):
        return False
    target_exists = find_group(cfg, new) is not None
    for g in cfg.groups:
        g.path = _reprefix(g.path, old, new)
    for c in cfg.commands:
        c.group = _reprefix(c.group, old, new)
    if not target_exists:
        moved = find_group(cfg, new)
        siblings = [g for g in child_groups(cfg, group_parent(new)) if g is not moved]
        if moved is not None:
            moved.order = (siblings[-1].order + 1) if siblings else 0
    ensure_groups(cfg)
    return True


def delete_group(cfg: AppConfig, path: str) -> None:
    """Supprime un groupe : ses applications et sous-groupes remontent dans le parent."""
    if not path:
        return
    parent = group_parent(path)
    cfg.groups = [g for g in cfg.groups if g.path != path]
    for g in cfg.groups:
        if g.path.startswith(path + GROUP_SEP):
            g.path = group_join(parent, g.path[len(path) + 1:])
    for c in cfg.commands:
        if c.group == path:
            c.group = parent
        elif c.group.startswith(path + GROUP_SEP):
            c.group = group_join(parent, c.group[len(path) + 1:])
    ensure_groups(cfg)


def move_command(cfg: AppConfig, name: str, group: str, index: int = -1) -> bool:
    """Place la commande `name` dans `group`, au rang `index` parmi les commandes
    de ce groupe (-1 = à la fin). L'ordre global (`order`) est renuméroté."""
    cmd = next((c for c in cfg.commands if c.name == name), None)
    if cmd is None:
        return False
    group = normalize_group_path(group)
    others = [c for c in cfg.commands if c is not cmd]
    in_group = [c for c in others if c.group == group]
    cmd.group = group
    if 0 <= index < len(in_group):
        pos = others.index(in_group[index])
    elif in_group:
        pos = others.index(in_group[-1]) + 1
    else:
        pos = len(others)
    others.insert(pos, cmd)
    cfg.commands = others
    for i, c in enumerate(cfg.commands):
        c.order = i
    ensure_groups(cfg)
    return True


def move_group(cfg: AppConfig, path: str, new_parent: str, index: int = -1) -> Optional[str]:
    """Déplace le groupe `path` sous `new_parent` au rang `index` parmi ses frères.
    Retourne le nouveau chemin, ou None si impossible."""
    new_parent = normalize_group_path(new_parent)
    if not path or new_parent == path or new_parent.startswith(path + GROUP_SEP):
        return None
    new_path = group_join(new_parent, group_name(path))
    if new_path != path:
        if find_group(cfg, new_path) is not None:
            return None   # un groupe du même nom existe déjà à destination
        rename_group(cfg, path, new_path)
    grp = find_group(cfg, new_path)
    siblings = [g for g in child_groups(cfg, new_parent) if g is not grp]
    if 0 <= index <= len(siblings):
        siblings.insert(index, grp)
    else:
        siblings.append(grp)
    for i, g in enumerate(siblings):
        g.order = i
    return new_path


@dataclass
class AppSettings:
    theme: str = "Système"
    log_file_enabled: bool = False
    log_file_path: str = "ProxyTunnelAppLauncher.log"
    log_file_max_mb: int = 5
    log_file_backup_count: int = 3
    log_file_level: str = "INFO"
    language: str = "fr_FR"
    variables: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_VARIABLES))
    env: Dict[str, str] = field(default_factory=dict)
    view_mode: str = "list"            # "list" | "icons" | "explorer"
    explorer_right: str = "icons"      # vue Explorateur, panneau droit : "icons" | "list"
    explorer_group_only: bool = False  # vue Explorateur : seulement le groupe sélectionné
    icon_layout: str = "sections"      # "sections" | "tabs" | "sidebar"
    icon_size: int = 48
    sidebar_include_sub: bool = True
    # Groupes repliés (état d'affichage). None = jamais enregistré (migration depuis configs.json)
    collapsed_groups: Optional[List[str]] = None

    def to_dict(self) -> dict:
        return {
            "collapsed_groups": self.collapsed_groups or [],
            "view_mode": self.view_mode,
            "explorer_right": self.explorer_right,
            "explorer_group_only": self.explorer_group_only,
            "icon_layout": self.icon_layout,
            "icon_size": self.icon_size,
            "sidebar_include_sub": self.sidebar_include_sub,
            "theme": self.theme,
            "log_file_enabled": self.log_file_enabled,
            "log_file_path": self.log_file_path,
            "log_file_max_mb": self.log_file_max_mb,
            "log_file_backup_count": self.log_file_backup_count,
            "log_file_level": self.log_file_level,
            "language": self.language,
            "variables": self.variables,
            "env": self.env,
        }

    @staticmethod
    def from_dict(d: dict) -> "AppSettings":
        return AppSettings(
            theme=d.get("theme", "Système"),
            log_file_enabled=bool(d.get("log_file_enabled", False)),
            log_file_path=d.get("log_file_path", "ProxyTunnelAppLauncher.log"),
            log_file_max_mb=int(d.get("log_file_max_mb", 5)),
            log_file_backup_count=int(d.get("log_file_backup_count", 3)),
            log_file_level=d.get("log_file_level", "INFO"),
            language=d.get("language", "fr_FR"),
            variables=d.get("variables", dict(DEFAULT_VARIABLES)),
            env={str(k): str(v) for k, v in (d.get("env") or {}).items()},
            view_mode=d.get("view_mode") if d.get("view_mode") in ("list", "icons", "explorer") else "list",
            explorer_right=d.get("explorer_right") if d.get("explorer_right") in ("icons", "list") else "icons",
            explorer_group_only=bool(d.get("explorer_group_only", False)),
            icon_layout=(d.get("icon_layout", "sections")
                         if d.get("icon_layout") in ("sections", "tabs", "sidebar") else "sections"),
            icon_size=int(d.get("icon_size", 48)),
            sidebar_include_sub=bool(d.get("sidebar_include_sub", True)),
            collapsed_groups=([str(p) for p in d["collapsed_groups"]]
                              if isinstance(d.get("collapsed_groups"), list) else None),
        )
