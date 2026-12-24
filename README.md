<img src="assets/icon.svg" width="64" height="64" alt="">

# modulab

A GitOps homelab on **rootless Podman**: [Portainer](https://www.portainer.io/),
[Immich](https://immich.app/), [Jellyfin](https://jellyfin.org/),
[OpenCloud](https://opencloud.eu/), [Kaneo](https://kaneo.app/) and [n8n](https://n8n.io/), all visible
and controllable from **Podman Desktop**, plus a [dashboard](#dashboard) that
links to every app and shows its health.

This repo is the source of truth. Clone it, run one command, and every stack in
`stacks/` comes up. After that a systemd timer pulls new commits every 5 minutes
and applies only the stacks that changed.

## Quick start

```bash
git clone https://github.com/armanossiloko/homelab-gitops.git
cd homelab-gitops
./bootstrap.sh
```

Bootstrap is idempotent (safe to re-run). It:

1. Installs Podman if missing (apt/dnf, asks for sudo) and `docker-compose` into
   `~/.local/bin` if no compose tool is present.
2. Enables the rootless Podman API socket (used by Portainer, Podman Desktop and
   compose), `podman-restart.service` and user lingering, so containers come back
   at boot without anyone logging in.
3. If the ufw firewall is active, allows the homelab port range (`10000-10099`)
   from your local subnet only. Otherwise other devices on the network can't
   reach anything.
4. Installs a polkit rule that lets your user shut down and restart the machine
   without a password prompt, for the dashboard's power buttons (sudo; see
   [Shut down and Restart](#shut-down-and-restart)).
5. Renders each stack's `.env` from `.env.example` (paths, timezone, random secrets).
6. Deploys every stack and enables the `homelab-sync` timer.

Shared settings live in [`homelab.conf`](homelab.conf). To override them on
one machine, pass them to bootstrap. They are saved to the gitignored
`.homelab.env`:

```bash
HOMELAB_MEDIA=/srv/media HOMELAB_SYNC_INTERVAL=10min ./bootstrap.sh
```

The public domain is never in git, because this repo is public. Set it once
per machine: `HOMELAB_DOMAIN=example.com ./bootstrap.sh`, or add
`HOMELAB_DOMAIN=...` to `.homelab.env`. Below, `<domain>` stands for it.
Bootstrap also turns on the git hooks in [`.githooks/`](.githooks/), which
refuse commits that contain this machine's domain, tunnel ID or LAN address,
read at commit time from the gitignored files that hold them.

## Media storage

Media lives on the dedicated 512 GB SSD (`/dev/nvme1n1p1`, label `media`,
mounted at `/mnt/media` and bind-mounted at `/modulab`), not on the OS drive.
`HOMELAB_MEDIA=/modulab/media`:

| Folder on the host              | Inside the container | Used by                    |
| ------------------------------- | -------------------- | -------------------------- |
| `/modulab/media/movies`         | `/media/movies`      | Jellyfin library *Movies*  |
| `/modulab/media/shows`          | `/media/shows`       | Jellyfin library *Shows*   |
| `/modulab/media/cartoons`       | `/media/cartoons`    | Jellyfin library *Cartoons* |
| `/modulab/media/wrestling`      | `/media/wrestling`   | Jellyfin library *Wrestling* |
| `/modulab/media/images`         | `/data`              | Immich (all photos & videos) |
| `/modulab/media/files`          | `/var/lib/opencloud` | OpenCloud (everyone's files) |

* **Jellyfin:** copy files into the folders and Jellyfin picks them up (or use
  Dashboard → Libraries → Scan). Naming that matches well: `movies/Title (Year)/Title (Year).mkv`
  and `shows/Show Name/Season 01/Show Name S01E01.mkv`. Cartoons is a TV-show
  library, so use the same layout as `shows`. Wrestling is a movies library (TMDb
  lists each event as a movie): `wrestling/WrestleMania XX (2004) [imdbid-tt0403687]/WrestleMania XX (2004).mp4`,
  where the IMDb ID pins the match. Jellyfin mounts media read-only.
* **Immich:** upload from the web UI or the Immich phone app (server URL
  `http://<host>:10002`). Immich manages the `images` folder itself: it holds
  originals (`upload/` or `library/`), thumbnails, transcodes and nightly DB
  dumps (`backups/`). Don't copy files into it by hand. To import an existing
  photo folder, add it as an
  [external library](https://docs.immich.app/features/libraries).
* App state (Immich's Postgres database, Jellyfin's config and metadata) stays
  in `HOMELAB_DATA` (`~/homelab-data`).

## Services

| Port      | Service   | URL                        | Login                                                   |
| --------- | --------- | -------------------------- | ------------------------------------------------------- |
| **10000** | Portainer | https://&lt;host&gt;:10000    | `admin` / `./homelab secret portainer` (random per machine) |
| **10001** | Jellyfin  | http://&lt;host&gt;:10001     | `modulab` / `modulab`                                   |
| **10002** | Immich    | http://&lt;host&gt;:10002     | `modulab@modulab` / `modulab` (Immich logs in by email) |
| **10003** | FUTO Notes | http://&lt;host&gt;:10003    | sync password from `./homelab secret futo-notes` (random per machine) |
| **10004** | Dashboard | http://&lt;host&gt;:10004     | none (LAN only)                                         |
| 10005     | Power agent | (no page)                | used by the dashboard's Shut down / Restart buttons     |
| **10006** | n8n       | http://&lt;host&gt;:10006     | `modulab@modulab.lan` / `Modulab1` (see [n8n](#n8n)) |
| 10007     | OpenCloud | https://files.&lt;domain&gt; | `admin` / `./homelab secret opencloud` (random per machine; see [OpenCloud](#opencloud)) |
| 10008     | ntfy      | https://ntfy.&lt;domain&gt; | `modulab` / `./homelab secret ntfy` (random per machine; see [Alerts](#alerts)) |
| **10009** | Uptime Kuma | http://&lt;host&gt;:10009   | `modulab` / `./homelab secret uptime-kuma` (random per machine) |
| 10010     | Kaneo     | https://kaneo.&lt;domain&gt; | `modulab@modulab.lan` / `./homelab secret kaneo` (random per machine; see [Kaneo](#kaneo)) |
| 10011     | Kaneo attachments | (no page)          | used by Kaneo only                                      |
| 631       | Printing  | http://&lt;host&gt;:631/printers/ | none; see [Printing](#printing)                  |

**From the internet:** Immich (**https://immich.&lt;domain&gt;**),
FUTO Notes (**https://futo-notes.&lt;domain&gt;**), OpenCloud
(**https://files.&lt;domain&gt;**, the only way to reach it), Kaneo
(**https://kaneo.&lt;domain&gt;**, also the only way) and ntfy
(**https://ntfy.&lt;domain&gt;**) are published
through a Cloudflare Tunnel (see [Cloudflare Tunnel](#cloudflare-tunnel)).
Jellyfin, n8n, Uptime Kuma, Portainer and the dashboard are LAN-only.

**FUTO Notes** is a sync server for the end-to-end encrypted
[FUTO Notes](https://notes.futo.org) apps; the server only stores encrypted
data. In the app, open *Settings → Self-hosted sync*, then enter
`https://futo-notes.<domain>` and the sync password. It's random
rather than `modulab` because the server is on the internet.

**Port scheme:** every web UI gets the next free port from **10000** upwards,
mapped onto the app's own internal port (e.g. `10001:8096`). When you add a
stack, give it the next number (10012, ...), add a row here and a tile to
the [dashboard](#dashboard). Only the
host side changes, so app docs that mention the internal port still apply
inside the container. Jellyfin's LAN auto-discovery (7359/udp) is not
published; enter the server address in the apps manually.

Accounts are created automatically on first start by each stack's `post-up`
hook, so there are no setup wizards. Jellyfin also gets the *Movies*, *Shows*,
*Cartoons* and *Wrestling* libraries (see [Media storage](#media-storage)). Add accounts
for family members in each app: Jellyfin → Dashboard → Users, Immich →
Administration → Users. Change the defaults in
`stacks/<stack>/.env.example` (for new machines) or `stacks/<stack>/.env` (for
this one) **before** the first start. After that, change passwords in each
app's UI. Portainer enforces a 12-character minimum, which is why it keeps a
generated password.

> These defaults are meant for a trusted home LAN. Change them before exposing
> anything to the internet.

## Dashboard

**http://&lt;host&gt;:10004** is the start page: one tile per app (click it to
open the app) with its health, plus the host's CPU, memory, temperature and
free space on the OS drive and media SSD. It's [Homepage](https://gethomepage.dev/).

Each tile shows:

* a **status dot** for the container, read from the Podman socket: green when
  running (and healthy, if the image has a healthcheck), red when stopped or
  unhealthy. Click the dot to see the container's CPU, RAM and network.
* an **HTTP check** with response time: Jellyfin `/health`, Immich
  `/api/server/ping`, FUTO Notes `/health`, OpenCloud `/status.php`, Kaneo `/api/health`, n8n `/healthz/readiness` and
  Portainer `/api/system/status`.
  The *Cloudflare Tunnel* tile loads `https://immich.<domain>` from the
  internet side, so it fails if the tunnel or DNS is broken even while the
  container is running.
* Immich's database, machine learning and cache containers, Kaneo's database
  and attachment storage, and n8n's task runners, get status-only tiles under *Behind the scenes*.

Tiles are in [`stacks/dashboard/config/`](stacks/dashboard/config/)
(`services.yaml`, `settings.yaml`). The header above them (uptime, local and UTC
clock, power buttons, and CPU / memory / temperature / drive cards) is drawn by
`custom.js` and `custom.css` from Homepage's resources API, in place of
Homepage's own info widgets (`widgets.yaml` is left empty). The folder is mounted
read-only and Homepage reloads it on change, so edits apply on the next sync
without a restart. Links use this machine's LAN address, which the dashboard's
`pre-up` hook detects on each deploy. If the address changes, run
`./homelab up dashboard`. To pin an address or use a hostname, set
`HOMELAB_HOST` in `.homelab.env`. Homepage only answers requests for that
address, the hostname (and `<hostname>.local`) and localhost, which guards
against DNS rebinding.

### Shut down and Restart

The **Restart** (amber) and **Shut down** (red) buttons at the top right of the
dashboard reboot or power off the whole machine after a confirmation. After a restart every stack comes back by
itself and the page reloads once the dashboard is up again. After a shutdown,
someone has to press the power button.

Homepage has no buttons that run commands, so these are added by
[`config/custom.js`](stacks/dashboard/config/custom.js) and call a small
power agent, [`power/server.py`](stacks/dashboard/power/server.py). It runs
on the host as the systemd user service `homelab-power` on port 10005, because
shutting down goes through logind, outside any container. The dashboard's
`post-up` hook installs it and restarts it on every deploy.

* **Permission:** logind normally asks for a password before a background
  service may power off. `bootstrap` installs a polkit rule,
  `/etc/polkit-1/rules.d/50-homelab-power.rules` (sudo), that allows it for
  your user only. Without it the buttons show an error telling you to run
  `./bootstrap.sh`.
* **Who can use it:** anyone who can open the dashboard, that is, anyone on
  your LAN (the agent has no password, like the dashboard). Other websites
  can't trigger it: the agent only accepts requests whose `Host` and `Origin`
  are the dashboard's addresses, with a header that forces a browser
  preflight. Shutdowns respect block inhibitors (e.g. a running package
  upgrade).
* Logs: `journalctl --user -u homelab-power`. To try it without powering
  anything off, run the agent by hand with `POWER_DRY_RUN=1` and a spare
  `POWER_PORT`.

**Podman Desktop:** everything runs on the default rootless Podman engine, so it
shows up under *Containers*, grouped by compose project. Podman Desktop can also
see a Docker daemon if one is running, but none of these stacks use it.

**Portainer:** open the `local` environment. It manages the same Podman engine.
Portainer lists these stacks as created outside Portainer, which is expected:
git, not the Portainer editor, is the place to change them.

## OpenCloud

**https://files.&lt;domain&gt;** is [OpenCloud](https://docs.opencloud.eu/), a
self-hosted Google Drive: everyone gets their own account and space, and
files can be shared with other users or by link. Besides the web UI there
are desktop sync clients and iOS/Android apps (search for "OpenCloud";
the server URL is `https://files.<domain>`).

* **Log in** as `admin` with the password from `./homelab secret opencloud`.
  It's random because the server is on the internet. It's applied on the
  first start only; change it later in the web UI (your avatar, top right).
* **Family accounts:** *Admin settings → Users → New user* (open Admin
  settings from the app switcher). There is no self-registration. Give each
  person their own account
  rather than sharing `admin`. *Spaces* are shared folders for a group
  (e.g. a family space); create them under *Spaces*.
* **Sharing:** right-click a file → *Share* to give another user access, or
  create a *link* for someone without an account (you can set a password and
  an expiry date).
* **Public only:** the port is bound to localhost and there is no LAN
  address. OpenCloud logs people in with its own OpenID Connect provider,
  which only works on its https URL. At home that means traffic goes out to
  Cloudflare and back, so transfers are limited by your internet upload speed
  (about 2.3 MB/s when tested). The server also has to reach its own public URL to verify logins,
  so if the tunnel or DNS is down, nobody can log in.
* **Big files:** the web UI and apps upload in 10 MB chunks (TUS), so files
  larger than Cloudflare's 100 MB request limit work (tested with 150 MB).
* **Data:** files are on the media SSD in `/modulab/media/files`. OpenCloud
  stores them by ID in its own layout, so don't copy files in or out by hand;
  use the web UI, apps or WebDAV. Its config and generated secrets are in
  `~/homelab-data/opencloud/config/opencloud.yaml`. Keep it with the data:
  without it the data can't be used. Files are owned by your user
  (`userns_mode: keep-id`).
* **Updates:** the image is pinned to major version 9
  (`opencloudeu/opencloud:9`, the stable channel). `./homelab update opencloud`
  pulls new 9.x releases. Read the release notes before moving to a new major
  version.

## Kaneo

**https://kaneo.&lt;domain&gt;** is [Kaneo](https://kaneo.app/docs/core), project
management with kanban boards. A *workspace* holds the people and the projects;
each project has a board, list, calendar and Gantt view, and tasks have
assignees, labels, due dates, subtasks, comments and attachments.

* **Log in** as `modulab@modulab.lan` with the password from
  `./homelab secret kaneo`. It's random because the server is on the internet,
  and applied on the first start only; change it later under *Settings*.
* **Adding people:** create a workspace, invite them by email address under its
  members, and send them the link Kaneo shows. They choose their own password.
  Nobody can create an account without such a link
  (`DISABLE_REGISTRATION`). An invitation can be limited to selected projects.
* **No emails:** there is no mail server, so invitations and "forgot password"
  aren't mailed. For alerts, each person can add an ntfy topic under
  *Settings → Notifications*.
* **Public only:** the port is bound to localhost, because logins only work on
  the https URL.
* **Everything stays on this machine:** projects and accounts in Postgres,
  attachments (up to 10 MB each) in [Silo](https://silo.pgsty.com/), an
  S3-compatible store that only Kaneo uses. Cloudflare passes the traffic on
  and stores nothing. Browsers upload attachments straight to Silo through a
  second tunnel rule on the same hostname; `stacks/kaneo/compose.yml` explains
  how, including the certificate.
* **Updates:** `./homelab update kaneo` pulls new 2.x releases. Postgres stays on
  16, and Silo is pinned to one release.
* **Data:** `~/homelab-data/kaneo` (`postgres`, `files`, `certs`; the last is
  made again when missing).

## n8n

**http://&lt;host&gt;:10006** is [n8n](https://docs.n8n.io/), for automations:
workflows that run on a schedule, on a webhook or by hand and connect apps and
APIs. Log in with `modulab@modulab.lan` / `Modulab1`. The `post-up` hook creates
this owner account on first start, because until an owner exists anyone who
opens n8n could claim it. n8n requires an email with a dot in the domain and a
password with an uppercase letter and a number, so the default differs from the
other apps. Change it under *Settings → Personal*.

* **LAN only:** not published through the Cloudflare tunnel. Webhooks are
  reachable only from the LAN, at `http://<host>:10006/webhook/<path>`. The
  `pre-up` hook sets n8n's `N8N_WEBHOOK_URL` to this machine's LAN address on each
  deploy, so the URLs shown in the editor work from other devices. If the
  address changes, run `./homelab up n8n`. Services that call webhooks from the
  internet (GitHub, Stripe, Telegram bots...) can't reach it, and OAuth sign-in
  for providers that insist on https redirect URLs (e.g. Google) won't work;
  use API keys or app passwords for those credentials instead.
* **Code nodes** run in a second container, `n8n-runners`, with JavaScript and
  Python. Python has no imports by default (the sandbox rejects them).
* **Images** come from GHCR (`ghcr.io/n8n-io/...`), the same builds as Docker
  Hub without its anonymous pull limit. `n8n` and `n8n-runners` must be the same
  version; `./homelab update n8n` pulls both. They follow `latest`
  (n8n publishes no `:3` tag), which also crosses major versions, so check the
  release notes first. n8n can't go back to an older major version without
  restoring its database.
* **Data:** `~/homelab-data/n8n` holds the SQLite database and `config`, the
  encryption key for saved credentials. Keep the two together: without the key
  the credentials can't be decrypted. The files are owned by your user
  (`userns_mode: keep-id`).

## Alerts

[Uptime Kuma](https://github.com/louislam/uptime-kuma) checks the apps, the
router, the internet connection and a Windows PC, and sends an alert to
[ntfy](https://docs.ntfy.sh/) when one goes down and when it's back. ntfy
passes it on to your phone.

**On your phone:** install the ntfy app, add `https://ntfy.<domain>` as the
default server, log in as `modulab` (password: `./homelab secret ntfy`) and
subscribe to the topic `alerts`. On an iPhone, also set
`NTFY_UPSTREAM_BASE_URL=https://ntfy.sh` in `stacks/ntfy/.env` and run
`./homelab up ntfy`; otherwise alerts arrive late (the reason is in
`.env.example`).

| Monitor | Alerts when |
| ------- | ----------- |
| Internet | Cloudflare's 1.1.1.1 can't be reached for about 1½ minutes |
| Router | the router stops answering for about 1½ minutes |
| Public access | Immich doesn't load through the tunnel for about 5 minutes |
| One per app | the app's health check fails for about 3 minutes |
| PC | the PC disappears without having been shut down (see below) |
| T3 Code on PC | the PC is on but T3 Code hasn't answered for 3 minutes |
| Nightly backup | a backup failed, or none has finished for 26 hours ([Backups](#backups)) |

* **While the internet is down** nothing can reach your phone outside the
  house. Alerts wait on the server (up to 72 hours) and arrive once the
  connection is back, with the time they were sent. If this machine itself is
  off, there is no alert at all: only a service outside the house can tell you.
* **Changing monitors:** use the web UI. `post-up` creates monitors that are
  missing (matched by name) and leaves existing ones alone. Pause a monitor to
  silence it; a deleted one comes back on the next deploy.
* **Who can send:** nobody without a login. The `homelab` user, used by Uptime
  Kuma, can only send to `alerts`. To send one yourself:
  `curl -u modulab -d "Hello" https://ntfy.<domain>/alerts`.

### PC watcher

[`pc-watch/pc_watch.py`](stacks/uptime-kuma/pc-watch/pc_watch.py) runs on the
host as the systemd user service `homelab-pc-watch` and reports to the *PC* and
*T3 Code on PC* monitors. It keeps one SSH connection to the PC open and runs
[`probe.ps1`](stacks/uptime-kuma/pc-watch/probe.ps1) through it, which says
when Windows starts to shut down, so shutting down, restarting or sleeping
isn't an alert. Nothing is installed on the PC. When the PC comes back after it
went off without shutting down, a second message says what Windows recorded:
power lost or frozen, blue screen, or the power button held down.

Turn it on with the name of an SSH host from `~/.ssh/config` that logs in with
a key: `PC_WATCH_HOST=<name>` in `stacks/uptime-kuma/.env`, then
`./homelab up uptime-kuma`. Logs: `journalctl --user -u homelab-pc-watch`.

## Printing

Any device on the LAN can print through this machine: pick it in the normal
print dialog (Ctrl+P in a PDF viewer, Word, a browser, or Share → Print on a
phone). The dialog shows the printer's own options, such as two-sided, colour
or black and white, paper size, copies and page range. Nothing needs to be
installed on the device. Windows, macOS, iOS, Android and Linux all find the
printers by themselves, because they are announced on the network as
driverless printers (IPP Everywhere, AirPrint and Mopria).

| Printer | Shows up as | What it does |
| ------- | ----------- | ------------ |
| `PDF` | **Save as PDF @ modulab-800-01** | Saves the job as a PDF in `~/PDF` on this machine. Handy for checking that printing from a device works. |
| USB printers | **&lt;make and model&gt; @ modulab-800-01** | Set up automatically when plugged in. The first one becomes the default. |

**Plugging in a printer:** a udev rule starts `homelab-printers.service`,
which runs [`printing/homelab-printers`](printing/homelab-printers) as root. It
adds a permanent, shared CUPS queue for every USB printer:

* **IPP-over-USB printers** (most printers made since about 2015) get a
  driverless queue through `ipp-usb`. The printer itself reports its options.
* **Older printers** get the best matching installed driver (HP, Brother,
  Samsung, Gutenprint and others ship with Ubuntu). If none matches, the
  journal says so; add the driver, then run `./homelab printing` again.

Queues stay when the printer is unplugged. Jobs wait until it's back. Check
what happened with `journalctl -u homelab-printers`, or try it with
`sudo homelab-printers --dry-run`.

**If a device doesn't list the printer:** add it by address,
`http://<host>:631/printers/<queue>` (on Windows: *Add a printer → The
printer that I want isn't listed → Select a shared printer by name*). Queue
names are listed by `./homelab printing` and on `http://<host>:631/printers/`.

**Setup:** `bootstrap` calls `./homelab printing`, which you can re-run any
time (idempotent, asks for sudo). It runs CUPS on the host, not in a
container, because printers need USB access and system settings that rootless
Podman can't reach. It:

1. Installs CUPS, `ipp-usb` and `cups-pdf` if missing.
2. Turns on printer sharing (`cupsctl --share-printers`). CUPS then listens on
   port 631 and accepts jobs from local subnets only. Changing settings stays
   local to this machine.
3. If ufw is active, allows tcp 631 from the LAN subnet. Discovery uses mDNS,
   which Ubuntu's ufw already allows.
4. Points `cups-pdf` at `~/PDF` (`/etc/cups/cups-pdf.conf`, block marked
   `modulab`). Jobs from devices come from users this machine doesn't know,
   so they're saved as your user.
5. Installs `/usr/local/sbin/homelab-printers`, its service and the udev rule
   `/etc/udev/rules.d/70-homelab-printers.rules`.

GitOps sync doesn't touch the host, so after `printing/homelab-printers`
changes in git, run `./homelab printing` to install the new version. The
printers are reachable on the LAN only, not through the Cloudflare tunnel.

## How GitOps works here

```
git push ──► GitHub ──► homelab-sync.timer (every 5 min) ──► ./homelab sync
                                                             ├─ git fetch + fast-forward
                                                             ├─ diff old..new under stacks/
                                                             ├─ changed stack  → pull + up -d
                                                             └─ deleted stack  → down (data kept)
```

* **Add a service:** create `stacks/<name>/compose.yml` (and `.env.example` if it
  needs settings), then commit and push. It deploys on the next sync.
* **Change a service:** edit its files, then push. Only that stack is redeployed.
* **Remove a service:** delete its folder, then push. Its containers are removed.
  Volumes and data under `HOMELAB_DATA` are kept.
* Sync only **fast-forwards**. If the local checkout has diverged or has
  uncommitted changes to tracked files, it stops with an error and leaves
  everything running as-is.

Logs: `journalctl --user -u homelab-sync -f`

### Placeholders in `.env.example`

`.env` files are generated per machine and never committed. When a key from
`.env.example` is missing from `.env`, it gets added. Existing values are never
overwritten, so secrets and local edits survive syncs.

| Placeholder  | Becomes                                              |
| ------------ | ---------------------------------------------------- |
| `{{DATA}}`   | `$HOMELAB_DATA/<stack>` (default `~/homelab-data/<stack>`) |
| `{{MEDIA}}`  | `$HOMELAB_MEDIA` (shared media root, `/modulab/media`) |
| `{{HOME}}`   | your home directory                                  |
| `{{TZ}}`     | the host timezone                                    |
| `{{UID}}` `{{GID}}` | your user/group id                            |
| `{{RANDOM}}` | a new 32-character alphanumeric secret               |

Values that use `{{DATA}}`, `{{MEDIA}}` or `{{HOME}}` are treated as directories and created
automatically.

### Hooks

If `stacks/<stack>/post-up` exists and is executable, it runs after every
`up`/sync of that stack, from the stack directory, with the stack's `.env`
exported. Hooks must be idempotent. The bundled ones create the admin accounts
and register Portainer's `local` environment, and do nothing once that's done.

### Podman 4.9 note

With Podman 4.9 (Ubuntu 24.04 / Mint 22), compose recreates every container in
a stack on each `up`, because Podman's API reports network IDs differently.
This is harmless for data, and `sync` only touches stacks whose files changed,
but expect a short restart of the whole stack when you change any part of it.
Podman 5 fixes this.

## Day-to-day commands

```bash
./homelab status              # containers, autosync state, deployed revision
./homelab update immich       # pull newer images and recreate
./homelab logs jellyfin       # follow logs
./homelab down immich         # stop a stack (data kept)
./homelab compose immich ps   # any compose command, aimed at Podman
./homelab sync                # sync now instead of waiting for the timer
./homelab autosync off        # pause GitOps on this machine
./homelab backup              # back up all app data now (runs nightly by itself)
./homelab printing            # set up network printing (sudo) and list printers
```

`./homelab` always points compose at the rootless Podman socket
(`$XDG_RUNTIME_DIR/podman/podman.sock`), even if `DOCKER_HOST` or a Docker
daemon is around.

## Layout

```
bootstrap.sh            one-shot setup + deploy (calls ./homelab bootstrap)
homelab                 CLI: up/down/update/sync/status/...
backup/copy.py          copies one app's data into a backup (used by ./homelab backup)
homelab.conf            shared settings: data dir, media root, backups, ports (no domain: that is in .homelab.env)
stacks/
  portainer/            Portainer CE (admin password from .env secret)
  immich/               Immich server, ML, Valkey, Postgres (+ upstream hwaccel files)
  jellyfin/             Jellyfin with Intel iGPU passthrough
  futo-notes/           FUTO Notes sync server (encrypted blobs + SQLite)
  kaneo/                Kaneo project boards, Postgres, Silo for attachments (kaneo.<domain>)
  n8n/                  n8n workflow automation + its Code-node task runners
  opencloud/            OpenCloud file storage and sharing (files.<domain>)
  ntfy/                 ntfy push notifications (ntfy.<domain>)
  uptime-kuma/          Uptime Kuma checks and alerts; pc-watch/ watches a Windows PC
  dashboard/            Homepage start page; config/ holds the tiles and widgets,
                        power/ the agent behind the Shut down / Restart buttons
  cloudflared/          Cloudflare Tunnel; config.template.yml maps public hostnames
.githooks/              refuse commits containing private values (domain, tunnel ID, LAN IP)
printing/
  homelab-printers      sets up and shares USB printers (installed to /usr/local/sbin)
.homelab.env            machine-local settings (gitignored)
stacks/*/.env           machine-local values and secrets (gitignored)
```

## Cloudflare Tunnel

`stacks/cloudflared` runs a [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/).
The tunnel connects out to Cloudflare, so no router ports are opened, and
Cloudflare provides HTTPS. The domain is one setting, `HOMELAB_DOMAIN` in
`.homelab.env` (gitignored, see [Quick start](#quick-start)).

| Public hostname          | Goes to                        |
| ------------------------ | ------------------------------ |
| `immich.<domain>`        | Immich (`localhost:10002`)     |
| `futo-notes.<domain>`    | FUTO Notes (`localhost:10003`) |
| `files.<domain>`         | OpenCloud (`localhost:10007`)  |
| `ntfy.<domain>`          | ntfy (`localhost:10008`)       |
| `kaneo.<domain>`         | Kaneo (`localhost:10010`); `/kaneo-uploads/` goes to its attachment storage (`localhost:10011`) |

* **Routing is in git:** [`stacks/cloudflared/config.template.yml`](stacks/cloudflared/config.template.yml)
  (a locally managed tunnel). Before each deploy, the `pre-up` hook renders it
  to `config.yml` (gitignored) with `{{DOMAIN}}` and `{{TUNNEL_ID}}` filled
  in (the ID is read from the token), and the tunnel is recreated whenever
  the result changes. Neither value is in git.
* **Machine-local rules:** hostnames that shouldn't be in git, such as an
  old domain kept during a move, go in `stacks/cloudflared/ingress.local.yml`
  (gitignored, same format as the template's rules). They're inserted before
  the catch-all.
* **Publishing another service:** add an ingress rule to the template, add a
  proxied DNS `CNAME <name> → <tunnel-id>.cfargotunnel.com` in Cloudflare (the
  `pre-up` hook prints the ID: `./homelab up cloudflared`), then push. Think twice before publishing admin tools like
  Portainer.
* **Only secret:** `TUNNEL_TOKEN` in `stacks/cloudflared/.env` (gitignored). On a
  new machine the stack refuses to start until it is set. Fetch the token with
  an API token that has *Account → Cloudflare Tunnel: Read*:

  ```bash
  curl -s -H "Authorization: Bearer $CF_API_TOKEN" \
    https://api.cloudflare.com/client/v4/accounts/<account-id>/cfd_tunnel/<tunnel-id>/token \
    | python3 -c 'import sys,json; print("TUNNEL_TOKEN=" + json.load(sys.stdin)["result"])' >> stacks/cloudflared/.env
  ./homelab up cloudflared
  ```

  Only run one machine with the same token at a time, unless you deliberately
  want Cloudflare to load-balance between them.
* **Immich's external domain** (used in share links) is set to
  `https://immich.<domain>`, or to `IMMICH_PUBLIC_URL` if that's set in
  `.homelab.env`.

**Changing the domain:**
1. Add the new domain to the same Cloudflare account and wait until it's
   *Active*. A brand-new registration can take a few hours before the TLD
   publishes it and Cloudflare issues its HTTPS certificate.
2. Create the proxied CNAMEs (`immich`, `futo-notes`, `files`, `ntfy`, `kaneo`, ...) in the new zone
   **before** anything looks the names up. Otherwise resolvers cache "not
   found" for up to 30 minutes.
3. Set `HOMELAB_DOMAIN` in `.homelab.env` and run `./homelab up` (sync
   doesn't watch that file). To keep the old names working during the move,
   add rules for them to `stacks/cloudflared/ingress.local.yml`.
4. In Immich, set *Administration → Settings → Server → External Domain*.
5. Repoint the Immich, FUTO Notes and OpenCloud apps on every device.
   OpenCloud and Kaneo derive their URL from `HOMELAB_DOMAIN` (pre-up hook),
   but existing shared links keep the old address.

**Uploading through the tunnel:** Cloudflare's free plan rejects uploads over
**100 MB**, so long phone videos fail over the public URL. In the Immich phone
app, open *Settings → Networking → Automatic URL switching*, add your home
Wi-Fi with the local URL `http://<host>:10002`, and keep
`https://immich.<domain>` as the external URL. Phones then back
up over the LAN at home and use the tunnel only when away.

**Security:** Immich's login page is now reachable by anyone. Give every
account a strong password (the `modulab` defaults are for the LAN only), and
don't enable public sign-up. For more protection, put a
[Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/applications/)
policy in front of the hostname. The Immich mobile app then needs custom
headers with an Access service token.

## Hardware acceleration

Jellyfin and the Immich server get `/dev/dri` (Intel Quick Sync / VA-API).

Rootless containers can open the GPU only if your user can. Out of the box
that access comes from a desktop-session ACL, which only exists **while you are
logged in at the machine's desktop**. For it to work headless or at the login
screen, give your user permanent access once:

```bash
sudo usermod -aG render,video "$USER"
sudo apt install crun            # runc can't pass supplementary groups through
mkdir -p ~/.config/containers
printf '[engine]\nruntime = "crun"\n' >> ~/.config/containers/containers.conf
```

Then add `group_add: [keep-groups]` to the Jellyfin and Immich server services
and run `./homelab up`. Without GPU access, transcoding falls back to the CPU.

Turn hardware acceleration on in each app:

* **Jellyfin:** Dashboard → Playback → Transcoding → *Intel QuickSync (QSV)*.
* **Immich:** Administration → Settings → Video Transcoding → Hardware
  Acceleration → *Quick Sync*.

If a machine has no `/dev/dri`, remove the `devices:` entry in
`stacks/jellyfin/compose.yml` and set the Immich `extends.service` to `cpu`.

## Backups

Every night at 03:30 the systemd user timer `homelab-backup` copies every app's
data to `/modulab/backups/<date>/`, one folder per app, and keeps the newest 7
days. `bootstrap` turns it on. Change the place or the number of days with
`HOMELAB_BACKUPS` and `HOMELAB_BACKUP_KEEP` in `.homelab.env`, then run
`./homelab autobackup on`.

```bash
./homelab backup              # back up now (replaces today's backup)
./homelab autobackup status   # next run and the backups there are
./homelab autobackup off      # turn the nightly run off
journalctl --user -u homelab-backup   # what happened
```

| In the backup | Contents | How it's copied |
| ------------- | -------- | --------------- |
| `futo-notes`, `n8n`, `ntfy`, `uptime-kuma`, `jellyfin` | their whole data folder (Jellyfin without cache and logs) | while running; SQLite databases with SQLite's backup function, then checked |
| `immich/database.sql.gz` | Immich's database: albums, people, users, settings | `pg_dump` while running |
| `kaneo` | `database.sql.gz` (projects, tasks, accounts) and `files` (attachments) | `pg_dump`, then the files, while running |
| `opencloud` | everyone's files, and the config needed to read them | OpenCloud stops for a few seconds |
| `portainer` | Portainer's database | Portainer stops for a few seconds |
| `settings` | `.homelab.env`, every stack's `.env`, extra tunnel rules | plain copy |

* **Not included:** Immich's photos and videos (`/modulab/media/images`), and
  movies, shows, cartoons and wrestling.
* **What it protects against:** a broken update, a deleted file or a dead system
  drive. `/modulab/backups` is on the same SSD as the photos and the OpenCloud
  files, so if *that* drive dies, they are gone along with the backups. Copy
  `/modulab/media` and `/modulab/backups` to another machine or disk as well.
* **Space:** a file that didn't change since the day before is a hard link to
  that copy and takes no extra space. Don't edit files inside a backup: the
  other days may share them.
* **If it fails,** the *Nightly backup* monitor in Uptime Kuma sends an alert,
  also when no backup has finished for 26 hours. Old backups are only deleted
  after a night in which everything worked.
* **Private:** the folder holds passwords and keys and only your user can open
  it. Files of some apps belong to a sub-UID; use `podman unshare` to look at
  them, e.g. `podman unshare ls -l /modulab/backups/<date>/uptime-kuma`.
* **New stacks** are included by themselves if their data is in
  `~/homelab-data/<stack>` and is plain files or SQLite. For any other database
  or place, add a case to `backup_stack` in `homelab`.

### Restoring

An app whose data is in `~/homelab-data/<stack>` (here n8n):

```bash
./homelab down n8n
podman unshare rsync -aHX --delete /modulab/backups/<date>/n8n/ ~/homelab-data/n8n/
./homelab up n8n
```

OpenCloud has two folders; restore both from the same day: `opencloud/config/`
to `~/homelab-data/opencloud/config/` and `opencloud/files/` to
`/modulab/media/files/`. Portainer's data goes to the folder printed by
`podman volume inspect portainer_portainer_data --format '{{.Mountpoint}}'`.

Immich's database is loaded into an empty Postgres:

```bash
./homelab down immich
podman unshare mv ~/homelab-data/immich/postgres ~/homelab-data/immich/postgres.old
mkdir ~/homelab-data/immich/postgres
./homelab compose immich up -d database   # wait about 20 seconds
zcat /modulab/backups/<date>/immich/database.sql.gz |
  podman exec -i immich_postgres psql -U postgres -d immich -q --single-transaction -v ON_ERROR_STOP=1
./homelab up immich                       # then delete postgres.old
```

Kaneo works the same way, plus its attachments. Restore both from the same day:

```bash
./homelab down kaneo
podman unshare mv ~/homelab-data/kaneo/postgres ~/homelab-data/kaneo/postgres.old
mkdir ~/homelab-data/kaneo/postgres
podman unshare rsync -aHX --delete /modulab/backups/<date>/kaneo/files/ ~/homelab-data/kaneo/files/
./homelab compose kaneo up -d database    # wait about 20 seconds
zcat /modulab/backups/<date>/kaneo/database.sql.gz |
  podman exec -i kaneo_postgres psql -U kaneo -d kaneo -q --single-transaction -v ON_ERROR_STOP=1
./homelab up kaneo                        # then delete postgres.old
```

On a new machine, clone the repo, copy the contents of `settings/` into it, put
the data folders back and run `./bootstrap.sh`.

Immich also writes its own nightly database dumps to
`/modulab/media/images/backups` (Administration → Settings → Backup).
