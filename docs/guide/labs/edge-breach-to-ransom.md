# Edge Breach to Ransom

A weak VPN machine leads to the domain controller, then to the file server. Wazuh watches each stage.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 12 GB | VMware | Advanced |

## What it covers

- Password guessing on an edge machine (T1110.001)
- Passwords left in files (T1552.001)
- Using one machine as a bridge to the next (T1572)
- What ransomware does to a file share, as a harmless copy (T1486)
- Following each stage in Wazuh

## Network

![Network of Edge Breach to Ransom](../../pictures/edge-breach-to-ransom-network.webp)

10.81.30.0/24. Domain labforge.local. Wazuh agents on three machines report to the siem on port 1514.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| affiliate | 10.81.30.40 | Kali Linux | attacker |
| vpn-edge | 10.81.30.5 | Ubuntu 22.04, SSH, plays the VPN | machine |
| lab-dc | 10.81.30.20 | Windows Server 2019, AD, Sysmon | domain controller |
| files | 10.81.30.30 | Ubuntu 22.04, Samba share finance | machine |
| siem | 10.81.30.11 | Ubuntu 22.04, Wazuh server | monitoring |

## Connections

| From | To | Port |
|---|---|---|
| affiliate | vpn-edge | SSH 22 |
| vpn-edge | lab-dc | SMB 445 |
| lab-dc | files | SMB 445 |
| vpn-edge | siem | 1514 |
| lab-dc | siem | 1514 |
| files | siem | 1514 |

## What it looks like

What answers on the network.

![What answers on the network.](../../pictures/edge-breach-to-ransom-port-scan.webp)

The machines Wazuh watches.

![The machines Wazuh watches.](../../pictures/edge-breach-to-ransom-wazuh-agents.webp)

What Wazuh saw during an attack.

![What Wazuh saw during an attack.](../../pictures/edge-breach-to-ransom-wazuh-alerts.webp)

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
