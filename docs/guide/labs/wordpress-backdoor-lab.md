# WordPress Backdoor

A bakery's website, for a backdoor that comes back after every clean-up.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 8 | 7.5 GB | Docker | Beginner |

There is no backdoor in the lab. A clean copy of the files and the posts is in `/var/backups` on web01.

## What it covers

- A backdoor in the files of a website (T1505.003)
- Finding what puts it back
- Comparing a site with its clean copy
- File watching in Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| wazuh-manager | 10.84.50.50 | Container | Wazuh |
| wazuh-indexer | 10.84.50.51 | Container | Wazuh |
| wazuh-dashboard | 10.84.50.52 | Container | Wazuh |
| wazuh-certgen | 10.84.50.53 | Container | Wazuh |
| wazuh-secadmin | 10.84.50.54 | Container | Wazuh |
| db01 | 10.84.50.30 | Container | MySQL |
| web01 | 10.84.50.20 | Container | WordPress |
| kali | 10.84.50.66 | Container | Attacker |

## Connections

| From | To | Port |
|---|---|---|
| kali | web01 | 80 |
| web01 | db01 | 3306 |
| web01 | wazuh-manager | 1514 |

[All labs](README.md)
