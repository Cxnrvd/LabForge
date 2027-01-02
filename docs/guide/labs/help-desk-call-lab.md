# Help Desk Call

One phone call to the help desk, followed through the tickets, the staff portal and the Windows domain in Splunk.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 4 | 12 GB | VMware | Intermediate |

The ticket list is at http://idp:8090 and the staff portal at http://idp:8080. The company and its people are made up.

## What it covers

- A caller who pretends to be an employee (T1566.004)
- A password that is changed for the wrong person (T1098)
- The same login in the portal and in Windows (T1078.002)
- Following one person through three logs in Splunk

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| splunk01 | 10.84.80.10 | Ubuntu 22.04 | Splunk |
| DC01 | 10.84.80.21 | Windows Server 2019 | Domain controller of labforge.local, with a Finance folder |
| idp | 10.84.80.20 | Ubuntu 22.04 | Keycloak and the ticket list |
| kali | 10.84.80.66 | Kali Linux | The caller |

## Connections

| From | To | Port |
|---|---|---|
| idp | DC01 | 636 |
| kali | idp | 8080 |
| kali | DC01 | 445 |
| idp | splunk01 | 9997 |
| DC01 | splunk01 | 9997 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
