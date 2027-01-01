# PAM Backdoor

A Linux server whose login modules are watched by Wazuh. You bring the backdoor.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 3 | 8 GB | VMware | Intermediate |

Follows the Plague backdoor. There is no malware in the lab.

## What it covers

- Login modules as a way back in (T1556.003)
- Sessions that leave no trace (T1070)
- File watching and audit logs in Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| siem | 10.84.20.10 | Ubuntu 22.04 | Wazuh |
| files01 | 10.84.20.20 | Ubuntu 22.04 | Four normal users, SSH |
| kali | 10.84.20.66 | Kali Linux | Attacker |

## Connections

| From | To | Port |
|---|---|---|
| files01 | siem | 1514 |
| kali | files01 | 22 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
