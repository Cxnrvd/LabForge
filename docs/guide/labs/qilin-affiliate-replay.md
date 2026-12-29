# Qilin Affiliate Replay

An attack shaped like the Qilin group, with one Wazuh alert per stage.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 12 GB | VMware | Advanced |

## What it covers

- A first login through a VPN machine
- Copying password data from a domain controller, known as DCSync (T1003.006)
- Finding file shares (T1135)
- What ransomware does to a file share, as a harmless copy (T1486)
- Following each stage in Wazuh

## Network

![Network of Qilin Affiliate Replay](../../pictures/qilin-affiliate-replay-network.webp)

10.80.30.0/24. Domain labforge.local. Wazuh agents on three machines report to the siem on port 1514.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| affiliate | 10.80.30.40 | Kali Linux | attacker |
| vpn-edge | 10.80.30.5 | Ubuntu 22.04, plays the VPN | machine |
| lab-dc | 10.80.30.20 | Windows Server 2019, AD | domain controller |
| files | 10.80.30.30 | Ubuntu 22.04, Samba | machine |
| siem | 10.80.30.11 | Ubuntu 22.04, Wazuh | monitoring |

## Connections

| From | To | Port |
|---|---|---|
| affiliate | vpn-edge | SSH 22 |
| affiliate | lab-dc | SMB 445, WinRM 5985 |
| affiliate | files | SMB 445 |
| vpn-edge | siem | 1514 |
| lab-dc | siem | 1514 |
| files | siem | 1514 |

## What it looks like

The network as the VPN machine sees it.

![The network as the VPN machine sees it.](../../pictures/qilin-affiliate-replay-vpn-network.webp)

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

## Inside the machines

Sysmon events in Event Viewer on the domain controller.

![Sysmon events in Event Viewer on the domain controller.](../../pictures/qilin-affiliate-replay-inside-lab-dc-sysmon.webp)

[All labs](README.md)
