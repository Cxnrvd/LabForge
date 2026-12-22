/** Breadcrumb trail for a path, named as in the sidebar. */
export function breadcrumbFor(pathname: string): string[] {
  if (pathname === "/") return ["Workspace", "Home"];
  const segments = pathname.split("/").filter(Boolean);
  const head = segments[0] ?? "";
  switch (head) {
    case "build":
      if (segments[1] === "validate") return ["Build", "Validation"];
      if (segments[1] === "generate") return ["Build", "Launch"];
      return ["Workspace", "Canvas"];
    case "labs":
      if (segments[2] === "template-diff") return ["Workspace", "Labs", segments[1] ?? "", "Template changes"];
      if (segments[2] === "sheet") return ["Workspace", "Labs", segments[1] ?? "", "Lab sheet"];
      if (segments[2] === "journal") return ["Workspace", "Labs", segments[1] ?? "", "Journal"];
      return segments.length > 1 ? ["Workspace", "Labs", segments[1] ?? ""] : ["Workspace", "Labs"];
    case "monitor":
      return segments.length > 1 ? ["Workspace", "Monitor", segments[1] ?? ""] : ["Workspace", "Monitor"];
    case "templates":
      return ["Workspace", "Templates"];
    case "wifi-lab":
      return ["Workspace", "WiFi Lab"];
    case "webinar":
      return ["Workspace", "WiFi Lab", "Run sheet"];
    case "vendors":
      return ["Catalog", "Vendors"];
    case "images":
      return ["Catalog", "Images"];
    case "cves":
      return ["Catalog", "CVEs"];
    case "packs":
      return ["Catalog", "Packs"];
    case "settings":
      if (segments[1] === "mirror") return ["System", "Settings", "Downloads and mirror"];
      if (segments[1] === "providers") return ["System", "Settings", "Providers"];
      if (segments[1] === "sources") return ["System", "Settings", "Sources"];
      if (segments[1] === "api") return ["System", "Settings", "API"];
      if (segments[1] === "storage") return ["System", "Settings", "Storage"];
      if (segments[1] === "limits") return ["System", "Settings", "Limits"];
      if (segments[1] === "notifications") return ["System", "Settings", "Notifications"];
      return ["System", "Settings"];
    case "tabletop":
      return ["Catalog", "Scenarios", "Tabletop"];
    case "detection-coverage":
      return ["Operate", "Detection coverage"];
    case "health-checks":
      return ["Operate", "Health checks"];
    case "audit-log":
      return ["Operate", "Audit log"];
    case "workshops":
      return ["Operate", "Workshops"];
    case "cleanup":
      return ["System", "Clean up"];
    case "doctor":
      return ["System", "System check"];
    case "onboard":
      return ["System", "Setup guide"];
    case "first-run":
      return ["First run"];
    case "update":
      return ["System", "Update"];
    case "design-system":
      return ["System", "Design system"];
    case "states":
      return ["System", "Empty and error states"];
    case "learn":
      return ["Workspace", "Learn"];
    default:
      return [head.charAt(0).toUpperCase() + head.slice(1)];
  }
}
