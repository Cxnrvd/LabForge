# Template support table

v1 gate: every row must have Build 1 / Build 2 / Prove it / Delete filled from real runs, not inference, before it can be marked supported. The smoke suite only tests single roles; it does not count as a template passing. Docker templates first.

Six v1 points (count: 0/6):
1. Every supported template builds twice in a row from a clean install, passes "Prove it" and deletes cleanly. **Not met.**
2. Every other template is marked experimental in the app and README. **Not met.**
3. A failed or partial build never shows as running or succeeded. **S43 + S44 land this; no clean end-to-end verification yet.**
4. Desktop app installs, opens, and builds a Docker lab on clean Windows and clean Mac. **Not met.**
5. Someone outside the project gets a lab running using only the README. **Not met.**
6. CI green on the exact release commit. **CI green on d173a19 (not a release).**

Build 1 / Build 2 / Prove it / Delete: "not tested" where no real run exists. Needs column is the hard prerequisites (RAM, provider, OS, extra hardware or files). RAM is the sum of VM memory_mb (Docker templates still have memory_mb on their nodes for the Vagrant fallback, so the number is an upper bound).

| ID | Runtime | Needs | B1 | B2 | Prove it | Delete | Verdict |
|---|---|---|---|---|---|---|---|
| account-compromise-chain | docker | 5.6 GB RAM | not tested | not tested | not tested | not tested | experimental |
| basic-ad | vagrant+vmware | Windows, 10 GB RAM, vmware_desktop, vagrant-vmware-utility | FAIL 1cf59c6 (S48): DC01 complete, WKS01 killed by rename-reboot race, WKS02 never started | FAIL f35e2cd (S49): DC01 rename reboot returned Windows exit 267014, Vagrant treats as failed command, lab aborted | n/a | n/a | **experimental** — see reason field |
| beast-ransomware-walkthrough | docker | 8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| caldera-lite-smoke-lab | docker | 1 GB RAM | not tested | not tested | not tested | not tested | experimental |
| cve-lab-log4shell | docker | 4 GB RAM | not tested | not tested | not tested | not tested | experimental |
| dfir-lab | vagrant+vmware | Windows, 10 GB RAM, vmware_desktop | not tested | not tested | not tested | not tested | experimental |
| edge-breach-to-ransom | docker | Windows container host, 12.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| frr-smoke-lab | docker | 384 MB RAM | not tested | not tested | not tested | not tested | experimental |
| honeypot-demo-lab | docker | 1.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| identity-compromise-help-desk | docker | Windows container host, 11.3 GB RAM | not tested | not tested | not tested | not tested | experimental |
| k8s-attack-range | docker | 5.6 GB RAM | not tested | not tested | not tested | not tested | experimental |
| linux-kill-chain-phantom | docker | 5.9 GB RAM | not tested | not tested | not tested | not tested | experimental |
| llm-red-team-range | vagrant+virtualbox | 15 GB RAM | not tested | not tested | not tested | not tested | experimental |
| malware-triage-lab | docker | 1 GB RAM | not tested | not tested | not tested | not tested | experimental |
| network-standin-smoke-lab | docker | 768 MB RAM, pfSense OVA stand-in | not tested | not tested | not tested | not tested | experimental |
| qilin-affiliate-replay | docker | Windows container host, 12.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| ransomware-intrusion-lab | docker | Windows container host, 10 GB RAM | not tested | not tested | not tested | not tested | experimental |
| ransomware-intrusion-linux-lab | docker | 3 GB RAM | not tested | not tested | not tested | not tested | experimental |
| red-team-range | vagrant+virtualbox | Windows, 14.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| smart-factory | vagrant+virtualbox | 12 GB RAM | not tested | not tested | not tested | not tested | experimental (template already flagged in its name) |
| solarwinds-walkthrough-lab | docker | 1.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| splunk-walkthrough-lab | docker | 5.6 GB RAM | not tested | not tested | not tested | not tested | experimental |
| telecom-ad-rts | vagrant+virtualbox | Windows, 17.4 GB RAM | not tested | not tested | not tested | not tested | experimental |
| the-beacon | vagrant+vmware | 2 GB RAM, vmware_desktop | not tested | not tested | not tested | not tested | experimental |
| wan-sim | vagrant+virtualbox | 5.4 GB RAM | not tested | not tested | not tested | not tested | experimental |
| wifi-lab | vagrant+vmware | 13.3 GB RAM, USB 2.0 wifi dongle | not tested | not tested | not tested | not tested | experimental |

Every row is "experimental" until a real two-in-a-row pass lands here. "Not tested" is a valid entry; "should work" is not.

Next entries: Docker templates on the owner's own host (no retest machine dependency), starting with the lightest (frr-smoke-lab, caldera-lite-smoke-lab, malware-triage-lab, network-standin-smoke-lab). Windows VMware templates move only when basic-ad passes end-to-end or is marked experimental.
