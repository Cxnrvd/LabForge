import type { NodeType, OsType } from "@labforge/schema";

import { parseRole } from "@/lib/icons/catalog";

/** Symbol ids in the sprite, without the `x-` prefix. */
export type IsoSymbol =
  | "server"
  | "webserver"
  | "dcserver"
  | "proxy"
  | "workstation"
  | "siem"
  | "laptop"
  | "db"
  | "firewall"
  | "router"
  | "plc"
  | "xdr"
  | "fileserver"
  | "globe"
  | "hmi"
  | "attacker"
  | "camera"
  | "target"
  | "ap";

export type OsChip =
  | "ubuntu"
  | "kali"
  | "pfsense"
  | "opnsense"
  | "splunk"
  | "apache"
  | "mysql"
  | "linux";

/** One symbol per real NodeType. The extra symbols are visual variants only. */
export const ISO_BY_NODE_TYPE: Record<NodeType, IsoSymbol> = {
  workstation: "workstation",
  server: "server",
  domain_controller: "dcserver",
  router: "router",
  firewall: "firewall",
  attacker: "attacker",
  target: "target",
  database: "db",
  ics_plc: "plc",
  ics_hmi: "hmi",
  camera: "camera",
  internet: "globe",
};

const has = (roles: readonly string[], ids: readonly string[]): boolean => {
  const bare = roles.map((r) => parseRole(r).id.toLowerCase());
  return ids.some((id) => bare.some((b) => b === id || b.startsWith(`${id}-`)));
};

/**
 * Symbol for a node. Roles pick a variant (a server with a splunk role shows
 * the SIEM icon). Anything unmapped falls back to `server`.
 */
export function pickIsoSymbol(
  type: NodeType,
  roles: readonly string[] = [],
  label = "",
): IsoSymbol {
  // A palette tile such as "Proxy" or "Laptop" names its variant in the label.
  const l = label.trim().toLowerCase();
  if (type === "server") {
    if (l === "proxy") return "proxy";
  }
  if (type === "workstation" && l === "laptop") return "laptop";
  if (type === "server") {
    if (
      has(roles, [
        "splunk",
        "elastic",
        "elasticsearch",
        "kibana",
        "graylog",
        "siem",
      ])
    )
      return "siem";
    if (has(roles, ["wazuh", "ossec", "xdr", "hids"])) return "xdr";
    if (
      has(roles, [
        "nginx",
        "apache",
        "apache2",
        "httpd",
        "iis",
        "tomcat",
        "webserver",
      ])
    )
      return "webserver";
    if (has(roles, ["samba", "smb", "fileserver", "file-server", "nfs"]))
      return "fileserver";
    if (has(roles, ["squid", "haproxy", "traefik", "proxy", "reverse-proxy"]))
      return "proxy";
  }
  if (
    type === "router" &&
    has(roles, ["hostapd", "ap", "access-point", "wifi"])
  )
    return "ap";
  if (type === "workstation" && has(roles, ["laptop"])) return "laptop";
  return ISO_BY_NODE_TYPE[type] ?? "server";
}

const OS_CHIP_BY_OS: Partial<Record<OsType, OsChip>> = {
  ubuntu_2204: "ubuntu",
  ubuntu_2404: "ubuntu",
  kali_rolling: "kali",
  pfsense_2_7: "pfsense",
  opnsense_24: "opnsense",
  debian_12: "linux",
  centos_stream_9: "linux",
  rhel_9: "linux",
  fedora_40: "linux",
  alpine_latest: "linux",
};

const OS_CHIP_BY_ROLE: Record<string, OsChip> = {
  splunk: "splunk",
  apache: "apache",
  apache2: "apache",
  httpd: "apache",
  mysql: "mysql",
  mariadb: "mysql",
};

/** Chip glyph for the bottom-left overlay, or null so the caller shows two letters. */
export function pickOsChip(
  os: OsType,
  roles: readonly string[] = [],
): OsChip | null {
  for (const r of roles) {
    const hit = OS_CHIP_BY_ROLE[parseRole(r).id.toLowerCase()];
    if (hit) return hit;
  }
  return OS_CHIP_BY_OS[os] ?? null;
}
