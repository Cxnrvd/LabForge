# Fake CAPTCHA

An office network and an empty web page, for the trick that makes people run the command themselves.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 16 GB | VMware | Intermediate |

The office belongs to Penrose Lane Books, a small publisher. Alice and Bob open and copy their files during the day, which shows up in Splunk. The company and its people are made up.

The page at http://news-reader.example is empty. Put your own in `/var/www/lure` on Kali.

## What it covers

- A web page that talks a user into running a command (T1204.004)
- PowerShell and Sysmon logs in Splunk
- What one click means for a whole domain

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| splunk01 | 10.84.30.11 | Ubuntu 22.04 | Splunk |
| DC01 | 10.84.30.10 | Windows Server 2019 | Domain controller of labforge.local, Editorial and Finance shares |
| WKS01 | 10.84.30.20 | Windows 10 | Computer of Alice Hartley, editor |
| WKS02 | 10.84.30.21 | Windows 10 | Computer of Bob Mercer, royalties |
| kali | 10.84.30.66 | Kali Linux | Attacker, web page |

## Connections

| From | To | Port |
|---|---|---|
| WKS01 | DC01 | 88, 445 |
| WKS02 | DC01 | 88, 445 |
| WKS01 | kali | 80 |
| WKS02 | kali | 80 |
| DC01 | splunk01 | 9997 |
| WKS01 | splunk01 | 9997 |
| WKS02 | splunk01 | 9997 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

[All labs](README.md)
