# Vulnerability Packs

A pack puts one machine into a known state: a product at a version, the exact conditions of a
CVE, a misconfiguration, or a logging baseline. It is plain data plus templates. Builds render it
the same way every time, with no AI and no guesswork:

- every download is pinned by URL and SHA-256 in `artifacts.lock.json`;
- Docker base images are pinned by digest;
- params are validated against the pack's spec before anything is rendered;
- templates run in a sandboxed Jinja environment where undefined values are errors.

A node uses packs in two ways:

- **Explicitly:** `config.packs: [{id: wordpress, params: {core_version: "5.8.1"}}]` (the canvas Packs tab).
- **Through a CVE:** a CVE listed in `config.cves` resolves to the best pack that lists that CVE
  and runs on the node's provider and OS. A CVE with no pack gets a documented stub and a warning.

## Layout

```
library/
  artifacts.lock.json        # name -> {url, sha256, size}
  <pack-id>/
    pack.yaml                # the spec (folder name must equal id)
    docker/Dockerfile.j2     # optional: Docker platform build context (*.j2 files are rendered)
    linux/install.sh.j2      # optional: VM install script (bash, runs as root)
    windows/install.ps1.j2   # optional: VM install script (PowerShell)
```

Extra pack folders can be added with `LABFORGE_PACK_DIRS` (a JSON list of paths). Packs there are
loaded after the library and may `extends` library packs.

## pack.yaml

| Field | Meaning |
|---|---|
| `id`, `version`, `title`, `description` | identity |
| `kind` | `product`, `cve`, `misconfig`, `baseline` or `lure` |
| `cves` | CVE ids this pack reproduces (exact resolution) |
| `fidelity` | `real` (the vulnerable software itself), `equivalent`, `artifacts-only`, `notes-only` |
| `extends: {pack, with}` | start from another pack; `with` fixes params a node cannot override |
| `params` | `str`, `int`, `bool`, `enum`, `version`, `secret`, `list` (with `items`), plus `default`, `values`, `default_from: node.password`, `required` |
| `matches` | `{vendor, product, version_param}`: the NVD CPE this product pack installs, so a CVE's version ranges can suggest it |
| `exposes` | ports and protocols the attacker should reach (feeds validation and the monitor) |
| `requires` / `requires_absent` | roles, node types or other packs needed or forbidden on the machine; `reachable_from_attacker` (default true) |
| `provided_by_roles` | roles that already produce this state (the pack then adds nothing but its checks) |
| `artifacts` | names from the lock file that the pack downloads (templates may expand to several names) |
| `attack_tags`, `telemetry`, `notes` | what an analyst should expect to see; shown in the UI and README |
| `platforms.docker` | `image` (pinned) **or** `build` (a folder), `ports`, `env`, `healthcheck`, `command` |
| `platforms.linux` / `platforms.windows` | `script` and an `os` list (empty = any) |
| `verify` | post-build checks: `http`, `tcp`, `file`, `command`, `service`, each with optional `for_each` |

### Templates

Templates see `params`, `node` (hostname, ip, os, credentials), `topology`, `pack` and
`endpoints`. The filters `bash_q` and `ps_q` quote values for shells. The helpers are:

- `{{ fetch("name", "/dest/path") }}` downloads a pinned artifact: it copies from the local mirror
  if present, else fetches from the pinned URL, and fails on a hash mismatch.
- `{{ artifact("name") }}` returns the artifact's lock entry.

`{% include "other-file" %}` reads from the pack folder (and from the packs it extends).

### Checks

Checks are read-only. They prove the state (a version string, a config line, a listening port)
without exploiting anything. They are rendered to `verify/<host>.sh` in the lab workspace and run
from the monitor's **Checks** tab, or with `POST /api/v1/labs/{id}/verify`.

## Example

```yaml
id: cve-2021-41773
kind: cve
cves: [CVE-2021-41773]
title: Path traversal and RCE in Apache httpd 2.4.49
fidelity: real
extends:
  pack: apache-httpd
  with: {version: "2.4.49", grant_root_access: true, enable_cgi: true}
verify:
  - type: file
    name: filesystem root is granted
    path: /usr/local/apache2/conf/httpd.conf
    expect_regex: "Require all granted"
```

## Commands

Run these from `apps/api`:

```
python -m labforge_core.packs list               # every pack, its kind, fidelity and platforms
python -m labforge_core.packs check              # load, validate and render every pack for every platform
python -m labforge_core.packs artifacts          # what is pinned and what is mirrored
python -m labforge_core.packs fetch [NAME...]    # download into the mirror (.labforge/mirror), checking sha256
python -m labforge_core.packs lock NAME URL      # download once and pin a new artifact
```

`check` also runs as a test (`tests/test_packs.py`), so a broken pack fails CI.

## Adding a pack

1. Copy the closest existing pack folder and rename it; set `id` to the folder name.
2. Pin every download with `python -m labforge_core.packs lock NAME URL`, and pin images by digest.
3. Add `verify` checks that prove the vulnerable condition, not just that the service is up.
4. Run `python -m labforge_core.packs check` and the test suite.
5. Build it once for real (Docker or VM) and run the checks from the monitor.
