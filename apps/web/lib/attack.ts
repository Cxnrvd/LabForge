/** ATT&CK tactics in kill-chain order. `color` is a design token name. */
export interface Tactic {
  id: string;
  label: string;
  /** Representative technique id, shown beside the name. */
  technique: string;
  color: string;
}

export const TACTICS: readonly Tactic[] = [
  { id: "recon", label: "Reconnaissance", technique: "T1595", color: "--t-recon" },
  { id: "resdev", label: "Resource development", technique: "T1583", color: "--t-resdev" },
  { id: "initial", label: "Initial access", technique: "T1190", color: "--t-initial" },
  { id: "exec", label: "Execution", technique: "T1059", color: "--t-exec" },
  { id: "persist", label: "Persistence", technique: "T1053", color: "--t-persist" },
  { id: "privesc", label: "Privilege escalation", technique: "T1068", color: "--t-privesc" },
  { id: "evasion", label: "Defense evasion", technique: "T1562", color: "--t-evasion" },
  { id: "cred", label: "Credential access", technique: "T1558", color: "--t-cred" },
  { id: "disc", label: "Discovery", technique: "T1083", color: "--t-disc" },
  { id: "lateral", label: "Lateral movement", technique: "T1021", color: "--t-lateral" },
  { id: "collect", label: "Collection", technique: "T1005", color: "--t-collect" },
  { id: "c2", label: "Command and control", technique: "T1071", color: "--t-c2" },
  { id: "exfil", label: "Exfiltration", technique: "T1041", color: "--t-exfil" },
  { id: "impact", label: "Impact", technique: "T1486", color: "--t-impact" },
];
