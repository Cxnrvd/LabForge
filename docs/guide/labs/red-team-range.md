# Red Team Range

Break into a small company through its web shop (CVE-2017-5638), then reach the Windows domain behind it.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 7 | 14 GB | VMware | Advanced |

## What it covers

- Scanning through a firewall (T1046)
- Attacking a public web application: Apache Struts, **CVE-2017-5638** (T1190)
- Passwords left in files, and data in databases (T1552.001, T1213.006)
- Tunnelling into a closed network (T1572)
- File shares and reused passwords in a Windows domain (T1135, T1039)

## Network

![Network of Red Team Range](../../pictures/red-team-range-network.webp)

10.84.30.0/24. Every machine enforces the drawn connections. Kali reaches only port 80 of the firewall. For management, fw01 also reaches SMB 445 on both office computers.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| kali | 10.84.30.100 | Kali Linux | attacker |
| fw01 | 10.84.30.2 | Ubuntu 22.04, firewall | firewall or helper |
| web01 | 10.84.30.10 | Ubuntu 22.04, Struts 2.3.31 | machine |
| db01 | 10.84.30.40 | Ubuntu 22.04, MySQL | machine |
| DC01 | 10.84.30.50 | Windows Server 2019, AD, DNS | domain controller |
| WKS01 | 10.84.30.61 | Windows 10, joined, carol | machine |
| WKS02 | 10.84.30.62 | Windows 10, joined, dave | machine |

## Connections

| From | To | Port |
|---|---|---|
| kali | fw01 | HTTP 80 |
| fw01 | web01 | 8080 |
| web01 | db01 | MySQL 3306 |
| web01 | DC01 | SMB 445 |
| fw01 | DC01 | 445 management |
| DC01 | WKS01 | domain |
| DC01 | WKS02 | domain |

## What it looks like

From outside, only port 80 of the firewall answers.

![From outside, only port 80 of the firewall answers.](../../pictures/red-team-range-scan.webp)

The web shop runs a command as root.

![The web shop runs a command as root.](../../pictures/red-team-range-shop-command.webp)

The rules on the firewall, made from the lines on the canvas.

![The rules on the firewall, made from the lines on the canvas.](../../pictures/red-team-range-firewall-rules.webp)

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

## Inside the machines

The web shop's server from outside: the demo app that comes with this old Struts.

![The web shop's server from outside: the demo app that comes with this old Struts.](../../pictures/red-team-range-inside-web-shop.webp)

The firewall: its rules, and five tries by Kali to reach the database server that it dropped. This is the Linux firewall that LabForge uses in place of pfSense.

![The firewall: its rules, and five tries by Kali to reach the database server that it dropped. This is the Linux firewall that LabForge uses in place of pfSense.](../../pictures/red-team-range-inside-fw01.webp)

The database server behind it.

![The database server behind it.](../../pictures/red-team-range-inside-db01.webp)

## In LabForge

Running:

![Red Team Range running](../../pictures/red-team-range-running.webp)

After **Run the checks**:

![Red Team Range proven](../../pictures/red-team-range-proven.webp)

[All labs](README.md)
