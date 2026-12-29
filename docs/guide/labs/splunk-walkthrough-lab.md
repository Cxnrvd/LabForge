# Splunk walkthrough lab

A small Splunk server, a Linux victim and an attacker.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 3 | 5.5 GB | Docker | Intermediate |

## What it covers

- Getting Linux logs into Splunk
- Finding a password attack in the logs

## Network

![Splunk walkthrough lab on the canvas](../../pictures/splunk-walkthrough-lab-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| splunk | 10.90.0.10 | Ubuntu 22.04 |
| victim | 10.90.0.20 | Ubuntu 22.04 |
| attacker | 10.90.0.100 | Kali Linux |

## Inside the machines

Splunk with the login log of the victim.

![Splunk with the login log of the victim.](../../pictures/splunk-walkthrough-lab-inside-splunk-events.webp)

The wrong passwords, found with one search.

![The wrong passwords, found with one search.](../../pictures/splunk-walkthrough-lab-inside-splunk-failed.webp)

## In LabForge

Running:

![Splunk walkthrough lab running](../../pictures/splunk-walkthrough-lab-running.webp)

After **Run the checks**:

![Splunk walkthrough lab proven](../../pictures/splunk-walkthrough-lab-proven.webp)

[All labs](README.md)
