# Basic Active Directory

One domain controller, two Windows 10 computers and Kali. Kerberoasting, AS-REP roasting and password reuse.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 4 | 10 GB | VMware | Beginner |

## What it covers

- AS-REP roasting (T1558.004)
- Kerberoasting (T1558.003)
- Cracking passwords offline (T1110.002)
- Password reuse and domain administrator rights (T1078.002, T1021.006)

## Network

![Network of Basic Active Directory](../../pictures/basic-ad-network.webp)

192.168.56.0/24. Domain labforge.local. All four machines share one network.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| kali | 192.168.56.100 | Kali Linux | attacker |
| DC01 | 192.168.56.10 | Windows Server 2019, AD, DNS | domain controller |
| WKS01 | 192.168.56.20 | Windows 10, joined, alice | machine |
| WKS02 | 192.168.56.21 | Windows 10, joined, bob | machine |

## Connections

| From | To | Port |
|---|---|---|
| kali | DC01 | Kerberos 88, LDAP 389, SMB 445 |
| WKS01 | DC01 | domain |
| WKS02 | DC01 | domain |
| kali | WKS01 | SMB 445, WinRM 5985 |
| kali | WKS02 | SMB 445, WinRM 5985 |

## What it looks like

The network as Kali sees it.

![The network as Kali sees it.](../../pictures/basic-ad-kali-network.webp)

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
