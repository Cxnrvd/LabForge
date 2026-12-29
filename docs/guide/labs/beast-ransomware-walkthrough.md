# Beast ransomware walkthrough

The publicly reported Beast playbook, from an exposed service to mass file changes.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 9 | 8 GB | Docker | Advanced |

## What it covers

- Credential theft and lateral movement
- Destroyed backups and mass file changes
- Following the attack in Wazuh

## Network

![Beast ransomware walkthrough on the canvas](../../pictures/beast-ransomware-walkthrough-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| wazuh-indexer | 10.88.0.10 | Ubuntu 22.04 |
| wazuh-manager | 10.88.0.11 | Ubuntu 22.04 |
| wazuh-dashboard | 10.88.0.12 | Ubuntu 22.04 |
| wazuh-certgen | 10.88.0.13 | Ubuntu 22.04 |
| wazuh-secadmin | 10.88.0.14 | Ubuntu 22.04 |
| exposed-app | 10.88.0.20 | Ubuntu 22.04 |
| virt-host | 10.88.0.21 | Ubuntu 22.04 |
| dc-stand-in | 10.88.0.22 | Ubuntu 22.04 |
| attacker | 10.88.0.100 | Kali Linux |

## In LabForge

Running:

![Beast ransomware walkthrough running](../../pictures/beast-ransomware-walkthrough-running.webp)

After **Run the checks**:

![Beast ransomware walkthrough proven](../../pictures/beast-ransomware-walkthrough-proven.webp)

[All labs](README.md)
