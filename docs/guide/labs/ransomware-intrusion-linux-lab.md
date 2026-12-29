# Ransomware Intrusion Hunt, Linux only

The same hunt without the Windows computers, for smaller machines.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 4 | 3 GB | Docker | Intermediate |

## What it covers

- Hunting in Kibana with 17 saved searches
- Password spraying, remote desktop and lateral movement in the logs (T1110.003, T1021.001)
- Credential theft and Kerberoasting in the logs (T1003.001, T1558.003)
- Data theft, deleted backups and encryption in the logs (T1048, T1490, T1486)

## Network

![Ransomware Intrusion Hunt, Linux only on the canvas](../../pictures/ransomware-intrusion-linux-lab-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| elastic | 10.250.10.10 | Ubuntu 22.04 |
| kibana | 10.250.10.11 | Ubuntu 22.04 |
| replay | 10.250.10.12 | Ubuntu 22.04 |
| analyst | 10.250.10.20 | Ubuntu 22.04 |

## Inside the machines

Kibana with the company's logs.

![Kibana with the company's logs.](../../pictures/ransomware-intrusion-linux-lab-inside-kibana-discover.webp)

The analyst's machine counts the events.

![The analyst's machine counts the events.](../../pictures/ransomware-intrusion-linux-lab-inside-analyst.webp)

## In LabForge

Running:

![Ransomware Intrusion Hunt, Linux only running](../../pictures/ransomware-intrusion-linux-lab-running.webp)

After **Run the checks**:

![Ransomware Intrusion Hunt, Linux only proven](../../pictures/ransomware-intrusion-linux-lab-proven.webp)

[All labs](README.md)
