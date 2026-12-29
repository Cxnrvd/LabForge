# SolarWinds supply-chain walkthrough

A supply-chain attack on a monitoring server, shaped like Sunburst.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 3 | 1.8 GB | Docker | Advanced |

## What it covers

- Planting a plugin on a monitoring server
- A beacon that waits before it calls out
- Watching command-and-control traffic leave

## Network

![SolarWinds supply-chain walkthrough on the canvas](../../pictures/solarwinds-walkthrough-lab-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| orion | 10.92.0.10 | Ubuntu 22.04 |
| benign-c2 | 10.92.0.20 | Ubuntu 22.04 |
| attacker | 10.92.0.100 | Kali Linux |

## Inside the machines

The attacker's server hears from the backdoor.

![The attacker's server hears from the backdoor.](../../pictures/solarwinds-walkthrough-lab-inside-c2-log.webp)

## In LabForge

Running:

![SolarWinds supply-chain walkthrough running](../../pictures/solarwinds-walkthrough-lab-running.webp)

After **Run the checks**:

![SolarWinds supply-chain walkthrough proven](../../pictures/solarwinds-walkthrough-lab-proven.webp)

[All labs](README.md)
