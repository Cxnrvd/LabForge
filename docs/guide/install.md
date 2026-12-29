# Installing

> On Windows, Docker Desktop (WSL2) is the main path. Install Node 20, pnpm 9,
> Python 3.12, `uv`, and Docker Desktop; VM labs also need Vagrant plus
> VirtualBox or VMware Workstation (`winget install Hashicorp.Vagrant Oracle.VirtualBox`).
> If VirtualBox fails with `VERR_NEM_VM_CREATE_FAILED`, Hyper-V and WSL2 are
> sharing the CPU: use VMware or turn Hyper-V off for a while.
> If VMware Workstation is set to always run as administrator, LabForge starts
> its machines without a window. Untick that box in the properties of
> `vmware.exe` (Compatibility) to see them.

## Open it like an app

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

## Apple Silicon (Mac) VM builds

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

## Or with Docker

```bash
docker compose up --build -d
```

Same two ports, no Python toolchain on your host.
