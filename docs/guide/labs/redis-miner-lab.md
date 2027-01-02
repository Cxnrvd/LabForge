# Redis Miners

Two servers with a Redis that anyone can reach, the kind that coin miners look for.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 8 | 7 GB | Docker | Beginner |

The servers belong to a small tea shop on the web. Customers fill carts, pay and log in the whole time. The shop and its customers are made up.

There is no miner in the lab. Redis is not opened to your computer, only to the lab's own network.

## What it covers

- A database without a password that runs as root (T1190)
- Files that Redis writes for the attacker, such as a cron job
- Somebody else's program using the processor (T1496)
- File watching in Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| wazuh-manager | 10.84.40.50 | Container | Wazuh |
| wazuh-indexer | 10.84.40.51 | Container | Wazuh |
| wazuh-dashboard | 10.84.40.52 | Container | Wazuh |
| wazuh-certgen | 10.84.40.53 | Container | Wazuh |
| wazuh-secadmin | 10.84.40.54 | Container | Wazuh |
| cache01 | 10.84.40.20 | Container | Redis with the shopping carts, SSH and cron |
| cache02 | 10.84.40.21 | Container | Redis with the logged-in customers, SSH and cron |
| kali | 10.84.40.66 | Container | Attacker |

## Connections

| From | To | Port |
|---|---|---|
| kali | cache01 | 6379 |
| kali | cache02 | 6379 |
| cache01 | cache02 | 6379 |
| cache01 | wazuh-manager | 1514 |
| cache02 | wazuh-manager | 1514 |

[All labs](README.md)
