import type { NodeType } from "@labforge/schema";

import type { IsoSymbol } from "@/lib/icons/iso";

export type PaletteGroup = "endpoints" | "network" | "security" | "ics";

export interface PaletteItem {
  id: string;
  label: string;
  hint: string;
  group: PaletteGroup;
  icon: IsoSymbol;
  /** The real node type. Variant tiles reuse an existing type, they never add one. */
  type: NodeType;
  /** Roles and label set on the new node so the icon variant and provisioning follow. */
  roles?: string[];
  nodeLabel?: string;
}

export const PALETTE_GROUPS: { id: PaletteGroup | "all"; label: string }[] = [
  { id: "all", label: "All" },
  { id: "endpoints", label: "Endpoints" },
  { id: "network", label: "Network" },
  { id: "security", label: "Security" },
  { id: "ics", label: "ICS and OT" },
];

export const PALETTE_ITEMS: readonly PaletteItem[] = [
  { id: "workstation", label: "Workstation", hint: "Windows or Linux desktop", group: "endpoints", icon: "workstation", type: "workstation" },
  { id: "laptop", label: "Laptop", hint: "Mobile endpoint", group: "endpoints", icon: "laptop", type: "workstation", nodeLabel: "Laptop" },
  { id: "attacker", label: "Attacker", hint: "Kali, Parrot", group: "endpoints", icon: "attacker", type: "attacker" },
  { id: "target", label: "Target", hint: "Intentionally vulnerable", group: "endpoints", icon: "target", type: "target" },
  { id: "server", label: "Server", hint: "Generic Linux server", group: "endpoints", icon: "server", type: "server" },
  { id: "webserver", label: "Web server", hint: "HTTP, app tier", group: "endpoints", icon: "webserver", type: "server", roles: ["nginx"], nodeLabel: "Web server" },
  { id: "firewall", label: "Firewall", hint: "pfSense, OPNsense", group: "network", icon: "firewall", type: "firewall" },
  { id: "router", label: "Router", hint: "Routing, VLANs", group: "network", icon: "router", type: "router" },
  { id: "proxy", label: "Proxy", hint: "Reverse proxy", group: "network", icon: "proxy", type: "server", roles: ["nginx"], nodeLabel: "Proxy" },
  { id: "ap", label: "Access point", hint: "WiFi, WPA lab", group: "network", icon: "ap", type: "router", roles: ["hostapd"], nodeLabel: "Access point" },
  { id: "internet", label: "Internet", hint: "External network", group: "network", icon: "globe", type: "internet" },
  { id: "siem", label: "SIEM", hint: "Splunk, Elastic", group: "security", icon: "siem", type: "server", roles: ["splunk"], nodeLabel: "SIEM" },
  { id: "xdr", label: "XDR", hint: "Wazuh", group: "security", icon: "xdr", type: "server", roles: ["wazuh"], nodeLabel: "XDR" },
  { id: "dc", label: "Domain ctrl", hint: "Active Directory", group: "security", icon: "dcserver", type: "domain_controller" },
  { id: "fileserver", label: "File server", hint: "SMB share", group: "security", icon: "fileserver", type: "server", roles: ["samba"], nodeLabel: "File server" },
  { id: "database", label: "Database", hint: "MySQL, Postgres", group: "security", icon: "db", type: "database" },
  { id: "plc", label: "PLC", hint: "OpenPLC, ICS", group: "ics", icon: "plc", type: "ics_plc" },
  { id: "hmi", label: "HMI", hint: "Operator panel", group: "ics", icon: "hmi", type: "ics_hmi" },
  { id: "camera", label: "IP camera", hint: "Surveillance", group: "ics", icon: "camera", type: "camera" },
];

export const ZONE_TILES = [
  { shape: "rectangle", label: "Rectangle" },
  { shape: "ellipse", label: "Ellipse" },
  { shape: "triangle", label: "Triangle" },
  { shape: "cloud", label: "Cloud" },
] as const;
