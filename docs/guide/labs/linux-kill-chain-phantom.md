# Linux Kill Chain: Phantom Dropper

The traces of a Linux rootkit, planted in three stages for you to find.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 7 | 5.8 GB | Docker | Advanced |

## What it covers

- Finding a preloaded library and a changed file time
- A program that hides behind another name
- File monitoring in Wazuh

## Network

![Linux Kill Chain: Phantom Dropper on the canvas](../../pictures/linux-kill-chain-phantom-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| wazuh-indexer | 10.77.9.10 | Ubuntu 22.04 |
| wazuh-certgen | 10.77.9.13 | Ubuntu 22.04 |
| wazuh-secadmin | 10.77.9.14 | Ubuntu 22.04 |
| wazuh-manager | 10.77.9.11 | Ubuntu 22.04 |
| wazuh-dashboard | 10.77.9.12 | Ubuntu 22.04 |
| benign-c2 | 10.77.9.30 | Ubuntu 22.04 |
| victim | 10.77.9.20 | Ubuntu 22.04 |

## Inside the machines

The Wazuh dashboard after the attack.

![The Wazuh dashboard after the attack.](../../pictures/linux-kill-chain-phantom-inside-wazuh-hunting.webp)

The attacker's server hears from the victim at regular times.

![The attacker's server hears from the victim at regular times.](../../pictures/linux-kill-chain-phantom-inside-c2-log.webp)

## In LabForge

Running:

![Linux Kill Chain: Phantom Dropper running](../../pictures/linux-kill-chain-phantom-running.webp)

After **Run the checks**:

![Linux Kill Chain: Phantom Dropper proven](../../pictures/linux-kill-chain-phantom-proven.webp)

[All labs](README.md)
