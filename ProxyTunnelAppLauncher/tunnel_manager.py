# Copyright (C) 2026 Altaramis
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os
import random
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from .forwarder import SimpleForwarder
from .models import CommandEntry, PortRangeExhaustedError, ProxyProfile, resolve_text
from .win_process import popen_tracked


class SentinelProcess:
    """Émule l'interface subprocess.Popen via un fichier sentinelle.
    Utilisé sur macOS/Linux pour les commandes lancées dans un émulateur de terminal,
    dont le processus parent retourne immédiatement sans attendre la fin de la session."""

    def __init__(self, sentinel_path: str):
        self._sentinel = sentinel_path
        self.returncode: Optional[int] = None
        self.stdout = None
        self.stderr = None

    def poll(self) -> Optional[int]:
        if self.returncode is not None:
            return self.returncode
        if not os.path.exists(self._sentinel):
            self.returncode = 0
            return 0
        return None

    def wait(self, timeout=None) -> int:
        deadline = time.monotonic() + timeout if timeout is not None else None
        while True:
            if self.poll() is not None:
                return self.returncode
            if deadline and time.monotonic() > deadline:
                raise subprocess.TimeoutExpired(cmd='', timeout=timeout)
            time.sleep(0.5)

    def terminate(self):
        try:
            os.unlink(self._sentinel)
        except FileNotFoundError:
            pass
        self.returncode = -1

    def kill(self):
        self.terminate()


@dataclass
class TunnelSession:
    command_name: str
    local_port: Optional[int]           # None en mode direct (sans proxy)
    forwarder: Optional[SimpleForwarder]
    process: Optional[subprocess.Popen] = None
    keep_alive: bool = False
    keep_app_on_kill: bool = False
    killed: bool = False
    bind_ip: str = "127.0.0.1"
    bind_port: str = ""
    _processes: list = field(default_factory=list)


class TunnelManager(QObject):
    session_ended = pyqtSignal(str)   # command_name

    def __init__(self, log_fn: Optional[Callable] = None,
                 port_range: tuple = (20000, 30000), parent=None):
        super().__init__(parent)
        self._port_range = port_range
        self._sessions: Dict[str, TunnelSession] = {}
        self._lock = threading.Lock()
        self.log_fn: Callable = log_fn or (lambda level, msg: None)
        self.global_vars: Dict[str, str] = {}
        self.global_env: Dict[str, str] = {}

    # ── Public API ────────────────────────────────────────────────────────

    def set_port_range(self, range_min: int, range_max: int):
        self._port_range = (range_min, range_max)

    def is_running(self, command_name: str) -> bool:
        return command_name in self._sessions

    def instance_count(self, command_name: str) -> int:
        """Nombre de processus suivis (instances ouvertes) pour la commande."""
        s = self._sessions.get(command_name)
        if not s:
            return 0
        with self._lock:
            return sum(1 for p in s._processes if p.poll() is None)

    def get_local_port(self, command_name: str) -> Optional[int]:
        s = self._sessions.get(command_name)
        return s.local_port if s else None

    def rename_session(self, old_name: str, new_name: str) -> None:
        with self._lock:
            if old_name in self._sessions:
                session = self._sessions.pop(old_name)
                session.command_name = new_name
                self._sessions[new_name] = session

    def launch(self, cmd: CommandEntry, proxy: Optional[ProxyProfile]) -> TunnelSession:
        """Lance la commande via un tunnel SOCKS5, ou directement si proxy est None."""
        if cmd.name in self._sessions and (cmd.keep_alive or cmd.no_auto_cmd):
            return self._relaunch_process(cmd)
        if proxy is None:
            return self._launch_direct(cmd)
        with self._lock:
            if cmd.name in self._sessions:
                raise RuntimeError(self.tr("Commande '{}' déjà en cours d'exécution").format(cmd.name))
            port = cmd.local_port if cmd.local_port else self._allocate_port()

        f = SimpleForwarder(
            listen_host="127.0.0.1",
            listen_port=port,
            target_host=resolve_text(cmd.target_host, self.global_vars),
            target_port=cmd.target_port,
            socks_host=resolve_text(proxy.host, self.global_vars),
            socks_port=proxy.port,
            socks_user=proxy.user,
            socks_pass=proxy.password,
            logger=lambda level, msg: self.log_fn(level, f"[Tunnel:{cmd.name}] {msg}"),
        )

        f.start()  # raises OSError if proxy unreachable or port busy

        session = TunnelSession(command_name=cmd.name, local_port=port, forwarder=f,
                                keep_alive=cmd.keep_alive or cmd.no_auto_cmd,
                                keep_app_on_kill=cmd.keep_app_on_kill,
                                bind_port=str(port))

        with self._lock:
            self._sessions[cmd.name] = session

        self.log_fn("INFO", f"[{cmd.name}] tunnel 127.0.0.1:{port} → "
                            f"{cmd.target_host}:{cmd.target_port}")

        if cmd.no_auto_cmd:
            self.log_fn("INFO", f"[{cmd.name}] démarrage sans commande (no_auto_cmd)")
            return session

        self._start_process(cmd, session, "lancé", teardown_on_error=True)
        return session

    def kill(self, command_name: str):
        session = self._sessions.get(command_name)
        if not session:
            return
        session.killed = True
        if session.keep_app_on_kill:
            self._teardown(command_name)
            self.session_ended.emit(command_name)
            return
        with self._lock:
            # Les fenêtres ouvertes par un relais (terminal, navigateur…) ne sont pas
            # fermées : seul le suivi s'arrête, comme avant.
            alive = [p for p in session._processes
                     if p.poll() is None and not getattr(p, "relayed", False)]
        if alive:
            for proc in alive:
                try:
                    proc.terminate()
                except Exception as e:
                    self.log_fn("ERROR", f"[{command_name}] erreur kill: {e}")
            for proc in alive:
                threading.Thread(
                    target=self._kill_after_timeout,
                    args=(proc, command_name),
                    daemon=True,
                ).start()
        else:
            self._teardown(command_name)
            self.session_ended.emit(command_name)

    def stop_all(self):
        for name in list(self._sessions.keys()):
            self.kill(name)

    # ── Internal ──────────────────────────────────────────────────────────

    def _launch_direct(self, cmd: CommandEntry) -> TunnelSession:
        """Lance la commande sans tunnel : {bind_ip}/{bind_port} = cible directe."""
        with self._lock:
            if cmd.name in self._sessions:
                raise RuntimeError(self.tr("Commande '{}' déjà en cours d'exécution").format(cmd.name))
            session = TunnelSession(command_name=cmd.name, local_port=None, forwarder=None,
                                    keep_app_on_kill=cmd.keep_app_on_kill,
                                    bind_ip=resolve_text(cmd.target_host, self.global_vars),
                                    bind_port=str(cmd.target_port))
            self._sessions[cmd.name] = session
        self.log_fn("INFO", f"[{cmd.name}] lancement direct (sans proxy)")
        self._start_process(cmd, session, "lancé", teardown_on_error=True)
        return session

    def _relaunch_process(self, cmd: CommandEntry) -> TunnelSession:
        """Lance une nouvelle instance de la commande sur la session active.
        Les instances précédentes continuent de tourner."""
        session = self._sessions[cmd.name]
        self._start_process(cmd, session, "relancé")
        return session

    def _start_process(self, cmd: CommandEntry, session: TunnelSession, verb: str,
                       teardown_on_error: bool = False):
        resolved_cmd = resolve_text(cmd.command, self.global_vars,
                                    session.bind_ip, session.bind_port)
        try:
            args = shlex.split(resolved_cmd)
            proc = self._spawn(cmd, resolved_cmd, args, session.bind_ip, session.bind_port)
        except Exception as e:
            if teardown_on_error:
                self._teardown(cmd.name)
            raise RuntimeError(self.tr("Impossible de lancer la commande : {}").format(e)) from e
        with self._lock:
            session.process = proc
            session._processes.append(proc)
        exe = os.path.splitext(os.path.basename(args[0]))[0] if args else cmd.name
        self.log_fn("INFO", f"[{cmd.name}] {verb}: {resolved_cmd}")
        if not cmd.console:
            for pipe, level in ((proc.stdout, "INFO"), (proc.stderr, "WARNING")):
                threading.Thread(
                    target=self._pipe_reader,
                    args=(pipe, cmd.name, level, exe),
                    daemon=True,
                ).start()
        threading.Thread(
            target=self._process_watcher,
            args=(session, proc),
            daemon=True,
        ).start()

    def _build_env(self, cmd: CommandEntry, bind_ip: str, bind_port: str) -> Dict[str, str]:
        """os.environ + env global + env de la commande (valeur vide = suppression)."""
        env = dict(os.environ)
        for layer in (self.global_env, cmd.env):
            for k, v in layer.items():
                v = resolve_text(v, self.global_vars, bind_ip, bind_port)
                if v:
                    env[k] = v
                else:
                    env.pop(k, None)
        return env

    def _spawn(self, cmd: CommandEntry, resolved_cmd: str, args: list,
               bind_ip: str, bind_port: str):
        env = self._build_env(cmd, bind_ip, bind_port)
        cwd = resolve_text(cmd.cwd, self.global_vars, bind_ip, bind_port) or None
        if cmd.console:
            if sys.platform == "win32":
                return popen_tracked(args, env=env, cwd=cwd,
                                     creationflags=subprocess.CREATE_NEW_CONSOLE)
            if sys.platform == "darwin":
                return self._launch_console_macos(resolved_cmd, env, cwd)
            return self._launch_console_linux(resolved_cmd, env, cwd)
        return popen_tracked(
            args,
            env=env,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    def _allocate_port(self) -> int:
        rmin, rmax = self._port_range
        used = {s.local_port for s in self._sessions.values()}
        candidates = [p for p in range(rmin, rmax + 1) if p not in used]
        random.shuffle(candidates)
        for port in candidates:
            try:
                probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                if sys.platform == "win32":
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind(("127.0.0.1", port))
                probe.close()
                return port
            except OSError:
                continue
        raise PortRangeExhaustedError(
            self.tr("Plage de ports épuisée ({}–{}). "
                    "Libérez des ressources ou élargissez la plage dans les paramètres."
                    ).format(rmin, rmax)
        )

    def _make_sentinel_script(self, resolved_cmd: str, env: Optional[Dict[str, str]] = None,
                              cwd: Optional[str] = None):
        """Crée un script shell temporaire avec fichier sentinelle pour macOS/Linux."""
        fd, sentinel = tempfile.mkstemp(prefix='proxytunnel_', suffix='.sentinel')
        os.close(fd)
        fd, script_path = tempfile.mkstemp(prefix='proxytunnel_', suffix='.sh')
        os.close(fd)
        # Le terminal émulé n'hérite pas de l'env/cwd du Popen : on les pose dans le script.
        setup = ""
        if env:
            setup += "".join(f"export {k}={shlex.quote(v)}\n"
                             for k, v in env.items() if os.environ.get(k) != v)
            setup += "".join(f"unset {k}\n" for k in os.environ if k not in env)
        if cwd:
            setup += f"cd {shlex.quote(cwd)}\n"
        with open(script_path, 'w') as f:
            f.write(
                f'#!/bin/bash\n'
                f'cleanup() {{ rm -f "{sentinel}" "{script_path}"; }}\n'
                f'trap cleanup EXIT\n'
                f'{setup}'
                f'{resolved_cmd}\n'
            )
        os.chmod(script_path, 0o700)
        return sentinel, script_path

    def _launch_console_macos(self, resolved_cmd: str, env=None, cwd=None) -> SentinelProcess:
        sentinel, script_path = self._make_sentinel_script(resolved_cmd, env, cwd)
        applescript = (
            'tell application "Terminal"\n'
            f'  do script "bash {script_path}"\n'
            '  activate\n'
            'end tell'
        )
        subprocess.Popen(['osascript', '-e', applescript])
        return SentinelProcess(sentinel)

    def _launch_console_linux(self, resolved_cmd: str, env=None, cwd=None) -> SentinelProcess:
        sentinel, script_path = self._make_sentinel_script(resolved_cmd, env, cwd)
        terminals = [
            ['xterm', '-e', 'bash', script_path],
            ['x-terminal-emulator', '-e', 'bash', script_path],
            ['konsole', '-e', 'bash', script_path],
            ['gnome-terminal', '--', 'bash', script_path],
            ['xfce4-terminal', '-e', f'bash {script_path}'],
        ]
        for term_args in terminals:
            if shutil.which(term_args[0]):
                subprocess.Popen(term_args)
                return SentinelProcess(sentinel)
        raise RuntimeError(
            self.tr("Aucun émulateur de terminal trouvé. "
                    "Installez xterm, gnome-terminal, konsole ou xfce4-terminal.")
        )

    def _teardown(self, command_name: str, only: Optional[TunnelSession] = None):
        """Ferme la session `command_name`. Avec `only`, seulement si c'est encore
        cette session (un watcher tardif ne doit pas fermer une nouvelle session)."""
        with self._lock:
            current = self._sessions.get(command_name)
            if current is None or (only is not None and current is not only):
                return
            session = self._sessions.pop(command_name)
        if session.forwarder:
            session.forwarder.stop()
            self.log_fn("INFO", f"[{command_name}] tunnel fermé")

    def _process_watcher(self, session: TunnelSession, proc):
        name = session.command_name
        popen = getattr(proc, "popen", None)
        if popen is not None:                      # JobProcess (Windows)
            popen.wait()
            if proc.poll() is None and not session.killed:
                self.log_fn("INFO", f"[{name}] processus lancé terminé (code {popen.returncode}) — "
                                    f"suivi des processus qu'il a ouverts ({proc.descendants_alive()})")
                proc.wait()                        # jusqu'à la fermeture du dernier descendant
        else:
            proc.wait()
        code = popen.returncode if popen is not None else proc.returncode
        lvl = "INFO" if code == 0 else "WARNING"
        self.log_fn(lvl, f"[{name}] processus terminé (code {code})")

        with self._lock:
            try:
                session._processes.remove(proc)
            except ValueError:
                pass
            remaining = len(session._processes)
            # Après « Tuer », les fenêtres d'un relais ne retiennent pas la session
            remaining_own = sum(1 for p in session._processes if not getattr(p, "relayed", False))

        if session.keep_alive and not session.killed:
            self.log_fn("INFO", f"[{name}] tunnel maintenu (keep_alive)")
            return
        if (remaining_own if session.killed else remaining) > 0:
            return
        with self._lock:
            still_current = self._sessions.get(name) is session
        if still_current:
            self._teardown(name, only=session)
            self.session_ended.emit(name)

    def _pipe_reader(self, pipe, command_name: str, level: str, exe: str):
        try:
            for line in pipe:
                line = line.rstrip("\n\r")
                if line:
                    self.log_fn(level, f"[{command_name}][{exe}] {line}")
        except Exception:
            pass

    def _kill_after_timeout(self, proc: subprocess.Popen, command_name: str):
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
                self.log_fn("WARNING", f"[{command_name}] tué de force (SIGKILL)")
            except Exception:
                pass
