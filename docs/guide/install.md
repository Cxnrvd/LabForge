# Installing

## What you need

- [Git](https://git-scm.com/downloads)
- [Node](https://nodejs.org) 20 or newer
- [pnpm](https://pnpm.io/installation) 9 or newer
- [Python](https://www.python.org/downloads/) 3.12 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/)

For the VMware labs, also:

- VMware Workstation (Windows, Linux) or VMware Fusion (Mac)
- [Vagrant](https://developer.hashicorp.com/vagrant/install) 2.4 or newer
- The [Vagrant VMware plugin and utility](https://developer.hashicorp.com/vagrant/docs/providers/vmware/installation)

VMware Workstation keeps deleted labs in its list and opens no new machines when too many pile up. On
Windows, **Settings, Providers, Clean up VMware's list** removes them. Close VMware first.
LabForge also does this by itself when it starts, if VMware is closed.

Labs with Windows machines need an Intel or AMD computer.

## Install and open

```bash
git clone https://github.com/Cxnrvd/LabForge.git
cd LabForge
pnpm install
pnpm build:web
pnpm desktop
```

The LabForge window opens. Go to **Templates** and pick a lab.

Next time, open a terminal in the `LabForge` folder and run `pnpm desktop`.
