# PAM Backdoor

A Linux server whose login modules are watched by Wazuh. You bring the backdoor.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 3 | 8 GB | VMware | Intermediate |

files01 is the file server of a four-person company that builds playgrounds. Its people log in from their own computers every few minutes and work with the files in `/srv/team`. The company and its people are made up.

The four office computers are not machines of their own. They are extra addresses of siem, ending in 31 to 34.

Follows the Plague backdoor. There is no malware in the lab.

## What it covers

- Login modules as a way back in (T1556.003)
- Sessions that leave no trace (T1070)
- File watching and audit logs in Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| siem | 10.84.20.10 | Ubuntu 22.04 | Wazuh |
| files01 | 10.84.20.20 | Ubuntu 22.04 | File server of the team, SSH |
| kali | 10.84.20.66 | Kali Linux | Attacker |

## Connections

| From | To | Port |
|---|---|---|
| files01 | siem | 1514 |
| siem, as the four office computers | files01 | 22 |
| kali | files01 | 22 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
