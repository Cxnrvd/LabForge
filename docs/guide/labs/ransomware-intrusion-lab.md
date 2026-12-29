# Ransomware Intrusion Hunt

Hunt a full intrusion in Kibana: about 24,000 events and two real Windows computers.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 7 | 10 GB | Docker | Intermediate |

> The two Windows computers download Windows once, which takes about 35 to 45 minutes.

## What it covers

- Hunting in Kibana with 17 saved searches
- Password spraying, remote desktop and lateral movement in the logs (T1110.003, T1021.001)
- Credential theft and Kerberoasting in the logs (T1003.001, T1558.003)
- Data theft, deleted backups and encryption in the logs (T1048, T1490, T1486)
- Sysmon and Windows logs from two real computers

## Network

![Network of Ransomware Intrusion Hunt](../../pictures/ransomware-intrusion-lab-network.webp)

10.250.10.0/24. Runs in Docker. The story comes as made-up log events. The two Windows 10 machines are real and send their own logs.

## Machines

| Name | Address | System and role | Part |
|---|---|---|---|
| replay | 10.250.10.12 | loads about 24,000 events | firewall or helper |
| elastic | 10.250.10.10 | Elasticsearch 9200 | monitoring |
| kibana | 10.250.10.11 | Kibana, 17 saved searches | monitoring |
| analyst | 10.250.10.20 | analyst shell | machine |
| kali | 10.250.10.30 | Kali Linux | attacker |
| ws-acc-014 | 10.250.10.31 | Windows 10, Sysmon | machine |
| ws-ops-003 | 10.250.10.32 | Windows 10, Sysmon | machine |

## Connections

| From | To | Port |
|---|---|---|
| replay | elastic | bulk load 9200 |
| kibana | elastic | 9200 |
| analyst | elastic | 9200 |
| ws-acc-014 | elastic | Winlogbeat 9200 |
| ws-ops-003 | elastic | Winlogbeat 9200 |
| kali | ws-acc-014 | RDP 3389, SMB 445, WinRM 5985 |
| kali | ws-ops-003 | SMB 445, WinRM 5985 |

## Inside the machines

Kibana with the company's logs.

![Kibana with the company's logs.](../../pictures/ransomware-intrusion-lab-inside-kibana-discover.webp)

Sysmon events on one of the two Windows computers.

![Sysmon events on one of the two Windows computers.](../../pictures/ransomware-intrusion-lab-inside-ws-acc-014-sysmon.webp)

## In LabForge

After **Run the checks**:

![Ransomware Intrusion Hunt proven](../../pictures/ransomware-intrusion-lab-proven.webp)

[All labs](README.md)
