# Bank Heist

A planted computer on a bank's network, next to a make-believe ATM switch. Splunk collects the logs.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 8 GB | VMware | Intermediate |

Follows the UNC2891 case that Group-IB wrote about. The bank, its people and its cards are made up, and the ATM switch is a small program that only behaves like one.

## What it covers

- A device plugged into the network (T1200)
- A monitoring account that can log in everywhere (T1078)
- Processes hidden with a mount (T1564.013)
- Linux login and audit logs in Splunk

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| splunk01 | 10.84.10.10 | Ubuntu 22.04 | Splunk |
| netmon | 10.84.10.20 | Ubuntu 22.04 | Logs in to every server once a minute |
| mail | 10.84.10.30 | Ubuntu 22.04 | Postfix and Dovecot |
| atm-switch | 10.84.10.40 | Ubuntu 22.04 | Answers withdrawals on port 8583 |
| desk-print | 10.84.10.66 | Ubuntu 22.04 | The planted computer |

## Connections

| From | To | Port |
|---|---|---|
| netmon | mail | 22 |
| netmon | atm-switch | 22 |
| desk-print | atm-switch | 8583 |
| desk-print | netmon | 22 |
| desk-print | mail | 25 |
| netmon | splunk01 | 9997 |
| mail | splunk01 | 9997 |
| atm-switch | splunk01 | 9997 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
