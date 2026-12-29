# Telecom AD Red Team Range

A made-up phone company: from a search box on the portal to the finance director's mailbox.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 8 | 15.5 GB | VMware | Advanced |

## What it covers

- Learning a network from its public DNS (T1590.002)
- SQL injection (T1190)
- Passwords left in scripts (T1552.001)
- A certificate template that is too open, known as ESC1 (T1649)
- Copying and cracking domain password hashes (T1003.006, T1110.002)
- Reading mail with a stolen login (T1114.002)

## Network

![Network of Telecom AD Red Team Range](../../pictures/telecom-ad-rts-network.webp)

192.168.70.0/24. Domain labforge.local, public zone northtel.example. The firewall publishes the portal but does not separate the machines.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| kali | 192.168.70.100 | Kali Linux | attacker |
| DNS01 | 192.168.70.5 | Ubuntu 22.04, BIND 9 | machine |
| fw01 | 192.168.70.2 | Ubuntu 22.04, firewall | firewall or helper |
| IIS01 | 192.168.70.10 | Server 2019, IIS portal | machine |
| MSSQL01 | 192.168.70.15 | Server 2019, SQL Server | machine |
| DC01 | 192.168.70.20 | Server 2019, AD, DNS | domain controller |
| CA01 | 192.168.70.25 | Server 2019, AD CS | machine |
| MAIL01 | 192.168.70.30 | Ubuntu 22.04, Postfix, Dovecot | machine |

## Connections

| From | To | Port |
|---|---|---|
| kali | DNS01 | DNS 53 |
| kali | fw01 | HTTP 80 |
| fw01 | IIS01 | HTTP 80 |
| IIS01 | MSSQL01 | 1433 |
| MSSQL01 | DC01 | Kerberos 88 |
| IIS01 | DC01 | Kerberos 88 |
| CA01 | DC01 | LDAP 389 |
| MAIL01 | DC01 | LDAP 389 |

## What it looks like

What Kali can see.

![What Kali can see.](../../pictures/telecom-ad-rts-port-scan.webp)

The firewall publishes the portal.

![The firewall publishes the portal.](../../pictures/telecom-ad-rts-firewall-rules.webp)

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

## Inside the machines

The customer portal, the only page the company shows to the outside.

![The customer portal, the only page the company shows to the outside.](../../pictures/telecom-ad-rts-inside-portal.webp)

The public name server.

![The public name server.](../../pictures/telecom-ad-rts-inside-dns01.webp)

The mail server.

![The mail server.](../../pictures/telecom-ad-rts-inside-mail01.webp)

The domain in BloodHound: which accounts and computers belong to which groups.

![The domain in BloodHound: which accounts and computers belong to which groups.](../../pictures/telecom-ad-rts-inside-domain-map.webp)

[All labs](README.md)
