# ToddyCat

A small port authority, for the story of ToddyCat: a group that hides in ordinary services, moves from one computer to the next and takes documents away.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 16 GB | VMware | Intermediate |

Larkmoor Port Authority is choosing a company to dredge its north channel. The offers, the budget and the invoices are on Bob's computer, because the file server is full. Alice from IT has administrator rights there. Alice and Bob open and copy files during the day. The port and its people are made up.

The lab has no attack in it. You bring your own.

The finance files are in `C:\Users\Public\Documents\Finance` on WKS02. Nine of them are less than three weeks old and two are older. They get new dates when Windows starts, or once a day, if the last time was more than three days ago. That replaces them, so keep your own changes in another folder.

## What it covers

- Services that run a file of the attacker (T1543.003)
- A scheduled task on another computer (T1053.005)
- Recent documents, collected and packed (T1005, T1560.001)
- Windows, Sysmon and PowerShell logs in Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| siem | 10.84.60.11 | Ubuntu 22.04 | Wazuh |
| DC01 | 10.84.60.10 | Windows Server 2019 | Domain controller of labforge.local, IT share |
| WKS01 | 10.84.60.20 | Windows 10 | Computer of Alice Moreau, IT support, with 7-Zip |
| WKS02 | 10.84.60.21 | Windows 10 | Computer of Bob Tanaka, finance officer, with the finance files |
| kali | 10.84.60.66 | Kali Linux | Attacker |

## Connections

| From | To | Port |
|---|---|---|
| WKS01 | DC01 | 88 |
| WKS02 | DC01 | 88 |
| WKS01 | WKS02 | 445 |
| WKS01 | kali | 8080 |
| DC01 | siem | 1514 |
| WKS01 | siem | 1514 |
| WKS02 | siem | 1514 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
