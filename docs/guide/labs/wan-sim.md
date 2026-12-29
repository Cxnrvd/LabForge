# WAN Simulation

Three branch offices joined by OSPF routers.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 1.2 GB | Docker | Beginner |

## What it covers

- Reading routing tables and traceroute
- OSPF between branch offices
- Finding and fixing a cut link

## Network

![WAN Simulation on the canvas](../../pictures/wan-sim-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| rtr-hq | 10.120.1.1 | Ubuntu 22.04 |
| rtr-east | 10.120.2.1 | Ubuntu 22.04 |
| rtr-west | 10.120.3.1 | Ubuntu 22.04 |
| srv-east | 10.120.2.10 | Ubuntu 22.04 |
| wks-west | 10.120.3.10 | Ubuntu 22.04 |

## Inside the machines

The head office router and its two neighbours.

![The head office router and its two neighbours.](../../pictures/wan-sim-inside-rtr-hq.webp)

A workstation in the west reaches the east across three routers.

![A workstation in the west reaches the east across three routers.](../../pictures/wan-sim-inside-wks-west.webp)

## In LabForge

After **Run the checks**:

![WAN Simulation proven](../../pictures/wan-sim-proven.webp)

[All labs](README.md)
