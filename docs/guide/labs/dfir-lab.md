# DFIR Lab

A Windows 10 computer with Sysmon that sends its logs to Splunk.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 3 | 10 GB | VMware | Beginner |

## What it covers

- Timeline analysis
- Reading Windows event logs and Sysmon in Splunk
- Writing detections

## Network

![DFIR Lab on the canvas](../../pictures/dfir-lab-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| kali | 192.168.58.100 | Kali Linux |
| ENDPOINT01 | 192.168.58.20 | Windows 10 |
| splunk01 | 192.168.58.50 | Ubuntu 22.04 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

## Inside the machines

Sysmon events on the Windows computer.

![Sysmon events on the Windows computer.](../../pictures/dfir-lab-inside-endpoint01-sysmon.webp)

[All labs](README.md)
