# Identity Compromise and Help Desk

A caller talks the help desk into a new password, and it opens a real Windows domain.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 4 | 12 GB | VMware | Advanced |

## What it covers

- Social engineering of a help desk (T1098)
- One password for the portal and the Windows domain (T1078.002)
- Reading data from a share (T1039)
- Finding the reset and the logins in Wazuh

## Network

![Network of Identity Compromise and Help Desk](../../pictures/identity-compromise-help-desk-network.webp)

10.83.30.0/24. Domain labforge.local. The staff portal uses the accounts of the Windows domain.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| operator | 10.83.30.40 | Kali Linux | attacker |
| idp | 10.83.30.20 | Ubuntu 22.04, Keycloak | machine |
| lab-dc | 10.83.30.21 | Windows Server 2019, AD | domain controller |
| siem | 10.83.30.11 | Ubuntu 22.04, Wazuh | monitoring |

## Connections

| From | To | Port |
|---|---|---|
| operator | idp | HTTP 8080 |
| operator | lab-dc | SMB 445 |
| idp | lab-dc | LDAPS 636 |
| idp | siem | 1514 |
| lab-dc | siem | 1514 |

## What it looks like

The network as the staff portal sees it.

![The network as the staff portal sees it.](../../pictures/identity-compromise-help-desk-portal-network.webp)

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

## Inside the machines

The login page of the staff portal.

![The login page of the staff portal.](../../pictures/identity-compromise-help-desk-inside-staff-portal.webp)

Sysmon events in Event Viewer on the domain controller.

![Sysmon events in Event Viewer on the domain controller.](../../pictures/identity-compromise-help-desk-inside-lab-dc-sysmon.webp)

[All labs](README.md)
