# LabForge

Build a cyber range on your own computer. Pick one of 35 labs or draw your own network, click **Generate lab**, and LabForge starts real virtual machines and containers. No cloud account and no shared servers.

![The Telecom range on the canvas with its attack path in red and the domain controller selected](docs/pictures/canvas.webp)

[Quick start](#quick-start) · [The labs](#the-labs) · [Pictures of every lab](docs/guide/labs/README.md) · [Installing](docs/guide/install.md)

Pick a lab, build it, check it, attack it, and see the alert:

![A lab from the first click to the alert in Wazuh](docs/pictures/labforge-clip.webp)

## How it works

**1. Pick a lab, or draw your own.** Each card shows the machines, the memory it needs and the level. Every lab opens on the canvas as a copy, so change what you like.

![The Templates page](docs/pictures/templates.webp)

Click a machine to change its address, VLAN, memory, CVEs and packs. **Attack path** marks in red how an attacker could get in.

![The Smart Factory with its attack path in red and a PLC selected](docs/pictures/canvas-settings.webp)

**2. Launch it and watch it run.** LabForge checks your computer first, then builds. The monitor shows every machine, its address and its open ports. You can pause, take a snapshot, open a console or break things on purpose.

![The Beast lab while it is being built](docs/pictures/building.webp)

![The Smart Factory with all 13 machines running](docs/pictures/smart-factory-running.webp)

**3. Prove it works.** Click **Run the checks**. LabForge looks inside the machines and tells you whether the lab is **Proven**, **Partly proven** or **Not proven**.

![The Smart Factory after its checks passed](docs/pictures/smart-factory-proven.webp)

When something is wrong, it says which machine. Here one server of the Beast lab was stopped, then started again.

![The check fails: virt-host is not running](docs/pictures/check-failed.webp)

![The same check after the server is back](docs/pictures/check-passed.webp)

**4. Delete it in one step.** **Destroy lab** removes the machines, the networks and the lab's folder.

## The labs

17 labs run in Docker and 9 in VMware. Memory is what the lab's machines use, so leave some for your own computer.

### Active Directory and red team

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [Red Team Range](docs/guide/labs/red-team-range.md) | Break into a small company through its web shop (CVE-2017-5638), then reach the Windows domain behind it. | 7 | 14 GB | VMware |
| [Telecom AD Red Team Range](docs/guide/labs/telecom-ad-rts.md) | A made-up phone company: from a search box on the portal to the finance director's mailbox. | 8 | 15.5 GB | VMware |
| [Basic Active Directory](docs/guide/labs/basic-ad.md) | One domain controller, two Windows 10 computers and Kali. Kerberoasting, AS-REP roasting and password reuse. | 4 | 10 GB | VMware |
| [SolarWinds Supply Chain](docs/guide/labs/solarwinds-walkthrough-lab.md) | A supply-chain attack on a monitoring server, shaped like Sunburst. | 3 | 1.8 GB | Docker |

### Ransomware and incident response

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [Edge Breach to Ransom](docs/guide/labs/edge-breach-to-ransom.md) | A weak VPN machine leads to the domain controller, then to the file server. Wazuh watches each stage. | 5 | 12 GB | VMware |
| [Qilin Affiliate Replay](docs/guide/labs/qilin-affiliate-replay.md) | An attack shaped like the Qilin group, with one Wazuh alert per stage. | 5 | 12 GB | VMware |
| [Ransomware Intrusion Hunt](docs/guide/labs/ransomware-intrusion-lab.md) | Hunt a full intrusion in Kibana: about 24,000 events and two real Windows computers. | 7 | 10 GB | Docker |
| [Ransomware Intrusion Hunt, Linux only](docs/guide/labs/ransomware-intrusion-linux-lab.md) | The same hunt without the Windows computers, for smaller machines. | 4 | 3 GB | Docker |
| [Beast Ransomware](docs/guide/labs/beast-ransomware-walkthrough.md) | The publicly reported Beast playbook, from an exposed service to mass file changes. | 9 | 8 GB | Docker |
| [Identity Compromise and Help Desk](docs/guide/labs/identity-compromise-help-desk.md) | A caller talks the help desk into a new password, and it opens a real Windows domain. | 4 | 12 GB | VMware |

### Detection and forensics

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [DFIR Lab](docs/guide/labs/dfir-lab.md) | A Windows 10 computer with Sysmon that sends its logs to Splunk. | 3 | 10 GB | VMware |
| [Account Compromise Chain](docs/guide/labs/account-compromise-chain.md) | A guessed SSH password, a backdoor account, and the Wazuh alerts they leave. | 6 | 5.5 GB | Docker |
| [Linux Kill Chain: Phantom Dropper](docs/guide/labs/linux-kill-chain-phantom.md) | The traces of a Linux rootkit, planted in three stages for you to find. | 7 | 5.8 GB | Docker |
| [Splunk Lab](docs/guide/labs/splunk-walkthrough-lab.md) | A small Splunk server, a Linux victim and an attacker. | 3 | 5.5 GB | Docker |
| [Malware Triage Bench](docs/guide/labs/malware-triage-lab.md) | Harmless samples and a fake internet, with no route to the real one. | 2 | 1 GB | Docker |
| [The Beacon](docs/guide/labs/the-beacon.md) | Find a Cobalt Strike beacon on a Linux victim. You bring your own licensed team server. | 1 | 2 GB | VMware |
| [Honeypot demo](docs/guide/labs/honeypot-demo-lab.md) | Cowrie and Dionaea honeypots that record what an attacker does. | 3 | 1.8 GB | Docker |

### Web, cloud and AI

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [Log4Shell (CVE-2021-44228) Lab](docs/guide/labs/cve-lab-log4shell.md) | A vulnerable Log4j 2 application and a Kali attacker (CVE-2021-44228). | 2 | 4 GB | Docker |
| [Kubernetes Attack Range](docs/guide/labs/k8s-attack-range.md) | Kubernetes Goat, with 22 weak spots, on a small k3s cluster. | 3 | 5.5 GB | Docker |
| [LLM Red Team Range](docs/guide/labs/llm-red-team-range.md) | Talk a shop's chatbot into giving up a secret discount code. No API key needed. | 9 | 9.5 GB | Docker |

### Wi-Fi, factory and networks

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [WiFi Lab](docs/guide/labs/wifi-lab.md) | Real access points on USB adapters: open, WEP, WPA2, WPA3, WPS, hidden, MAC filter and Enterprise. | 5 | 13 GB | VMware |
| [Smart Factory](docs/guide/labs/smart-factory.md) | Two OpenPLC controllers, a control screen and cameras, behind a firewall that watches Modbus. | 13 | 10 GB | Docker |
| [WAN Simulation](docs/guide/labs/wan-sim.md) | Three branch offices joined by OSPF routers. | 5 | 1.2 GB | Docker |

### From real attacks

Environments for attacks that were reported in public. They hold the machines, the logs and the users, and no malware.

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [Bank Heist](docs/guide/labs/bank-heist-lab.md) | A planted computer on a bank's network, next to a make-believe ATM switch. Splunk collects the logs. | 5 | 8 GB | VMware |
| [PAM Backdoor](docs/guide/labs/pam-backdoor-lab.md) | A Linux server whose login modules are watched by Wazuh. You bring the backdoor. | 3 | 8 GB | VMware |
| [Fake CAPTCHA](docs/guide/labs/fake-captcha-lab.md) | An office network and an empty web page, for the trick that makes people run the command themselves. | 5 | 16 GB | VMware |
| [ToddyCat](docs/guide/labs/toddycat-lab.md) | A port authority whose finance files are what the attacker came for. Wazuh watches all three Windows machines. | 5 | 16 GB | VMware |
| [Redis Miners](docs/guide/labs/redis-miner-lab.md) | Two servers with a Redis that anyone can reach, the kind that coin miners look for. | 8 | 7 GB | Docker |
| [WordPress Backdoor](docs/guide/labs/wordpress-backdoor-lab.md) | A bakery's website, for a backdoor that comes back after every clean-up. | 8 | 7.5 GB | Docker |
| [Help Desk Call](docs/guide/labs/help-desk-call-lab.md) | One phone call to the help desk, followed through the tickets, the staff portal and the Windows domain in Splunk. | 4 | 12 GB | VMware |
| [Wind Farm Attack](docs/guide/labs/wind-farm-lab.md) | Two wind farms behind a remote access gateway that still has its first login. | 11 | 9.2 GB | Docker |
| [npm Worm](docs/guide/labs/npm-worm-lab.md) | A small software team with its own Git server, package registry and build runner, cut off from the internet. | 9 | 7.5 GB | Docker |

### Small test labs

| Lab | What you do | Machines | Memory | Runs in |
|---|---|---|---|---|
| [Caldera-lite smoke test](docs/guide/labs/caldera-lite-smoke-lab.md) | One small Caldera server. | 1 | 1 GB | Docker |
| [FRRouting smoke test](docs/guide/labs/frr-smoke-lab.md) | One FRR router. | 1 | 0.4 GB | Docker |
| [pfSense stand-in smoke test](docs/guide/labs/network-standin-smoke-lab.md) | One router stand-in and one client. | 2 | 0.8 GB | Docker |

## What an attack looks like

These come from the [Red Team Range](docs/guide/labs/red-team-range.md). Kali sees one open port, and the web shop behind it runs an old Apache Struts.

![A scan of the company from outside](docs/pictures/red-team-range-scan.webp)

![The web shop runs a command as root](docs/pictures/red-team-range-shop-command.webp)

On the other side, Wazuh watches. This is its dashboard after the attack in the [Beast Ransomware](docs/guide/labs/beast-ransomware-walkthrough.md).

![The Wazuh dashboard after the Beast attack](docs/pictures/beast-ransomware-walkthrough-inside-wazuh-hunting.webp)

You can add a mailbox or a hunting tool to a lab of your own. Here is a phishing mail in a staff mailbox, and a Velociraptor hunt that asks three machines who can log in.

![A phishing mail opened in the mailbox](docs/pictures/phishing-mail.webp)

![The results of a hunt in Velociraptor](docs/pictures/velociraptor-hunt.webp)

Caldera can play the attacker for you. Here it runs the same steps on three machines, one after the other.

![An operation in Caldera](docs/pictures/caldera-operation.webp)

## Build your own

<table><tr><td width="50%"><img src="docs/pictures/packs.webp" alt="Vulnerability packs"><br><b>Packs</b><br>250 vulnerable or realistic pieces to put on a machine, each with its own checks.</td><td width="50%"><img src="docs/pictures/scenarios.webp" alt="Scenarios"><br><b>Scenarios</b><br>Timed attacks with questions and a debrief, or a tabletop exercise with no lab at all.</td></tr></table>

A lab is one JSON file. Save it, share it, or put it next to the others in `packages/schema/templates/`.

## Quick start

**You need:** Git, Node 20+, pnpm 9+, Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Docker Desktop. For the VMware labs, also VMware Workstation or Fusion, and Vagrant with its VMware plugin.

```bash
git clone https://github.com/Cxnrvd/LabForge.git
cd LabForge
pnpm install
pnpm build:web
pnpm desktop
```

The LabForge window opens. Go to **Templates**, pick a lab, then **Use template**, **Generate lab** and **Launch lab**. There is no installer yet.

The first build of a lab downloads what it needs. Wazuh labs take 30 to 40 minutes the first time and a few minutes after that. Labs that download Windows can take two hours the first time.

## More

| Page | What is in it |
|---|---|
| [Installing](docs/guide/install.md) | What you need, and how to install it |
| [Your own images](docs/guide/images.md) | Use ISO, OVA and box files you already have |
| [Your own machine](docs/guide/own-machine.md) | Bring your own Kali, or any other machine, into a lab |
| [API and command line](docs/guide/api-and-cli.md) | The `labforge` command, and running LabForge from scripts |
| [Development](docs/guide/development.md) | Work on LabForge itself |
| [Test results](docs/guide/testing.md) | How each lab was tested |

## License

[MIT](LICENSE). The labs are vulnerable on purpose. Use them for authorised testing and learning only, and never put them on a public network.
