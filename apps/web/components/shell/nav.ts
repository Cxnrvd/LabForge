import type { LucideIcon } from "lucide-react";
import {
  Activity,
  Bug,
  Building2,
  Brush,
  ClipboardCheck,
  Disc3,
  FlaskConical,
  HeartPulse,
  House,
  LayoutTemplate,
  ListChecks,
  Network,
  Package,
  Radar,
  Rocket,
  ScrollText,
  Settings,
  ShieldCheck,
  Stethoscope,
  Swords,
  UserCog,
  Wifi,
} from "lucide-react";

export interface NavItem {
  label: string;
  href: string;
  Icon: LucideIcon;
  /** Key into the live counts, shown as a pill. */
  count?: "templates" | "vendors" | "images";
  /** The page is not built yet; the item shows but cannot be opened. */
  soon?: boolean;
  /** Match only this exact path, not its children. */
  exact?: boolean;
}

export interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

/** Sidebar navigation, as in the designs. */
export const NAV: NavGroup[] = [
  {
    id: "workspace",
    label: "Workspace",
    items: [
      { label: "Home", href: "/", Icon: House, exact: true },
      { label: "Canvas", href: "/build", Icon: Network, exact: true },
      { label: "Labs", href: "/labs", Icon: FlaskConical },
      { label: "Monitor", href: "/monitor", Icon: Activity },
      { label: "Templates", href: "/templates", Icon: LayoutTemplate, count: "templates" },
      { label: "WiFi Lab", href: "/wifi-lab", Icon: Wifi },
    ],
  },
  {
    id: "catalog",
    label: "Catalog",
    items: [
      { label: "Vendors", href: "/vendors", Icon: Building2, count: "vendors" },
      { label: "Images", href: "/images", Icon: Disc3, count: "images" },
      { label: "CVEs", href: "/cves", Icon: Bug },
      { label: "Packs", href: "/packs", Icon: Package },
      { label: "Scenarios", href: "/scenarios", Icon: Swords },
      { label: "Roles", href: "/roles", Icon: UserCog },
    ],
  },
  {
    id: "build",
    label: "Build",
    items: [
      { label: "Validation", href: "/build/validate", Icon: ShieldCheck },
      { label: "Launch", href: "/build/generate", Icon: Rocket },
    ],
  },
  {
    id: "operate",
    label: "Operate",
    items: [
      { label: "Health checks", href: "/health-checks", Icon: HeartPulse },
      { label: "Detection coverage", href: "/detection-coverage", Icon: Radar },
      { label: "Audit log", href: "/audit-log", Icon: ScrollText },
      { label: "Workshops", href: "/workshops", Icon: ClipboardCheck },
    ],
  },
  {
    id: "system",
    label: "System",
    items: [
      { label: "Settings", href: "/settings", Icon: Settings },
      { label: "Setup guide", href: "/onboard", Icon: ListChecks },
      { label: "System check", href: "/doctor", Icon: Stethoscope },
      { label: "Clean up", href: "/cleanup", Icon: Brush },
    ],
  },
];

export function isActive(pathname: string, item: NavItem): boolean {
  if (item.exact) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}
