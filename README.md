# LabForge

On-demand virtual lab generation for cybersecurity training and research.
Pick a template or draw your own topology, hit **Generate Lab**, and a real
multi-VM or multi-container range boots locally — no cloud bill, no shared
infrastructure, no waiting on a provisioning ticket.

---

## What it is

LabForge is a self-hosted platform: build a lab from a catalog of pre-made
templates (Active Directory, CVE exploitation, DFIR, ICS/OT, WiFi pentesting,
LLM red-teaming, ransomware hunting…) or sketch a custom network on the
canvas and attach roles (Splunk, Wazuh, Kali, OpenPLC…) node by node. One
dashboard handles the whole lifecycle — build, pause (freeze a lab with zero
compute cost and resume it instantly), stop, destroy — and labs that support
it (like the WiFi range) let you switch live attack scenarios with a button
instead of re-provisioning anything by hand.

Every generated lab is real infrastructure — actual VMs (Vagrant + VirtualBox
or VMware) or actual containers (Docker Compose) running the genuine
software each scenario calls for, not a simulation of it. Topology is just
JSON: version it, share it, fork it.

---

## Screenshots

**Home** — lab, template and image counts, where you left off on the canvas,
quick-start templates, your labs, and a live system check.
![Dashboard](docs/screenshots/dashboard.png)

**Templates** — a growing catalog across AD, CVE labs, DFIR, OT/ICS,
LLM/AI, and WiFi, each card previewing its devices and the links between them.
![Templates](docs/screenshots/templates.png)

**Canvas** — add devices from the palette, draw links, and get an
attack-path heuristic as you build.
![Canvas](docs/screenshots/canvas.png)

**Labs** — every lab you've built, its provider, status, and a one-click
path into its live monitor. The collapsible sidebar (`[`) keeps the running lab one click away.
![Labs](docs/screenshots/labs.png)

**Monitor** — live build/heartbeat telemetry per lab, including a real-time
topology view once it's up.
![Monitor](docs/screenshots/monitor.png)

---

## Quick start

> **There is no installer yet.** LabForge runs from this repository via
> `pnpm desktop`, which starts the engine and opens the window. A packaged
> installer is on the v1.1 list.

Prerequisites: **Node 20+**, **pnpm 9+**, **Python 3.12+**, [**uv**](https://docs.astral.sh/uv/getting-started/installation/) (Python package installer),
**Docker Desktop** (any supported Docker lab).
Vagrant + VirtualBox/VMware are only needed for VM-based labs.

```bash
git clone -b beta https://github.com/Cxnrvd/LabForge.git
cd LabForge
pnpm install
pnpm build:web
pnpm desktop
```

`pnpm build:web` prepares the web interface once (about a minute). If you skip
it, or after an update that changes the interface, the app does it when it
opens. The first `pnpm desktop` also installs the Python packages and may download the
Electron runtime before the window appears. The window opens on free ports, carries its own API, and shuts
both down when you close it. The first build of a Wazuh-based lab (Account
Compromise Chain, Beast Ransomware Walkthrough, Linux Kill Chain &mdash;
Phantom Dropper) pulls ~4 GB of images and can take 30 to 40 minutes on a
slower computer or connection; later builds reuse them and finish in a few
minutes. If possible, keep Docker's data on an SSD: Wazuh labs start much
more slowly on a USB drive or spinning disk, because the indexer's writes
stall and the dashboard has to repair a half-made index before it comes
up. From the window:

1. In the left sidebar, click **Templates**. The gallery loads 26 templates.
2. Pick a lab, for example **Account Compromise Chain (Docker)**. The
   [bundled templates](#bundled-templates) section lists them all.
3. On the lab's card, click **Use template**. The canvas opens with the
   topology loaded.
4. Top right of the canvas, click **Generate lab**. The **Launch** page checks
   whether your computer is ready. Click **Launch lab** there, then
   **Start lab** in the dialog. The window switches to **Monitor** and runs
   the build (until it ends, the button in the header says **Cancel build**
   instead of **Stop**). Each machine turns green as it comes up;
   when the lab is ready the header shows **Running** and the machine health
   card shows "N of N ready".
5. Scroll to the **Prove this lab** card and click **Run the checks**. It
   reads every machine and reports back a verdict (**Proven**, **Partly
   proven** or **Not proven**).
6. When you're done, click **Stop** in the header, then the **&hellip;**
   button next to Stop (its tooltip is "More lab actions") and choose
   **Destroy lab**. The workspace folder, the lab's containers and its
   Docker networks and volumes all go in one step.

A card with an amber **Experimental** badge has not passed the full test, and
says why on the card. No bundled lab has one now. See [TEMPLATES.md](TEMPLATES.md) for the live table.

> On Windows, Docker Desktop (WSL2) is the main path. Install Node 20, pnpm 9,
> Python 3.12, `uv`, and Docker Desktop; VM labs also need Vagrant plus
> VirtualBox or VMware Workstation (`winget install Hashicorp.Vagrant Oracle.VirtualBox`).
> If VirtualBox fails with `VERR_NEM_VM_CREATE_FAILED`, Hyper-V and WSL2 are
> sharing the CPU: use VMware or turn Hyper-V off for a while.
> If VMware Workstation is set to always run as administrator, LabForge starts
> its machines without a window. Untick that box in the properties of
> `vmware.exe` (Compatibility) to see them.

### Bring your own images

LabForge keeps a user-facing image library at `~/LabForge/images/` (override with
`LABFORGE_DATA_DIR`, for example `D:\LabForge` to keep everything heavy on another drive).
Drop files once and LabForge reuses them on every build:

```
~/LabForge/images/
  isos/            # bootable ISOs (Windows, Kali, Debian...)
  vagrant-boxes/   # .box files; vagrant box add reuses these
  vmware/          # .ova, .ovf, .vmdk, .vmx
  virtualbox/      # .ova, .vdi
  vulnhub/         # Vulnhub challenges, usually .ova or an archive
  docker/          # docker save tarballs for offline docker load
```

Reference an ISO by its bare filename in a node's roles (for example
`custom-iso@windows-2019.iso`) and LabForge resolves it under `images/isos/`. An absolute path
still works for files anywhere else on disk. The Doctor page lists what is present.

**Shortcut for Windows:** if you drop a file called `windows-2019.iso`, `windows-2022.iso`,
`windows-10.iso` or `windows-11.iso` into `images/isos/`, every Windows lab of that version
installs from that file by default, no `custom-iso` role needed. Delete the file to go back to
downloading a fresh ISO.

### Open it like an app

The desktop shell ships with a `labforge` launcher that starts the services and opens a window
in one command. Link it on PATH once:

```bash
cd apps/desktop
pnpm link --global     # pnpm 9 and earlier
# or
pnpm add -g link:.     # pnpm 10 and later (newer pnpm dropped `link --global`)
```

From then on:

```bash
labforge                # open the window with both services
labforge --attach       # open the window and attach to services already running
labforge --api-only     # FastAPI on :8100, nothing else
labforge --no-ui        # run both services headless (prints the URL)
labforge -h             # full flag list
```

Closing the terminal (or Ctrl-C) stops every subprocess it started. The launcher is
`apps/desktop/bin/labforge.js`.

### Apple Silicon (Mac) VM builds

Install VMware Fusion, Vagrant 2.4+, the Vagrant VMware plugin and its Utility
([guide](https://developer.hashicorp.com/vagrant/docs/providers/vmware/installation)),
then pick **VMware** in the topology. LabForge uses ARM64 boxes automatically
(`bento/ubuntu-24.04`, `bento/debian-12`), even under Rosetta.

- No ARM64 build for a guest? The error names what it tried. Supply your own with
  `LABFORGE_BOX_OVERRIDES='{"debian_12":"bento/debian-12"}'`.
- ARM64 covers base Linux guests only. AMD64-only boxes and roles (the Wi-Fi lab's
  kernel installers, Windows guests) won't run natively; use Docker labs, or UTM
  for a Windows VM you set up yourself.
- Keep the workspace on a drive that supports SSH key permissions (not NTFS).

### Or with Docker

```bash
docker compose up --build -d
```

Same two ports, no Python toolchain on your host.

---

## What's inside

| Path                 | What                                                              |
|----------------------|-------------------------------------------------------------------|
| `apps/web/`          | Next.js 15 dashboard, canvas builder, and live monitor            |
| `apps/api/`          | FastAPI backend (validate · NVD · Vagrantfile/Compose generator)  |
| `packages/schema/`   | Shared topology schema (Zod + Pydantic)                           |
| `packages/agent/`    | `labforge` CLI that drives `vagrant up` / `docker compose up`     |

The CLI is optional — everything you can do from the web UI you can do
from the API.

---

## Bundled templates

Loaded from `packages/schema/templates/`.

**Supported** templates are the ones that built twice in a row, passed Prove it both times and deleted with nothing left behind. The one exception is `wifi-lab`: the maintainer has used it with real adapters, and its automatic test runs on simulated radios. See [TEMPLATES.md](TEMPLATES.md) for the live table.

- `account-compromise-chain` — Wazuh SIEM watching an SSH victim with Atomic Red Team coverage (~6 GB, Docker-only)
- `beast-ransomware-walkthrough` — Wazuh SIEM watching a Beast-shaped ransomware path (~8 GB, Docker-only)
- `linux-kill-chain-phantom` — Wazuh SIEM watching a Linux kill-chain replay (~6 GB, Docker-only)
- `caldera-lite-smoke-lab` — a trimmed Caldera server: web page, login and agent, without the attack library (~1 GB, Docker-only)
- `cve-lab-log4shell` — Apache + Log4j 2.14 + Kali (~4 GB, Docker-only)
- `honeypot-demo-lab` — Cowrie and Dionaea honeypots with a Kali attacker (~2 GB, Docker-only)
- `k8s-attack-range` — Single-node k3s + Kubernetes Goat (22 scenarios) + Kali (~4 GB, Docker-only)
- `malware-triage-lab` — isolated analysis container + fake-internet sandbox (~1 GB, Docker-only)
- `network-standin-smoke-lab` — one router stand-in and one client (~1 GB, Docker-only)
- `ransomware-intrusion-linux-lab` — Elastic/Kibana hunt over a synthetic double-extortion intrusion, without Windows guests (~3 GB, Docker-only)
- `solarwinds-walkthrough-lab` — a supply-chain attack on a monitoring server, shaped like Sunburst (~2 GB, Docker-only)
- `frr-smoke-lab` — one FRR router and a live static route, the smallest routing lab (~0.4 GB, Docker-only)
- `llm-red-team-range` — shop chatbot on a local model, prompt injection, Wazuh alerts, in Docker (~9 GB, no API key)
- `smart-factory` — two OpenPLC controllers, a FUXA control screen, two test cameras, a firewall between the zones and Wazuh, in Docker (~10 GB)
- `splunk-walkthrough-lab` — a Splunk server that receives the logs of a Linux victim, and a Kali attacker (~6 GB, Docker-only)
- `wan-sim` — three branch offices joined by real OSPF routers, in Docker (~1.3 GB)
- `the-beacon` — C2 beacon detection drill: one VMware victim VM; attacker is your own licensed Kali + Cobalt Strike team server (BYO, LabForge does not touch it). Before deploying the implant, put the victim and attacker VMs on a host-only network with no internet access, and take a snapshot of the clean victim. LabForge automates snapshots for Docker and Vagrant VM labs; snapshot the BYO attacker yourself with `vmrun`.
- `dfir-lab` — Windows 10 with Sysmon, a Splunk server that receives its logs, and Kali, in VMware (~10 GB)
- `identity-compromise-help-desk` — a help desk password reset in Keycloak that opens a real Windows domain, with Wazuh watching, in VMware (~13 GB)
- `qilin-affiliate-replay` — VPN login, credential theft, share discovery and mass file changes shaped like a Qilin attack, one Wazuh alert per stage, in VMware (~12 GB)
- `edge-breach-to-ransom` — weak VPN machine -> Windows domain controller -> file server, with Wazuh watching each stage, in VMware (~12 GB)
- `red-team-range` — firewall, a web shop with a known hole, a database and a Windows domain, with the connections on the canvas enforced, in VMware (~14 GB)
- `ransomware-intrusion-lab` — Elastic/Kibana SIEM hunt over a synthetic double-extortion intrusion, plus 2 real Windows victims, Docker-only (~10 GB)
- `basic-ad` — DC + 2 Windows 10 workstations + Kali attacker, with weak accounts to attack, in VMware (~10 GB)
- `telecom-ad-rts` — a phone company to break into: IIS portal, SQL Server, certificate authority, public DNS, mail and a Windows domain, on VMware (~16 GB)
- `wifi-lab` — real `hostapd` AP on passed-through hardware; switch live between open/WEP/WPA2/WPA3/WPS/hidden-SSID/MAC-filter/Enterprise scenarios from the dashboard, with a Wazuh SIEM watching (~11 GB, VMware, three USB Wi-Fi adapters)

All 26 bundled templates are supported. One that has not passed the full test shows an "Experimental" badge in the gallery; building it isn't blocked, but a failed or partial result is a finding, not a regression.

Each template is just a JSON file; drop your own next to them.

---

## API

All routes under `/api/v1/`. Live OpenAPI at <http://127.0.0.1:8000/docs>.

Common endpoints:

```
GET    /api/v1/templates
POST   /api/v1/topologies/validate
POST   /api/v1/generate            → zip with Vagrantfile + provisioners
GET    /api/v1/cves/search?q=…     → NVD search
GET    /api/v1/labs                → provisioned-lab state
POST   /api/v1/labs/build          → kick off a build in the background
```

---

## CLI

```bash
labforge templates pull basic-ad --output basic-ad.json
labforge run basic-ad.json
labforge status basic-ad
labforge destroy basic-ad
```

---

## Development

For working on LabForge itself, run the API and the web interface separately:

```bash
pnpm install
pip install uv && uv venv
pnpm run setup        # API + agent Python deps via uv
pnpm dev              # → API on :8000, web on :3000, concurrently
# or, in two terminals:
pnpm dev:api
pnpm dev:web
```

Open <http://127.0.0.1:3000>.

```bash
pnpm typecheck                        # web + schema
pnpm --filter @labforge/web dev

# Backend
cd apps/api && uv run pytest
cd apps/api && uv run ruff check .
```

The Zod schema (`packages/schema/src/index.ts`) and Pydantic schema
(`packages/schema/python/labforge_schema/topology.py`) must stay in sync.

---

## License

For authorised security testing and education. Do not deploy the generated
vulnerable hosts to public networks.

