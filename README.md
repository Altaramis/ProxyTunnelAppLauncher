<p align="center">
  <img src="logo.png" width="96" alt="ProxyTunnelAppLauncher logo"/>
</p>

# ProxyTunnelAppLauncher

🇬🇧 [English](#english) · 🇫🇷 [Français](#français)

License: GPL v3+  
Python 3.10+ · PyQt6 · PySocks

---

<a name="english"></a>
## English

### What it does

ProxyTunnelAppLauncher launches any application through a SOCKS5 tunnel — for software that has no built-in proxy option (RDP, SSH, VNC, custom tools, etc.).

Each command is configured with:
- a **target** (remote IP + port)
- a **SOCKS5 proxy** (named reusable profile)
- a **command template** using `{bind_ip}` and `{bind_port}` placeholders

When a command is launched, the app:
1. Allocates a **local port** (random within the configured range, or a fixed port if set)
2. Creates a **TCP tunnel**: `127.0.0.1:<port>` → `remote_target` via the SOCKS5 proxy
3. Resolves placeholders and **runs the command** (unless "start tunnel only" is enabled)
4. **Tears down the tunnel** automatically when the process exits

A command can also be launched **without a proxy** ("— No proxy —"): no tunnel is created and the program is run directly, with its own environment variables and working directory if needed.

**RDP example:**
```
Target   : 192.168.0.201 : 3389
Proxy    : My-SSH-Bastion (127.0.0.1:2222)
Command  : mstsc /v:{bind_ip}:{bind_port}

→ Tunnel created : 127.0.0.1:24731 → 192.168.0.201:3389 via 127.0.0.1:2222
→ Command run    : mstsc /v:127.0.0.1:24731
```

**SSH example (interactive console):**
```
Target   : 10.0.0.5 : 22
Proxy    : My-SSH-Bastion (127.0.0.1:2222)
Command  : ssh user@{bind_ip} -p {bind_port}  [✓ Interactive console]

→ Tunnel created : 127.0.0.1:27854 → 10.0.0.5:22 via 127.0.0.1:2222
→ SSH opens in its own console window
```

---

### Screenshot

<p align="center">
  <a href="docs/CAPTURES.md#english"><img src="docs/screenshots/overview_en.png" width="760" alt="Overview"></a>
</p>

<p align="center"><b><a href="docs/CAPTURES.md#english">📸 Screenshot tour →</a></b></p>

---

### Installation

```bash
# 1. Create the virtual environment and install dependencies (once)
python -m venv venv
# Windows :    venv\Scripts\pip install -r requirements.txt
# Linux/macOS : venv/bin/pip install -r requirements.txt

# 2a. Run with venv activation
# Windows :    venv\Scripts\activate
# Linux/macOS : source venv/bin/activate
python ProxyTunnelAppLauncher.py

# 2b. Run without activating (direct call)
# Windows :    venv\Scripts\python ProxyTunnelAppLauncher.py
# Linux/macOS : venv/bin/python ProxyTunnelAppLauncher.py
```

**Dependencies:**
- Python 3.10+
- PyQt6 >= 6.6.0
- PySocks >= 1.7.1

#### Don't trust pre-built binaries?

Windows, Linux, and macOS binaries are compiled automatically by GitHub Actions from this public repository — the workflow is visible in [`.github/workflows/build-release.yml`](.github/workflows/build-release.yml).

If you prefer not to run a pre-compiled binary, launch the app directly from the Python sources using the commands above. The code is licensed GPL v3+ — you can audit, modify, and redistribute it freely.

---

### Usage

```bash
# Via direct launcher
python ProxyTunnelAppLauncher.py

# Via Python module
python -m ProxyTunnelAppLauncher
```

---

### Interface overview

#### Main window

The central table lists all configured commands:

| Column | Description |
|--------|-------------|
| **Name** | Command label |
| **Status** | Running / Stopped, local port shown when active |
| **Target** | Remote `host:port` |
| **Proxy** | Associated proxy profile (red if not found) |
| **Actions** | Launch / Kill / Edit buttons |

All columns except **Actions** are **resizable** by dragging their border. Column order is fixed.

**Click a column header** to sort: ascending → descending → user order (drag-and-drop). Drag-and-drop reordering is disabled while a sort is active.

**Double-click** a stopped command to launch it directly.  
**Right-click** for: Launch, Kill, Edit, Duplicate, Change icon, Move to (group), Delete.

The **filter** field above the list narrows the display (name, target, proxy, group, command) in both views.

#### Groups

Applications can be organised into **groups and subgroups** (e.g. `Customers/ACME/Prod`):

- **New group** button, or right-click → *New group…* / *New subgroup…* (type `A/B` to create several levels at once)
- Assign a group in the command dialog (**Group** field, editable: typing a new name creates it) or via right-click → **Move to**
- **Drag and drop** an application onto a group (list or icon view) to move it; groups can also be dragged into another group or reordered
- Each group shows the number of **running / total** applications (subgroups included)
- Right-click a group: **Launch whole group**, **Kill whole group**, New application here, New subgroup, **Rename**, **Delete** (its applications and subgroups move up to the parent group), Expand / Collapse all
- The expanded / collapsed state is saved automatically (in `settings.json`)

#### Icons

Each application shows an **icon**:

- **Automatic** (default): icon of the executable named in the command (`mstsc.exe`, `firefox.exe`…), or a generic icon
- **Custom**: right-click → **Change icon…** or the **Icon** field of the command dialog. Icons can be read from **`.exe`, `.dll`, `.icl`** files (every icon they contain — shortcuts to `shell32.dll`, `imageres.dll`… on Windows), **`.ico`** files (largest size kept) and images (**png, svg, jpg, bmp, gif**)
- The chosen icon is stored **inside `configs.json`** (PNG, base64, max 128 px): it travels with Export / Import and does not depend on the source file

#### Icon view

**View ▾** (bottom right) switches between the **List**, an **Icons** "desktop" view and the **Explorer** view:

- One tile per application: icon + name; the **tooltip** shows status, local port, target, proxy, group and resolved command
- **Running**: green border, background and badge — **missing proxy**: red border — selection: highlight colour
- **Double-click** = launch / relaunch, **right-click** = same menu as the list, drag and drop to change group
- Three **group layouts** (View ▾ menu or Settings): **collapsible sections**, **tabs** (one per top-level group; hovering a tab while dragging opens it) or **side panel** (group tree + grid, with an *Include subgroups* option)
- Icon size: 32, 48, 64 or 96 px

#### Explorer view

A two-pane view combining the group tree and the running applications:

- **Left**: groups, subgroups and applications (icon + name) with a **status dot** — green = running, red = missing proxy, grey ring = stopped. A group shows a green dot only when it is **collapsed** and contains running applications
- **Right**: **only the running applications**, as **Icons** (tiles with tooltip) or as a **List** (name, status, target, proxy, group — no action buttons, no tree)
- **"Selected group only"** limits the right pane to the group selected on the left
- Double-click = launch / relaunch, right-click = same menus as the other views, drag and drop between groups in the tree
- The Icons / List choice and the option are remembered

#### Button bar

| Button | Function |
|--------|----------|
| **Add** | Create a new command (in the selected group) |
| **New group** | Create a group (in the selected group) |
| **Save** | Save the configuration to `configs.json` (**Ctrl+S**) — enabled when there are unsaved changes |
| **Reload** | Reload `configs.json` from disk, discarding unsaved changes |
| **Stop all** | Stop all active tunnels |
| **Export** | Save configuration to a JSON file |
| **Import** | Load configuration with conflict handling |
| **Variables** | Manage reusable global variables |
| **Proxies** | Manage SOCKS5 proxy profiles |
| **Settings** | Configure port range and log file |
| **Log** | Open the log window |

**View ▾** (List / Icons / Explorer, group layout, icon size, expand / collapse all) and a **theme selector** (System / Light / Dark) are available at the bottom right.

#### Saving the configuration

Changes (applications, groups, proxies) are kept in memory until you **save** them:

- **Save** button or **Ctrl+S**; unsaved changes are shown by a `*` in the window title and **"Unsaved changes"** in the status bar
- On exit, if there are unsaved changes: **Save / Don't save / Cancel** — nothing is written when nothing changed
- **Reload** discards unsaved changes and reloads `configs.json` (useful after a wrong move or a manual edit of the file)
- Each save keeps the previous version as **`configs.json.bak`**; the file is written atomically (never left half-written)
- If `configs.json` was modified outside the application since it was loaded, you are asked before it is overwritten
- If `configs.json` or `settings.json` cannot be read at startup, a warning is shown and the file is **never overwritten automatically**

Preferences (theme, view, variables, collapsed groups…) are saved automatically in `settings.json`.

---

### Command configuration

| Field | Description |
|-------|-------------|
| **Name** | Unique label shown in the table |
| **Group** | Group of the application (optional, `A/B` for a subgroup — created if missing) |
| **Icon** | Custom icon ("Choose…") or automatic icon |
| **Remote IP** | Target remote host |
| **Remote port** | Target remote port |
| **Local port** | Fixed local port (optional) — if unchecked, a random port from the configured range is used |
| **SOCKS5 proxy** | Proxy profile to use — **"— No proxy —"** launches the command directly, without a tunnel. The **"New…"** button creates a proxy profile without leaving the dialog |
| **Command** | Template with placeholders (see below). The **"Variables…"** button edits global variables without leaving the dialog |
| **Working directory** | Directory the command is started in (optional — launcher's directory if empty) |
| **Environment** | Environment variables for the application, one `KEY=value` per line (see below) |
| **Interactive console** | Opens the command in its own console window — useful for SSH, telnet |
| **Keep tunnel open** | Keeps the tunnel alive regardless of the command's lifetime — the tunnel stays active until "Kill" is clicked |
| **Start tunnel without launching the command** | On first "Launch", only the tunnel starts — use "Relaunch" to open the application. Implies "Keep tunnel open". |
| **Do not close the application on Kill** | Only the tunnel is stopped; the launched application keeps running |

#### Available placeholders

| Placeholder | Value |
|-------------|-------|
| `{bind_ip}` | Local tunnel IP (`127.0.0.1`) |
| `{bind_port}` | Automatically allocated local port |
| `{variable_name}` | Any global variable defined in **Variables** |

Without a proxy, `{bind_ip}` and `{bind_port}` take the **remote IP and port** values, so the same template works with or without a tunnel.

The editor provides **quick-insert buttons** and a **real-time resolved preview**.

#### Launching without a proxy

Select **"— No proxy —"** to run a program without any SOCKS5 connection (local tool, directly reachable host, etc.):

- No tunnel and no local port: the status shows **"Running (direct)"**
- The remote IP is optional; `{bind_ip}` / `{bind_port}` resolve to the remote IP / port
- Tunnel-only options (fixed local port, start tunnel without command, do not close on Kill) are disabled
- **"Keep tunnel open"** still allows several instances to be relaunched
- The status stays **"Running"** until the **last instance** is closed; with several instances, the status shows **"— N instances"**

#### Environment variables and working directory

The command is run without a shell, so a `VAR=value command` prefix does not work. Use the **Environment** field instead, one `KEY=value` per line (`#` = comment):

```
DISPLAY={localhost}:0.0
XAUTHORITY=C:\Users\me\.Xauthority
```

- Values and the working directory accept `{bind_ip}`, `{bind_port}` and global variables
- Merge order (last wins): launcher environment → **global environment** (Settings) → command environment
- An empty value (`KEY=`) **removes** the inherited variable
- Typical use: `ssh -Y` with X11 forwarding to a local X server (VcXsrv, Xming…) via `DISPLAY`

#### Launchers that hand over to another process (Windows)

Some programs open their real window in another process and exit immediately — for example
**mintty** (Git for Windows terminal) or a browser launcher. On Windows, every launch is tracked
with all the processes it opens (Windows *Job Object*): the application stays **"Running"** while
the window is open, even without a proxy, and the number of instances is accurate.

**"Kill"** stops the tunnel and the tracking but does **not** close windows opened this way
(terminal, browser…), so that a whole browser is never closed by accident.

A program that only hands the request over to an **already open** window (e.g. Firefox already
running) cannot be tracked: its status ends right away.

#### Keep tunnel open

Some commands — typically a web browser or any program that hands off to an already-running process — exit immediately after launch, which would normally close the tunnel before any connection is made.

Enabling **"Keep tunnel open"** prevents this:

- The tunnel **stays in "Running" state** regardless of the process lifetime
- The **"Launch"** button becomes **"Relaunch"** when the tunnel is active, allowing the command to be run again without recreating the tunnel (same port is reused)
- Only the **"Kill"** button closes the tunnel
- **Double-click** and the **right-click menu** also allow relaunching the command

#### Start tunnel without launching the command

Useful when the application is already open (e.g. a browser with the page loaded) and only the tunnel needs to be (re)started — no new window should open.

- **First "Launch"**: only the tunnel starts, no command is executed
- **"Relaunch"**: executes the command (opens the application)
- Combines naturally with a **fixed local port**: the browser always finds the tunnel on the same port
- Automatically implies **"Keep tunnel open"**

#### Do not close the application on Kill

When enabled, clicking **"Kill"** stops only the tunnel (forwarder). The launched process — browser, SSH session, etc. — keeps running untouched.

---

### SOCKS5 proxy profiles

Each profile contains:
- **Name** — reusable identifier across commands
- **Host / Port** — SOCKS5 server address
- **User / Password** — optional authentication
- **"Test" button** — verifies TCP connectivity to the proxy in real time

Profiles are shared across all commands. **Renaming** a profile automatically propagates to all commands using it.

---

### Global variables

Variables let you factor out common values used in command templates.

Default variables:

| Variable | Value |
|----------|-------|
| `{localhost}` | `127.0.0.1` |
| `{ssh_port}` | `22` |
| `{rdp_port}` | `3389` |

Variables can be nested (resolved up to 5 passes).
They can also be edited directly from the command dialog (**"Variables…"** button).

---

### Import / Export

Export saves all proxies, groups and commands (icons included) to a JSON file.

Import automatically detects conflicts:
- **New** → will be added
- **Identical** → skipped (already up to date)
- **Conflict** → per-row choice: Overwrite or Ignore

---

### Settings

#### Display
View (List / Icons / Explorer), group layout in icon view (sections / tabs / side panel) and icon size.

#### Local port range
Range within which local ports are **randomly** allocated to each tunnel.  
Default: `20000 – 30000`.

#### Log file
Enables writing logs to a rotating file (`ProxyTunnelAppLauncher.log` by default).  
Configurable: max size (MB) and rotation count.  
Default log level: **INFO** (DEBUG messages are not written to the file).

#### Global environment
Environment variables (`KEY=value`, one per line) applied to **all** commands. A command's own environment takes precedence.

---

### Configuration files

Files are created automatically in the **working directory** on first run.

> ⚠️ These files may contain addresses and passwords. They are excluded from the git repository by `.gitignore`.

#### `configs.json`
Stores proxy profiles, groups and commands. Written only when you save (button, Ctrl+S, or on exit after confirmation); the previous version is kept as `configs.json.bak`.

```json
{
  "port_range": [20000, 30000],
  "proxies": [
    {
      "name": "My-Bastion",
      "host": "127.0.0.1",
      "port": 2222,
      "user": null,
      "password": null
    }
  ],
  "groups": [
    { "path": "Servers", "order": 0 },
    { "path": "Servers/Windows", "order": 0 }
  ],
  "commands": [
    {
      "name": "RDP Server",
      "target_host": "192.168.0.201",
      "target_port": 3389,
      "proxy": "My-Bastion",
      "command": "mstsc /v:{bind_ip}:{bind_port}",
      "order": 0,
      "console": false,
      "keep_alive": false,
      "local_port": null,
      "keep_app_on_kill": false,
      "no_auto_cmd": false,
      "env": {},
      "cwd": "",
      "group": "Servers/Windows",
      "icon": ""
    }
  ]
}
```

#### `settings.json`
Stores preferences, global variables and collapsed groups. Saved automatically whenever a preference changes.

```json
{
  "collapsed_groups": [],
  "view_mode": "list",
  "icon_layout": "sections",
  "icon_size": 48,
  "sidebar_include_sub": true,
  "explorer_right": "icons",
  "explorer_group_only": false,
  "theme": "Système",
  "log_file_enabled": false,
  "log_file_path": "ProxyTunnelAppLauncher.log",
  "log_file_max_mb": 5,
  "log_file_backup_count": 3,
  "variables": {
    "localhost": "127.0.0.1",
    "ssh_port": "22",
    "rdp_port": "3389"
  },
  "env": {}
}
```

---

### macOS — First launch

The app is not signed with a paid Apple certificate. macOS blocks it on first run.

**Method 1 — System Settings (no Terminal)**

1. Try to open `ProxyTunnelAppLauncher` (launch is blocked)
2. Open **System Settings → Privacy & Security**
3. Scroll down → a message *"ProxyTunnelAppLauncher was blocked"* appears
4. Click **"Allow Anyway"**
5. Reopen the app → confirm with **"Open Anyway"**

**Method 2 — Terminal**

```bash
xattr -dr com.apple.quarantine /path/to/ProxyTunnelAppLauncher
```
Then double-click normally.

---

### Building with Nuitka

**Windows:**

```batch
pip install --upgrade wheel setuptools nuitka

.\venv_win\Scripts\python.exe -m nuitka --onefile --remove-output --standalone ^
  --enable-plugin=pyqt6 --windows-console-mode=disable ^
  --windows-icon-from-ico=logo.ico ^
  --include-data-files=logo.ico=logo.ico ^
  --include-data-dir=translations=translations ^
  ProxyTunnelAppLauncher.py
```

**Linux:**

```bash
python -m nuitka --onefile --remove-output --standalone \
  --enable-plugin=pyqt6 \
  --include-data-files=logo.png=logo.png \
  --include-data-dir=translations=translations \
  ProxyTunnelAppLauncher.py
```

**macOS:**

```bash
python -m nuitka --onefile --remove-output --standalone \
  --enable-plugin=pyqt6 \
  --macos-create-app-bundle \
  --macos-app-icon=logo.png \
  --include-data-files=logo.png=logo.png \
  --include-data-dir=translations=translations \
  ProxyTunnelAppLauncher.py
```

Produces a standalone `ProxyTunnelAppLauncher` (or `.exe`) binary.  
`configs.json` and `settings.json` are read from the **current directory** at runtime, not bundled.

---

### Project structure

```
ProxyTunnelAppLauncher/
    __main__.py              # Entry point (python -m ProxyTunnelAppLauncher)
    models.py                # ProxyProfile, CommandEntry, AppConfig, AppSettings
    forwarder.py             # SimpleForwarder — TCP tunnel via SOCKS5
    tunnel_manager.py        # TunnelManager — tunnel and process lifecycle
    config_io.py             # Read / write configs.json
    settings_io.py           # Read / write settings.json
    win_process.py           # Windows: tracking of launched process trees (Job Objects)
    icon_utils.py            # Icon extraction and base64 encoding
    ui/
        main_window.py       # Main window (views controller, menus, groups)
        tree_delegate.py     # Table visual renderer
        log_window.py        # Log window
        views/
            list_view.py     # List view (tree with groups)
            icon_view.py     # Icon view (tiles, sections / tabs / side panel)
            explorer_view.py # Explorer view (group tree + running applications)
        dialogs/
            command_dialog.py    # Create / edit a command
            icon_picker_dialog.py # Icon picker (exe / dll / ico / images)
            proxy_dialog.py      # Manage proxy profiles
            variables_dialog.py  # Manage global variables
            settings_dialog.py   # Settings (ports, logs, theme)
            import_dialog.py     # Import with conflict handling
ProxyTunnelAppLauncher.py    # Direct launcher
docs/                        # Screenshot tour (CAPTURES.md + screenshots/)
requirements.txt
```

---

### License compliance

This project is licensed under the **GNU GPL v3 or later**.

| Library | License | GPL v3 compatible |
|---------|---------|:-----------------:|
| PySocks >= 1.7.1 | BSD 3-Clause | ✓ |
| PyQt6 >= 6.6.0 | GPL v3 (Riverbank Computing) | ✓ |
| Python standard library | PSF License | ✓ |

---

### Contributing

Contributions are welcome!

1. Fork the repository
2. Create a branch: `git checkout -b feature/my-feature`
3. Commit your changes
4. Open a Pull Request

Please report bugs and suggestions via [GitHub Issues](../../issues).  
All contributions must be compatible with the GPL v3+ license.

---

### Project history

Following a career reorientation — from hosted platform administration to application development for system administration, operations, and automation — I wanted to fill a gap in practical tooling: existing alternatives were either absent or paid without being truly ergonomic.

This project also has a formative purpose: practicing the development of complex applications with a graphical interface. Python was the natural choice, as it's the language I use daily.

From the start, I wanted a cross-platform tool, targeting primarily Windows and Linux (macOS should work too).

The program started with SOCKS5 forwarding management and a Tkinter interface. The original code was functional but minimal — and Tkinter doesn't make ergonomics easy. I then improved the interface progressively, first with a local AI and manual tweaks. It was sufficient for my own use, without being truly polished.

I recently subscribed to an Anthropic Pro account to deepen my work on the code architecture, and chose this project as the testing ground. The entire interface was rewritten in **PyQt6** with the help of [Claude](https://claude.ai), replacing Tkinter with something far more modern and ergonomic. The application is today much more accessible and better structured — which led me to make it public.

---

<a name="français"></a>
## Français

### Principe

ProxyTunnelAppLauncher lance n'importe quelle application via un tunnel SOCKS5, pour les logiciels qui ne disposent pas d'option proxy native (RDP, SSH, VNC, etc.).

Chaque commande est configurée avec :
- une **cible** (IP distante + port)
- un **proxy SOCKS5** (profil nommé réutilisable)
- une **commande** à exécuter, avec les placeholders `{bind_ip}` et `{bind_port}`

Au lancement d'une commande, l'application :
1. Alloue un **port local** (aléatoire dans la plage configurée, ou fixe si défini)
2. Crée un **tunnel TCP** : `127.0.0.1:<port>` → `cible_distante` via le proxy SOCKS5
3. Résout les placeholders et **exécute la commande** (sauf si "démarrage sans commande" est activé)
4. **Détruit le tunnel** automatiquement quand le processus se termine

Une commande peut aussi être lancée **sans proxy** (« — Aucun proxy — ») : aucun tunnel n'est créé et le programme est lancé directement, avec ses propres variables d'environnement et son dossier de travail si besoin.

**Exemple RDP :**
```
Cible    : 192.168.0.201 : 3389
Proxy    : Mon-Bastion-SSH (127.0.0.1:2222)
Commande : mstsc /v:{bind_ip}:{bind_port}

→ Tunnel créé  : 127.0.0.1:24731 → 192.168.0.201:3389 via 127.0.0.1:2222
→ Commande lancée : mstsc /v:127.0.0.1:24731
```

**Exemple SSH (mode console) :**
```
Cible    : 10.0.0.5 : 22
Proxy    : Mon-Bastion-SSH (127.0.0.1:2222)
Commande : ssh user@{bind_ip} -p {bind_port}  [✓ Console interactive]

→ Tunnel créé  : 127.0.0.1:27854 → 10.0.0.5:22 via 127.0.0.1:2222
→ SSH s'ouvre dans sa propre fenêtre console
```

---

### Capture d'écran

<p align="center">
  <a href="docs/CAPTURES.md#français"><img src="docs/screenshots/overview_fr.png" width="760" alt="Aperçu"></a>
</p>

<p align="center"><b><a href="docs/CAPTURES.md#français">📸 Visite guidée en images →</a></b></p>

---

### Installation

```bash
# 1. Créer le venv et installer les dépendances (une seule fois)
python -m venv venv
# Windows :    venv\Scripts\pip install -r requirements.txt
# Linux/macOS : venv/bin/pip install -r requirements.txt

# 2a. Lancer avec activation du venv
# Windows :    venv\Scripts\activate
# Linux/macOS : source venv/bin/activate
python ProxyTunnelAppLauncher.py

# 2b. Lancer sans activation (appel direct)
# Windows :    venv\Scripts\python ProxyTunnelAppLauncher.py
# Linux/macOS : venv/bin/python ProxyTunnelAppLauncher.py
```

**Dépendances :**
- Python 3.10+
- PyQt6 >= 6.6.0
- PySocks >= 1.7.1

#### Confiance limitée dans le build ?

Les binaires Windows, Linux et macOS sont compilés automatiquement par GitHub Actions à partir de ce dépôt public — le workflow est visible dans [`.github/workflows/build-release.yml`](.github/workflows/build-release.yml).

Si vous préférez ne pas exécuter un binaire pré-compilé, vous pouvez lancer l'application directement depuis les sources Python avec les commandes ci-dessus. Le code est sous licence GPL v3+ — vous pouvez l'auditer, le modifier et le redistribuer librement.

---

### Lancement

```bash
# Via le lanceur direct
python ProxyTunnelAppLauncher.py

# Via le module Python
python -m ProxyTunnelAppLauncher
```

---

### Interface

#### Fenêtre principale

Le tableau central liste toutes les commandes configurées avec les colonnes :

| Colonne | Description |
|---------|-------------|
| **Nom** | Label de la commande |
| **Statut** | En cours / Arrêté, port local affiché si actif |
| **Cible** | `host:port` distant |
| **Proxy** | Profil proxy associé (en rouge si introuvable) |
| **Actions** | Boutons Lancer / Tuer / Modifier |

Toutes les colonnes sauf **Actions** sont **redimensionnables** par glisser-déposer sur leur bord. L'ordre des colonnes est fixe.

**Cliquer sur un en-tête de colonne** pour trier : ascendant → descendant → ordre utilisateur (drag-and-drop). Le réordonnancement par glisser-déposer est désactivé pendant un tri actif.

**Double-clic** sur une commande arrêtée pour la lancer directement.  
**Clic droit** pour accéder à : Lancer, Tuer, Modifier, Dupliquer, Changer l'icône, Déplacer vers (groupe), Supprimer.

Le champ **Filtrer** au-dessus de la liste restreint l'affichage (nom, cible, proxy, groupe, commande) dans les deux vues.

#### Groupes

Les applications peuvent être rangées dans des **groupes et sous-groupes** (ex : `Clients/ACME/Prod`) :

- Bouton **Nouveau groupe**, ou clic droit → *Nouveau groupe…* / *Nouveau sous-groupe…* (saisir `A/B` crée plusieurs niveaux d'un coup)
- Groupe choisi dans le dialogue de commande (champ **Groupe**, éditable : un nouveau nom crée le groupe) ou par clic droit → **Déplacer vers**
- **Glisser-déposer** une application sur un groupe (vue liste ou icônes) pour la déplacer ; les groupes peuvent aussi être glissés dans un autre groupe ou réordonnés
- Chaque groupe affiche le nombre d'applications **actives / total** (sous-groupes inclus)
- Clic droit sur un groupe : **Lancer tout le groupe**, **Tuer tout le groupe**, Nouvelle application ici, Nouveau sous-groupe, **Renommer**, **Supprimer** (ses applications et sous-groupes remontent dans le groupe parent), Tout déplier / replier
- L'état déplié / replié est conservé automatiquement (dans `settings.json`)

#### Icônes

Chaque application affiche une **icône** :

- **Automatique** (par défaut) : icône de l'exécutable de la commande (`mstsc.exe`, `firefox.exe`…), sinon icône générique
- **Personnalisée** : clic droit → **Changer l'icône…** ou champ **Icône** du dialogue de commande. Les icônes peuvent être lues dans les fichiers **`.exe`, `.dll`, `.icl`** (toutes les icônes qu'ils contiennent — raccourcis vers `shell32.dll`, `imageres.dll`… sous Windows), les **`.ico`** (plus grande taille retenue) et les images (**png, svg, jpg, bmp, gif**)
- L'icône choisie est enregistrée **dans `configs.json`** (PNG en base64, 128 px max) : elle suit l'Export / Import et ne dépend plus du fichier source

#### Vue icônes

**Vue ▾** (en bas à droite) bascule entre la **Liste**, une vue **Icônes** façon bureau et la vue **Explorateur** :

- Une tuile par application : icône + nom ; l'**infobulle** affiche statut, port local, cible, proxy, groupe et commande résolue
- **En cours** : liseré, fond et pastille verts — **proxy manquant** : liseré rouge — sélection : couleur de surbrillance
- **Double-clic** = lancer / relancer, **clic droit** = même menu que la liste, glisser-déposer pour changer de groupe
- Trois **dispositions des groupes** (menu Vue ▾ ou Paramètres) : **sections repliables**, **onglets** (un par groupe de 1er niveau ; survoler un onglet pendant un glisser l'ouvre) ou **panneau latéral** (arbre des groupes + grille, option *Inclure les sous-groupes*)
- Taille des icônes : 32, 48, 64 ou 96 px

#### Vue Explorateur

Une vue en deux panneaux qui réunit l'arborescence des groupes et les applications en cours :

- **À gauche** : groupes, sous-groupes et applications (icône + nom) avec une **pastille d'état** — verte = en cours, rouge = proxy manquant, anneau gris = arrêtée. Un groupe n'affiche une pastille verte que s'il est **replié** et contient des applications en cours
- **À droite** : **uniquement les applications en cours**, en **Icônes** (tuiles avec infobulle) ou en **Liste** (nom, statut, cible, proxy, groupe — sans boutons d'action ni arborescence)
- **« Groupe sélectionné uniquement »** limite le panneau droit au groupe choisi à gauche
- Double-clic = lancer / relancer, clic droit = mêmes menus que les autres vues, glisser-déposer entre groupes dans l'arbre
- Le choix Icônes / Liste et l'option sont mémorisés

#### Barre de boutons

| Bouton | Fonction |
|--------|----------|
| **Ajouter** | Créer une nouvelle commande (dans le groupe sélectionné) |
| **Nouveau groupe** | Créer un groupe (dans le groupe sélectionné) |
| **Enregistrer** | Enregistrer la configuration dans `configs.json` (**Ctrl+S**) — actif quand il y a des modifications non enregistrées |
| **Recharger** | Recharger `configs.json` depuis le disque, en abandonnant les modifications non enregistrées |
| **Tout arrêter** | Arrêter tous les tunnels actifs |
| **Exporter** | Sauvegarder la configuration dans un fichier JSON |
| **Importer** | Charger une configuration avec gestion des conflits |
| **Variables** | Gérer les variables globales réutilisables |
| **Proxies** | Gérer les profils proxy SOCKS5 |
| **Paramètres** | Configurer la plage de ports et le journal |
| **Journal** | Ouvrir la fenêtre de logs |

Le menu **Vue ▾** (Liste / Icônes / Explorateur, disposition des groupes, taille des icônes, tout déplier / replier) et un sélecteur de **thème** (Système / Clair / Sombre) sont disponibles en bas à droite.

#### Enregistrement de la configuration

Les modifications (applications, groupes, proxies) restent en mémoire jusqu'à ce qu'elles soient **enregistrées** :

- Bouton **Enregistrer** ou **Ctrl+S** ; les modifications non enregistrées sont signalées par un `*` dans le titre de la fenêtre et **« Modifications non enregistrées »** dans la barre d'état
- À la sortie, s'il y a des modifications : **Enregistrer / Ne pas enregistrer / Annuler** — rien n'est écrit si rien n'a changé
- **Recharger** abandonne les modifications non enregistrées et relit `configs.json` (utile après une mauvaise manipulation ou une modification manuelle du fichier)
- Chaque enregistrement conserve la version précédente dans **`configs.json.bak`** ; l'écriture est atomique (le fichier n'est jamais laissé à moitié écrit)
- Si `configs.json` a été modifié en dehors de l'application depuis son chargement, une confirmation est demandée avant de l'écraser
- Si `configs.json` ou `settings.json` est illisible au démarrage, un avertissement s'affiche et le fichier n'est **jamais écrasé automatiquement**

Les préférences (thème, vue, variables, groupes repliés…) sont enregistrées automatiquement dans `settings.json`.

---

### Configuration d'une commande

| Champ | Description |
|-------|-------------|
| **Nom** | Label unique affiché dans le tableau |
| **Groupe** | Groupe de l'application (optionnel, `A/B` pour un sous-groupe — créé s'il n'existe pas) |
| **Icône** | Icône personnalisée (« Choisir… ») ou automatique |
| **IP distante** | Hôte cible distant |
| **Port distant** | Port cible distant |
| **Port local** | Port local fixe (optionnel) — si décoché, un port aléatoire de la plage configurée est utilisé |
| **Proxy SOCKS5** | Profil proxy à utiliser — **« — Aucun proxy — »** lance la commande directement, sans tunnel. Le bouton **« Nouveau… »** crée un profil proxy sans quitter le dialogue |
| **Commande** | Template avec placeholders (voir ci-dessous). Le bouton **« Variables… »** modifie les variables globales sans quitter le dialogue |
| **Dossier de travail** | Dossier dans lequel la commande est lancée (optionnel — dossier du lanceur si vide) |
| **Environnement** | Variables d'environnement de l'application, une ligne `CLE=valeur` (voir ci-dessous) |
| **Console interactive** | Ouvre la commande dans sa propre fenêtre console — utile pour SSH, telnet |
| **Maintenir le tunnel ouvert** | Garde le tunnel actif indépendamment de la durée de vie de la commande — l'arrêt se fait uniquement via "Tuer" |
| **Démarrer le tunnel sans lancer la commande** | Au premier "Lancer", seul le tunnel démarre — utiliser "Relancer" pour ouvrir l'application. Implique "Maintenir le tunnel ouvert". |
| **Ne pas fermer l'application au Tuer** | Seul le tunnel est arrêté ; l'application lancée continue de tourner |

#### Placeholders disponibles dans la commande

| Placeholder | Valeur |
|-------------|--------|
| `{bind_ip}` | IP locale du tunnel (`127.0.0.1`) |
| `{bind_port}` | Port local alloué automatiquement |
| `{nom_variable}` | Toute variable globale définie dans **Variables** |

Sans proxy, `{bind_ip}` et `{bind_port}` valent l'**IP et le port distants** : le même template fonctionne avec ou sans tunnel.

L'éditeur propose des **boutons d'insertion rapide** et un **aperçu résolu** en temps réel.

#### Lancement sans proxy

Choisir **« — Aucun proxy — »** pour lancer un programme sans connexion SOCKS5 (outil local, hôte joignable directement, etc.) :

- Pas de tunnel ni de port local : le statut affiche **« En cours (direct) »**
- L'IP distante est facultative ; `{bind_ip}` / `{bind_port}` valent l'IP / le port distants
- Les options propres au tunnel (port local fixe, démarrage sans commande, ne pas fermer au Tuer) sont désactivées
- **« Maintenir le tunnel ouvert »** permet toujours de relancer plusieurs instances
- Le statut reste **« En cours »** jusqu'à la fermeture de la **dernière instance** ; avec plusieurs instances, le statut affiche **« — N instances »**

#### Variables d'environnement et dossier de travail

La commande est lancée sans shell : un préfixe `VAR=valeur commande` ne fonctionne pas. Utiliser le champ **Environnement**, une ligne `CLE=valeur` (`#` = commentaire) :

```
DISPLAY={localhost}:0.0
XAUTHORITY=C:\Users\moi\.Xauthority
```

- Les valeurs et le dossier de travail acceptent `{bind_ip}`, `{bind_port}` et les variables globales
- Ordre de fusion (le dernier gagne) : environnement du lanceur → **environnement global** (Paramètres) → environnement de la commande
- Une valeur vide (`CLE=`) **supprime** la variable héritée
- Cas typique : `ssh -Y` avec X11 forwarding vers un serveur X local (VcXsrv, Xming…) via `DISPLAY`

#### Programmes qui passent la main à un autre processus (Windows)

Certains programmes ouvrent leur vraie fenêtre dans un autre processus et se terminent aussitôt —
par exemple **mintty** (terminal de Git for Windows) ou un lanceur de navigateur. Sous Windows,
chaque lancement est suivi avec tous les processus qu'il ouvre (*Job Object* Windows) :
l'application reste **« En cours »** tant que la fenêtre est ouverte, même sans proxy, et le
nombre d'instances est juste.

**« Tuer »** arrête le tunnel et le suivi mais ne ferme **pas** les fenêtres ouvertes de cette
façon (terminal, navigateur…), pour ne jamais fermer tout un navigateur par erreur.

Un programme qui transmet seulement la demande à une fenêtre **déjà ouverte** (ex : Firefox déjà
lancé) ne peut pas être suivi : son statut se termine aussitôt.

#### Maintenir le tunnel ouvert

Certaines commandes — typiquement un navigateur web ou tout programme qui transfère
la main à un processus déjà en cours — se terminent immédiatement après le lancement,
ce qui fermerait normalement le tunnel avant toute connexion réelle.

Activer **"Maintenir le tunnel ouvert"** empêche ce comportement :

- Le tunnel **reste en état "En cours"** quelle que soit la durée de vie du processus
- Le bouton **"Lancer"** devient **"Relancer"** quand le tunnel est actif, permettant
  de relancer la commande sans recréer le tunnel (même port réutilisé)
- Seul le bouton **"Tuer"** ferme le tunnel
- Le **double-clic** et le **menu contextuel** permettent aussi de relancer la commande

#### Démarrer le tunnel sans lancer la commande

Utile quand l'application est déjà ouverte (ex : navigateur avec la page chargée) et
que seul le tunnel doit être (re)démarré — sans ouvrir une nouvelle fenêtre.

- **Premier "Lancer"** : seul le tunnel démarre, aucune commande n'est exécutée
- **"Relancer"** : exécute la commande (ouvre l'application)
- Se combine naturellement avec un **port local fixe** : le navigateur retrouve toujours
  le tunnel sur le même port
- Implique automatiquement **"Maintenir le tunnel ouvert"**

#### Ne pas fermer l'application au Tuer

Quand cette option est activée, cliquer sur **"Tuer"** arrête uniquement le tunnel
(forwarder). Le processus lancé — navigateur, session SSH, etc. — continue de tourner.

---

### Profils proxy SOCKS5

Chaque profil contient :
- **Nom** — identifiant réutilisable dans les commandes
- **Host / Port** — adresse du serveur SOCKS5
- **Utilisateur / Mot de passe** — authentification optionnelle
- **Bouton "Tester"** — vérifie la connectivité TCP vers le proxy en temps réel

Les profils sont partagés entre toutes les commandes. Un **renommage** de profil se répercute automatiquement sur toutes les commandes qui l'utilisent.

---

### Variables globales

Les variables permettent de factoriser des valeurs communes utilisées dans les templates de commandes.

Variables par défaut :

| Variable | Valeur |
|----------|--------|
| `{localhost}` | `127.0.0.1` |
| `{ssh_port}` | `22` |
| `{rdp_port}` | `3389` |

Les variables peuvent être imbriquées (résolution jusqu'à 5 passes).
Elles sont aussi modifiables directement depuis le dialogue de commande (bouton **« Variables… »**).

---

### Import / Export

L'export sauvegarde l'intégralité des proxies, groupes et commandes (icônes comprises) dans un fichier JSON.

L'import détecte automatiquement les conflits :
- **Nouveau** → sera ajouté
- **Identique** → ignoré (déjà à jour)
- **Conflit** → choix par ligne : Écraser ou Ignorer

---

### Paramètres

#### Affichage
Vue (Liste / Icônes / Explorateur), disposition des groupes en vue icônes (sections / onglets / panneau latéral) et taille des icônes.

#### Plage de ports locaux
Plage dans laquelle les ports locaux sont alloués **aléatoirement** à chaque tunnel.
Par défaut : `20000 – 30000`.

#### Journal fichier
Active l'écriture des logs dans un fichier rotatif (`ProxyTunnelAppLauncher.log` par défaut).
Configurable : taille max (Mo) et nombre de fichiers de rotation.  
Niveau par défaut : **INFO** (les messages DEBUG ne sont pas écrits dans le fichier).

#### Environnement global
Variables d'environnement (`CLE=valeur`, une par ligne) appliquées à **toutes** les commandes. L'environnement propre à une commande est prioritaire.

---

### Fichiers de configuration

Les fichiers sont créés automatiquement dans le **répertoire de travail** au premier lancement.

> ⚠️ Ces fichiers peuvent contenir des adresses et mots de passe. Ils sont exclus du dépôt git par `.gitignore`.

#### `configs.json`
Stocke les profils proxy, les groupes et les commandes. Écrit uniquement à l'enregistrement (bouton, Ctrl+S, ou à la sortie après confirmation) ; la version précédente est conservée dans `configs.json.bak`.

```json
{
  "port_range": [20000, 30000],
  "proxies": [
    {
      "name": "Mon-Bastion",
      "host": "127.0.0.1",
      "port": 2222,
      "user": null,
      "password": null
    }
  ],
  "groups": [
    { "path": "Serveurs", "order": 0 },
    { "path": "Serveurs/Windows", "order": 0 }
  ],
  "commands": [
    {
      "name": "Serveur RDP",
      "target_host": "192.168.0.201",
      "target_port": 3389,
      "proxy": "Mon-Bastion",
      "command": "mstsc /v:{bind_ip}:{bind_port}",
      "order": 0,
      "console": false,
      "keep_alive": false,
      "local_port": null,
      "keep_app_on_kill": false,
      "no_auto_cmd": false,
      "env": {},
      "cwd": "",
      "group": "Serveurs/Windows",
      "icon": ""
    }
  ]
}
```

#### `settings.json`
Stocke les préférences, les variables globales et les groupes repliés. Enregistré automatiquement à chaque changement de préférence.

```json
{
  "collapsed_groups": [],
  "view_mode": "list",
  "icon_layout": "sections",
  "icon_size": 48,
  "sidebar_include_sub": true,
  "explorer_right": "icons",
  "explorer_group_only": false,
  "theme": "Système",
  "log_file_enabled": false,
  "log_file_path": "ProxyTunnelAppLauncher.log",
  "log_file_max_mb": 5,
  "log_file_backup_count": 3,
  "variables": {
    "localhost": "127.0.0.1",
    "ssh_port": "22",
    "rdp_port": "3389"
  },
  "env": {}
}
```

---

### macOS — Premier lancement

L'application n'est pas signée avec un certificat Apple payant. macOS bloque son exécution au premier lancement.

**Méthode 1 — Réglages Système (sans Terminal)**

1. Tenter d'ouvrir `ProxyTunnelAppLauncher` (le lancement est bloqué)
2. Ouvrir **Réglages Système → Confidentialité et sécurité**
3. Faire défiler vers le bas → un message *"ProxyTunnelAppLauncher a été bloqué"* apparaît
4. Cliquer **"Autoriser quand même"**
5. Rouvrir l'application → confirmer avec **"Ouvrir quand même"**

**Méthode 2 — Terminal**

```bash
xattr -dr com.apple.quarantine /chemin/vers/ProxyTunnelAppLauncher
```
Puis double-cliquer normalement.

---

### Compilation en exécutable (Nuitka)

**Windows :**

```batch
pip install --upgrade wheel setuptools nuitka

.\venv_win\Scripts\python.exe -m nuitka --onefile --remove-output --standalone ^
  --enable-plugin=pyqt6 --windows-console-mode=disable ^
  --windows-icon-from-ico=logo.ico ^
  --include-data-files=logo.ico=logo.ico ^
  --include-data-dir=translations=translations ^
  ProxyTunnelAppLauncher.py
```

**Linux :**

```bash
python -m nuitka --onefile --remove-output --standalone \
  --enable-plugin=pyqt6 \
  --include-data-files=logo.png=logo.png \
  --include-data-dir=translations=translations \
  ProxyTunnelAppLauncher.py
```

**macOS :**

```bash
python -m nuitka --onefile --remove-output --standalone \
  --enable-plugin=pyqt6 \
  --macos-create-app-bundle \
  --macos-app-icon=logo.png \
  --include-data-files=logo.png=logo.png \
  --include-data-dir=translations=translations \
  ProxyTunnelAppLauncher.py
```

Produit un binaire autonome `ProxyTunnelAppLauncher` (ou `.exe`).  
`configs.json` et `settings.json` sont lus dans le **répertoire courant** à l'exécution, non inclus dans le binaire.

---

### Structure du projet

```
ProxyTunnelAppLauncher/
    __main__.py              # Point d'entrée (python -m ProxyTunnelAppLauncher)
    models.py                # ProxyProfile, CommandEntry, AppConfig, AppSettings
    forwarder.py             # SimpleForwarder — tunnel TCP via SOCKS5
    tunnel_manager.py        # TunnelManager — cycle de vie des tunnels et processus
    config_io.py             # Lecture / écriture de configs.json
    settings_io.py           # Lecture / écriture de settings.json
    win_process.py           # Windows : suivi des arbres de processus lancés (Job Objects)
    icon_utils.py            # Extraction d'icônes et encodage base64
    ui/
        main_window.py       # Fenêtre principale (contrôleur des vues, menus, groupes)
        tree_delegate.py     # Rendu visuel du tableau
        log_window.py        # Fenêtre journal
        views/
            list_view.py     # Vue liste (arbre avec groupes)
            icon_view.py     # Vue icônes (tuiles, sections / onglets / panneau latéral)
            explorer_view.py # Vue Explorateur (arbre des groupes + applications en cours)
        dialogs/
            command_dialog.py    # Créer / modifier une commande
            icon_picker_dialog.py # Choix d'icône (exe / dll / ico / images)
            proxy_dialog.py      # Gérer les profils proxy
            variables_dialog.py  # Gérer les variables globales
            settings_dialog.py   # Paramètres (ports, logs, thème)
            import_dialog.py     # Import avec gestion des conflits
ProxyTunnelAppLauncher.py    # Lanceur direct
docs/                        # Visite guidée en images (CAPTURES.md + screenshots/)
requirements.txt
```

---

### Conformité licence GPL v3

Ce projet est distribué sous licence **GNU GPL v3 ou ultérieure**.

| Bibliothèque | Licence | Compatible GPL v3 |
|--------------|---------|:-----------------:|
| PySocks >= 1.7.1 | BSD 3-Clause | ✓ |
| PyQt6 >= 6.6.0 | GPL v3 (Riverbank Computing) | ✓ |
| Bibliothèque standard Python | Licence PSF | ✓ |

---

### Contribuer

Les contributions sont les bienvenues !

1. Forkez le dépôt
2. Créez une branche : `git checkout -b feature/ma-fonctionnalite`
3. Commitez vos modifications
4. Ouvrez une Pull Request

Signalez bugs et suggestions via les [GitHub Issues](../../issues).  
Toute contribution doit être compatible avec la licence GPL v3+.

---

### Histoire du projet

Suite à une réorientation professionnelle — de l'administration de plateformes hébergées vers le développement d'applications pour l'administration système, l'exploitation et l'automatisation — j'ai voulu combler un manque d'outils pratiques : les alternatives existantes étant soit absentes, soit payantes sans être vraiment ergonomiques.

Ce projet a aussi une vocation formative : m'exercer au développement d'applications complexes avec interface graphique. Python s'est imposé naturellement, c'est le langage que j'utilise au quotidien.

Dès le départ, j'ai voulu un outil multiplateforme, ciblant en priorité Windows et Linux (macOS devrait fonctionner aussi).

Le programme a démarré avec la gestion de socks5 forwarding et une interface Tkinter. Le code d'origine était fonctionnel mais sommaire — et Tkinter ne facilite pas les choses côté ergonomie. J'ai ensuite amélioré l'interface progressivement, d'abord avec une IA en local et des retouches manuelles. C'était suffisant pour mon usage, sans être vraiment abouti.

J'ai récemment souscrit un abonnement Pro chez Anthropic pour approfondir mon travail sur l'architecture du code, et j'ai choisi cet autre projet comme terrain d'application. L'interface a été entièrement réécrite en **PyQt6** avec l'aide de [Claude](https://claude.ai), remplaçant Tkinter par quelque chose de bien plus moderne et ergonomique. L'application est aujourd'hui bien plus accessible et mieux structurée — ce qui m'a décidé à la rendre publique.
