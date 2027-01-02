# npm Worm

A small software team with its own Git server, package registry and build runner, cut off from the internet.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 9 | 7.5 GB | Docker | Intermediate |

Follows the Shai-Hulud worm. There is no worm in the lab, the secrets are made up, and none of the team's machines can reach the internet.

## What it covers

- A package with something extra in it (T1195.002)
- Secrets in files and in builds (T1552)
- How one developer's computer reaches every build
- Published packages and builds in Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| wazuh-manager | 10.84.70.50 | Container | Wazuh |
| wazuh-indexer | 10.84.70.51 | Container | Wazuh |
| wazuh-dashboard | 10.84.70.52 | Container | Wazuh |
| wazuh-certgen | 10.84.70.53 | Container | Wazuh |
| wazuh-secadmin | 10.84.70.54 | Container | Wazuh |
| git01 | 10.84.70.20 | Container | Gitea |
| registry01 | 10.84.70.21 | Container | Verdaccio, a private npm registry |
| build01 | 10.84.70.22 | Container | Installs and tests every new commit |
| dev01 | 10.84.70.30 | Container | Developer's computer with three projects |

## Connections

| From | To | Port |
|---|---|---|
| dev01 | git01 | 3000 |
| dev01 | registry01 | 4873 |
| build01 | git01 | 3000 |
| build01 | registry01 | 4873 |
| dev01 | wazuh-manager | 1514 |
| registry01 | wazuh-manager | 1514 |
| build01 | wazuh-manager | 1514 |

[All labs](README.md)
