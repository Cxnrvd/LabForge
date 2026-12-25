# Template support table

v1 gate: every row must have Build 1 / Build 2 / Prove it / Delete filled from real runs, not inference, before it can be marked supported. The smoke suite only tests single roles; it does not count as a template passing. Docker templates first.

Six v1 points (count: 1/6 fully; 2/6 partly):
1. Every supported template builds twice in a row from a clean install, passes "Prove it" and deletes cleanly. **Partly: 3 supported labs (account-compromise-chain, beast-ransomware-walkthrough, linux-kill-chain-phantom) each hit BUILDS ×2 + `proven` ×2 + clean delete on baa270a (docker-labs run 51862048742). The remaining 23 stay experimental until step 3 adds the real pack checks they need.**
2. Every other template is marked experimental in the app and README. **Met at the schema level (23 of 26 templates are `experimental: true`; the three supported Wazuh labs are not); README lists the supported labs and a test keeps the list in sync with the flags. The gallery and preview dialog render the "Experimental" badge in the Next.js build. Visual verification inside the Electron app is still pending.**
3. A failed or partial build never shows as running or succeeded. **S43 + S44 land this; no clean end-to-end verification yet.**
4. On a freshly wiped Windows machine and a clean Mac folder, follow the README, run `pnpm desktop`, and build a supported Docker lab. **Not met. No packaged installer in v1; a real installer is on the v1.1 list.**
5. Someone outside the project gets a lab running using only the README. **Not met.**
6. CI green on the exact release commit. **ci.yml green on baa270a (S54). docker-labs.yml run 51862048742 (baa270a): all 13 Docker labs pass BUILDS twice + clean delete.**

Verdict column: `experimental` while any of Build 1 / Build 2 / Prove it / Delete is missing or failed. `supported` only after two clean passes + Prove it + Delete on a single commit in CI. "Not tested" is a valid entry; "should work" is not.

Needs column lists the hard prerequisites (RAM, provider, OS, extra hardware or files). RAM is the sum of VM memory_mb (Docker templates still have memory_mb on their nodes for the Vagrant fallback, so the number is an upper bound).

| ID | Runtime | Needs | B1 | B2 | Prove it | Delete | Verdict |
|---|---|---|---|---|---|---|---|
| account-compromise-chain | docker | 5.6 GB RAM | PASS (baa270a) | PASS (baa270a) | `proven` on both | clean | **supported** |
| basic-ad | vagrant+vmware | Windows, 10 GB RAM, vmware_desktop | FAIL 1cf59c6 (S48): DC01 complete, WKS01 killed by rename-reboot race, WKS02 never started | FAIL f35e2cd (S49): DC01 rename returned Windows exit 267014, Vagrant treated as failed command | n/a | n/a | experimental |
| beast-ransomware-walkthrough | docker | 8 GB RAM | PASS (baa270a) | PASS (baa270a) | `proven` on both | clean | **supported** |
| caldera-lite-smoke-lab | docker | 1 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` (no pack checks shipped) | clean | experimental (needs PROVEN check in step 3) |
| cve-lab-log4shell | docker | 4 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `partly` (only reachable verdict today) | clean | experimental (needs PROVEN check in step 3) |
| dfir-lab | vagrant+vmware | Windows, 10 GB RAM, vmware_desktop | not tested (blocked by basic-ad path) | not tested | not tested | not tested | experimental |
| edge-breach-to-ransom | docker | Windows container host, 12.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| frr-smoke-lab | docker | 384 MB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| honeypot-demo-lab | docker | 1.8 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| identity-compromise-help-desk | docker | Windows container host, 11.3 GB RAM | not tested | not tested | not tested | not tested | experimental |
| k8s-attack-range | docker | 5.6 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| linux-kill-chain-phantom | docker | 5.9 GB RAM | PASS (baa270a) | PASS (baa270a) | `proven` on both | clean | **supported** |
| llm-red-team-range | vagrant+virtualbox | 15 GB RAM | not tested | not tested | not tested | not tested | experimental |
| malware-triage-lab | docker | 1 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| network-standin-smoke-lab | docker | 768 MB RAM, pfSense OVA stand-in | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| qilin-affiliate-replay | docker | Windows container host, 12.8 GB RAM | not tested | not tested | not tested | not tested | experimental |
| ransomware-intrusion-lab | docker | Windows container host, 10 GB RAM | not tested | not tested | not tested | not tested | experimental |
| ransomware-intrusion-linux-lab | docker | 3 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| red-team-range | vagrant+virtualbox | Windows, 14.8 GB RAM | not tested (blocked by basic-ad path) | not tested | not tested | not tested | experimental |
| smart-factory | vagrant+virtualbox | 12 GB RAM | not tested | not tested | not tested | not tested | experimental |
| solarwinds-walkthrough-lab | docker | 1.8 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| splunk-walkthrough-lab | docker | 5.6 GB RAM | PASS (6f3eeb1) | PASS (6f3eeb1) | `nothing_to_check` | clean | experimental (needs PROVEN check in step 3) |
| telecom-ad-rts | vagrant+virtualbox | Windows, 17.4 GB RAM | not tested (blocked by basic-ad path) | not tested | not tested | not tested | experimental |
| the-beacon | vagrant+vmware | 2 GB RAM, vmware_desktop | not tested | not tested | not tested | not tested | experimental |
| wan-sim | vagrant+virtualbox | 5.4 GB RAM | not tested | not tested | not tested | not tested | experimental |
| wifi-lab | vagrant+vmware | 13.3 GB RAM, USB 2.0 wifi dongle, VirtualBox Extension Pack | not tested | not tested | not tested | not tested | experimental |

**Windows VMware retest campaign (basic-ad, hard limit reached):** two attempts used. S48 fixed the NAT WinRM lookup race and got DC01 to `LabForge provisioner complete`; S49 tried to drive the rename reboot from inside the provisioner and returned exit 267014. The Windows rename now uses Vagrant's own `reboot: true` provisioner option (S51) — the same pattern the Linux kernel-upgrade step uses — but no Windows run has exercised it. basic-ad / red-team-range / telecom-ad-rts / dfir-lab stay experimental until that one allowed run lands.

**Next:** the Docker-whole-lab CI workflow (`.github/workflows/docker-labs.yml`) runs every lab twice on beta on demand and nightly; a lab that gets two clean passes + Prove it + Delete on a single commit moves to `supported`. Lightest Docker labs first (frr-smoke-lab 384 MB, caldera-lite-smoke-lab 1 GB, malware-triage-lab 1 GB, network-standin-smoke-lab 768 MB, honeypot-demo-lab 1.8 GB, solarwinds-walkthrough-lab 1.8 GB).

A template that will not fit on a GitHub runner gets a note here and moves to a real-machine run.
