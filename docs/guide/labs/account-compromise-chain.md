# Account Compromise Chain

A guessed SSH password, a backdoor account, and the Wazuh alerts they leave.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 6 | 5.5 GB | Docker | Intermediate |

## What it covers

- SSH password guessing and a backdoor account
- Mapping alerts to the Kill Chain and ATT&CK
- Incident response in Wazuh

## Network

![Account Compromise Chain on the canvas](../../pictures/account-compromise-chain-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| wazuh-indexer | 10.70.20.10 | Ubuntu 22.04 |
| wazuh-certgen | 10.70.20.13 | Ubuntu 22.04 |
| wazuh-secadmin | 10.70.20.14 | Ubuntu 22.04 |
| wazuh-manager | 10.70.20.11 | Ubuntu 22.04 |
| wazuh-dashboard | 10.70.20.12 | Ubuntu 22.04 |
| victim | 10.70.20.20 | Ubuntu 22.04 |

## Inside the machines

The Wazuh dashboard after the attack: 20 failed logins and 3 successful ones.

![The Wazuh dashboard after the attack: 20 failed logins and 3 successful ones.](../../pictures/account-compromise-chain-inside-wazuh-hunting.webp)

The same attack sorted by MITRE ATT&CK technique.

![The same attack sorted by MITRE ATT&CK technique.](../../pictures/account-compromise-chain-inside-wazuh-mitre.webp)

## In LabForge

Running:

![Account Compromise Chain running](../../pictures/account-compromise-chain-running.webp)

After **Run the checks**:

![Account Compromise Chain proven](../../pictures/account-compromise-chain-proven.webp)

[All labs](README.md)
