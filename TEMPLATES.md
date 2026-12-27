# Template support table

v1 gate: every row must have Build 1 / Build 2 / Prove it / Delete filled from real runs, not inference, before it can be marked supported. The smoke suite only tests single roles; it does not count as a template passing. Docker templates first.

Six v1 points (count: 1/6 fully; 2/6 partly):
1. Every supported template builds twice in a row from a clean install, passes "Prove it" and deletes cleanly. **Partly: 12 of 26 labs are supported. Eight of them passed on GitHub, a Mac and a Windows computer on the same version (324a204): two builds, `proven` both times, the exercise, and a deliberate break that Prove it noticed. `wifi-lab` is supported on the maintainer's own use with real adapters, plus a GitHub test on simulated radios. The other 14 stay experimental until they pass the same test.**
2. Every other template is marked experimental in the app and README. **Met at the schema level (14 of 26 templates are `experimental: true`; the 12 supported labs are not); README lists the supported labs and a test keeps the list in sync with the flags. The gallery and preview dialog render the "Experimental" badge in the Next.js build. Visual verification inside the Electron app is still pending.**
3. A failed or partial build never shows as running or succeeded. **S43 + S44 land this; no clean end-to-end verification yet.**
4. On a freshly wiped Windows machine and a clean Mac folder, follow the README, run `pnpm desktop`, and build a supported Docker lab. **Not met. No packaged installer in v1; a real installer is on the v1.1 list.**
5. Someone outside the project gets a lab running using only the README. **Not met.**
6. CI green on the exact release commit. **ci.yml green on baa270a (S54). docker-labs.yml run 51862048742 (baa270a): all 13 Docker labs pass BUILDS twice + clean delete.**

Verdict column: `experimental` while any of Build 1 / Build 2 / Prove it / Delete is missing or failed. `supported` only after two clean passes + Prove it + Delete on a single commit. "Not tested" is a valid entry; "should work" is not.

Needs column lists the hard prerequisites (RAM, provider, OS, extra hardware or files). RAM is the sum of VM memory_mb (Docker templates still have memory_mb on their nodes for the Vagrant fallback, so the number is an upper bound).

| ID | Runtime | Needs | B1 | B2 | Prove it | Delete | Verdict |
|---|---|---|---|---|---|---|---|
| account-compromise-chain | docker | 5.6 GB RAM | PASS (baa270a) | PASS (baa270a) | `proven` on both | clean | **supported** |
| basic-ad | vagrant+vmware | Windows, 10 GB RAM, vmware_desktop | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| beast-ransomware-walkthrough | docker | 8 GB RAM | PASS (baa270a) | PASS (baa270a) | `proven` on both | clean | **supported** |
| caldera-lite-smoke-lab | docker | 1 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| cve-lab-log4shell | docker | 4 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| dfir-lab | vagrant+vmware | Windows, 10 GB RAM, vmware_desktop | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| edge-breach-to-ransom | vagrant+vmware | Windows, 12 GB RAM, vmware_desktop | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| frr-smoke-lab | docker | 384 MB RAM | PASS on GitHub (420edf0) | PASS on GitHub (420edf0) | `proven` on both | clean | experimental (Mac and Windows rerun open) |
| honeypot-demo-lab | docker | 1.8 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| identity-compromise-help-desk | vagrant+vmware | Windows, 13 GB RAM, vmware_desktop | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| k8s-attack-range | docker | 5.6 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| linux-kill-chain-phantom | docker | 5.9 GB RAM | PASS (baa270a) | PASS (baa270a) | `proven` on both | clean | **supported** |
| llm-red-team-range | docker | 9 GB RAM | PASS on GitHub (420edf0) | PASS on GitHub (420edf0) | `proven` on both | clean | experimental (Mac and Windows rerun open) |
| malware-triage-lab | docker | 1 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| network-standin-smoke-lab | docker | 768 MB RAM, pfSense OVA stand-in | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| qilin-affiliate-replay | vagrant+vmware | Windows, 12 GB RAM, vmware_desktop | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| ransomware-intrusion-lab | docker | Windows container host, 10 GB RAM | not finished | not finished | not finished | not finished | experimental (whole lab still has to pass on Windows) |
| ransomware-intrusion-linux-lab | docker | 3 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| red-team-range | vagrant+vmware | Windows, 14.3 GB RAM, vmware_desktop | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| smart-factory | docker | 10 GB RAM | PASS on GitHub (420edf0) | PASS on GitHub (420edf0) | `proven` on both | clean | experimental (Mac and Windows rerun open) |
| solarwinds-walkthrough-lab | docker | 1.8 GB RAM | PASS (324a204) | PASS (324a204) | `proven` on both | clean | **supported** |
| splunk-walkthrough-lab | docker | 5.6 GB RAM | PASS on GitHub (420edf0) | PASS on GitHub (420edf0) | `proven` on both | clean | experimental (Mac and Windows rerun open) |
| telecom-ad-rts | vagrant+vmware | Windows, 15.5 GB RAM | not finished | not finished | not finished | not finished | experimental (machine setup passes on GitHub at e42a34f; whole lab still has to pass on VMware on Windows) |
| the-beacon | vagrant+vmware | 2 GB RAM, vmware_desktop | not tested | not tested | not tested | not tested | experimental (needs a Cobalt Strike server) |
| wan-sim | docker | 1.3 GB RAM | PASS on GitHub (420edf0) | PASS on GitHub (420edf0) | `proven` on both | clean | experimental (Mac and Windows rerun open) |
| wifi-lab | vagrant+vmware | 13.3 GB RAM, vmware_desktop, three USB Wi-Fi adapters | not recorded | not recorded | setup, checks, exercise and all 11 scenarios pass on GitHub with simulated radios (9d12bd8) | not recorded | **supported** (used by the maintainer with real adapters) |

A lab becomes `supported` when two builds, Prove it, the exercise, a deliberate break and the delete pass on one commit on GitHub (`docker-labs.yml`, `electron-labs.yml`, `windows-vm-labs.yml`), on a Mac and on a Windows computer. A lab that a system cannot run says so here, and then has to pass on Windows.
