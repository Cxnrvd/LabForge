"use client";

import * as React from "react";
import Link from "next/link";

import { Icon, type IconName } from "@/components/dashboard/nav-icons";
import { IsoIcon } from "@/components/icons/IsoIcon";
import { cn } from "@/lib/utils/cn";
import { activeNavHref } from "@/lib/utils/nav";

interface NavEntry {
  href: string;
  label: string;
  icon: IconName;
  /** Which live value feeds the trailing badge, if any. */
  badge?: "labs" | "templates" | "vendors" | "images" | "canvas" | "monitor";
}

interface NavGroup {
  id: string;
  label: string;
  items: NavEntry[];
}

const GROUPS: NavGroup[] = [
  {
    id: "workspace",
    label: "Workspace",
    items: [
      { href: "/", label: "Home", icon: "home" },
      { href: "/build", label: "Canvas", icon: "canvas", badge: "canvas" },
      { href: "/labs", label: "Labs", icon: "labs", badge: "labs" },
      { href: "/monitor", label: "Monitor", icon: "monitor", badge: "monitor" },
      {
        href: "/templates",
        label: "Templates",
        icon: "templates",
        badge: "templates",
      },
      { href: "/wifi-lab", label: "WiFi Lab", icon: "wifi" },
    ],
  },
  {
    id: "catalog",
    label: "Catalog",
    items: [
      { href: "/vendors", label: "Vendors", icon: "vendors", badge: "vendors" },
      { href: "/images", label: "Images", icon: "images", badge: "images" },
      { href: "/cves", label: "CVEs", icon: "cves" },
    ],
  },
  {
    id: "build",
    label: "Build",
    items: [
      { href: "/build/validate", label: "Validation", icon: "check" },
      { href: "/build/generate", label: "Launch", icon: "download" },
    ],
  },
  {
    id: "system",
    label: "System",
    items: [
      { href: "/settings", label: "Settings", icon: "settings" },
      { href: "/onboard", label: "Setup guide", icon: "agent" },
      { href: "/doctor", label: "System check", icon: "docs" },
    ],
  },
];

const ALL_HREFS = GROUPS.flatMap((g) => g.items.map((i) => i.href));

const RAIL_KEY = "labforge.sidebar.rail";
const GROUPS_KEY = "labforge.sidebar.closed-groups";
const NARROW = "(max-width: 860px)";

export interface SidebarProps {
  pathname: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  counts: {
    labs?: number;
    templates?: number;
    vendors?: number;
    images?: number;
  };
  runningCount: number;
  activeLab: { id: number; name: string; status: string } | null;
  /** Running and total machines of the active lab, when telemetry exists. */
  labNodes: { up: number; total: number } | null;
  profileName: string;
  initials: string;
  workspaceName: string;
  apiOk: boolean;
  isDark: boolean;
  onToggleTheme: () => void;
  onOpenPalette: () => void;
  paletteCombo: string;
}

function readStored<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    return raw === null ? fallback : (JSON.parse(raw) as T);
  } catch {
    return fallback;
  }
}

function writeStored(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Private mode or full storage: the preference just will not persist.
  }
}

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || !el.tagName) return false;
  return (
    el.tagName === "INPUT" ||
    el.tagName === "TEXTAREA" ||
    el.tagName === "SELECT" ||
    el.isContentEditable
  );
}

export function Sidebar(props: SidebarProps): React.ReactElement {
  const {
    pathname,
    open,
    onOpenChange,
    counts,
    runningCount,
    activeLab,
    labNodes,
    profileName,
    initials,
    workspaceName,
    apiOk,
    isDark,
    onToggleTheme,
    onOpenPalette,
    paletteCombo,
  } = props;

  const asideRef = React.useRef<HTMLElement>(null);
  const navRef = React.useRef<HTMLElement>(null);
  const pillRef = React.useRef<HTMLSpanElement>(null);
  const [rail, setRail] = React.useState(false);
  const [closed, setClosed] = React.useState<string[]>([]);
  const [tip, setTip] = React.useState<{
    text: string;
    x: number;
    y: number;
  } | null>(null);

  // Stored preferences load after mount so server and client markup agree.
  React.useEffect(() => {
    setRail(readStored<boolean>(RAIL_KEY, false));
    setClosed(readStored<string[]>(GROUPS_KEY, []));
  }, []);

  React.useEffect(() => {
    if (!rail) setTip(null);
  }, [rail]);

  const toggleRail = React.useCallback(() => {
    setRail((v) => {
      writeStored(RAIL_KEY, !v);
      return !v;
    });
  }, []);

  const toggleGroup = (id: string): void => {
    setClosed((cur) => {
      const next = cur.includes(id)
        ? cur.filter((g) => g !== id)
        : [...cur, id];
      writeStored(GROUPS_KEY, next);
      return next;
    });
  };

  // The most specific entry wins, so /build/generate lights up Launch and not Canvas too.
  const bestHref = activeNavHref(pathname, ALL_HREFS);

  // Sliding highlight: sits behind the active link.
  const placePill = React.useCallback(() => {
    const nav = navRef.current;
    const pill = pillRef.current;
    if (!nav || !pill) return;
    const a = nav.querySelector<HTMLElement>("a[aria-current='page']");
    if (!a || !a.offsetParent) {
      pill.style.opacity = "0";
      return;
    }
    pill.style.opacity = "1";
    pill.style.height = `${a.offsetHeight}px`;
    pill.style.transform = `translateY(${a.offsetTop}px)`;
  }, []);

  React.useLayoutEffect(() => {
    placePill();
    const t = window.setTimeout(placePill, 280);
    return () => window.clearTimeout(t);
  }, [placePill, bestHref, rail, closed, open, runningCount, counts]);

  React.useEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const ro = new ResizeObserver(placePill);
    ro.observe(nav);
    window.addEventListener("resize", placePill);
    void document.fonts?.ready.then(placePill);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", placePill);
    };
  }, [placePill]);

  // Close the drawer after navigating.
  React.useEffect(() => {
    onOpenChange(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  // Keyboard: [ collapses (never while typing), arrows move through links when focus is in the menu.
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape" && open) {
        onOpenChange(false);
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      if (e.key === "[") {
        if (!window.matchMedia(NARROW).matches) toggleRail();
        return;
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      const nav = navRef.current;
      if (!nav || !nav.contains(document.activeElement)) return;
      const links = Array.from(
        nav.querySelectorAll<HTMLElement>("a.sbx-it"),
      ).filter((l) => l.offsetParent !== null);
      const i = links.indexOf(document.activeElement as HTMLElement);
      const next =
        links[
          Math.max(
            0,
            Math.min(links.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)),
          )
        ];
      if (next) {
        next.focus();
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange, toggleRail]);

  // Swipe in from the left edge to open the drawer, swipe left to close it.
  React.useEffect(() => {
    const aside = asideRef.current;
    if (!aside) return;
    let sx = 0;
    let sy = 0;
    let t0 = 0;
    let dx = 0;
    let mode: "open" | "close" | null = null;
    const scrim = document.querySelector<HTMLElement>(".sbx-scrim");
    const onStart = (e: TouchEvent): void => {
      if (!window.matchMedia(NARROW).matches) return;
      const t = e.touches[0];
      if (!t) return;
      sx = t.clientX;
      sy = t.clientY;
      t0 = Date.now();
      dx = 0;
      mode = aside.classList.contains("sbx-open")
        ? "close"
        : sx < 24
          ? "open"
          : null;
    };
    const onMove = (e: TouchEvent): void => {
      if (!mode) return;
      const t = e.touches[0];
      if (!t) return;
      dx = t.clientX - sx;
      if (Math.abs(t.clientY - sy) > Math.abs(dx) * 1.2 && Math.abs(dx) < 20)
        return;
      const w = aside.offsetWidth;
      const p =
        mode === "open"
          ? Math.max(0, Math.min(1, dx / w))
          : Math.max(0, Math.min(1, 1 + dx / w));
      aside.style.transition = "none";
      aside.style.transform = `translateX(${(p - 1) * 102}%)`;
      if (scrim) {
        scrim.style.transition = "none";
        scrim.style.opacity = String(p);
      }
    };
    const onEnd = (): void => {
      if (!mode) return;
      aside.style.transition = "";
      aside.style.transform = "";
      if (scrim) {
        scrim.style.transition = "";
        scrim.style.opacity = "";
      }
      const fast = Math.abs(dx) / Math.max(1, Date.now() - t0) > 0.5;
      if (
        mode === "open" &&
        (dx > aside.offsetWidth * 0.35 || (fast && dx > 30))
      )
        onOpenChange(true);
      else if (
        mode === "close" &&
        (dx < -aside.offsetWidth * 0.3 || (fast && dx < -30))
      )
        onOpenChange(false);
      mode = null;
    };
    window.addEventListener("touchstart", onStart, { passive: true });
    window.addEventListener("touchmove", onMove, { passive: true });
    window.addEventListener("touchend", onEnd);
    return () => {
      window.removeEventListener("touchstart", onStart);
      window.removeEventListener("touchmove", onMove);
      window.removeEventListener("touchend", onEnd);
    };
  }, [onOpenChange]);

  const onPointerMove = (e: React.PointerEvent<HTMLElement>): void => {
    const el = asideRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty("--mx", `${e.clientX - r.left}px`);
    el.style.setProperty("--my", `${e.clientY - r.top}px`);
  };

  const showTip = (e: React.PointerEvent<HTMLElement>): void => {
    const a = (e.target as HTMLElement).closest<HTMLElement>("a.sbx-it");
    if (
      !a ||
      !rail ||
      e.pointerType === "touch" ||
      window.matchMedia(NARROW).matches
    ) {
      setTip(null);
      return;
    }
    const r = a.getBoundingClientRect();
    setTip({
      text: a.dataset.tip ?? "",
      x: r.right + 10,
      y: r.top + r.height / 2,
    });
  };

  const badgeFor = (e: NavEntry): React.ReactNode => {
    const count = (n: number | undefined): React.ReactNode =>
      n && n > 0 ? <em className="sbx-cnt">{n}</em> : null;
    switch (e.badge) {
      case "labs":
        return count(counts.labs);
      case "templates":
        return count(counts.templates);
      case "vendors":
        return count(counts.vendors);
      case "images":
        return count(counts.images);
      case "canvas":
        return runningCount > 0 ? <em className="sbx-pill">live</em> : null;
      case "monitor":
        return runningCount > 0 ? (
          <i
            className="sbx-ld"
            role="img"
            aria-label={`${runningCount} running`}
          />
        ) : null;
      default:
        return null;
    }
  };

  return (
    <>
      <div
        className={cn("sbx-scrim", open && "sbx-scrim-on")}
        onClick={() => onOpenChange(false)}
        aria-hidden="true"
      />
      <aside
        ref={asideRef}
        className={cn("sbx", rail && "sbx-rail", open && "sbx-open")}
        aria-label="Main navigation"
        onPointerMove={onPointerMove}
      >
        <div className="sbx-spot" aria-hidden="true" />
        <div className="sbx-brand">
          <i className="sbx-mark">
            <IsoIcon name="server" />
          </i>
          <span className="sbx-bt">
            <b>LabForge</b>
            <small>cyber range builder</small>
          </span>
          <button
            type="button"
            className="sbx-col"
            onClick={toggleRail}
            aria-label={rail ? "Expand sidebar" : "Collapse sidebar"}
            title="Collapse ( [ )"
          >
            <Icon name="chevron" size={16} />
          </button>
        </div>

        <button
          type="button"
          className="sbx-find"
          onClick={onOpenPalette}
          aria-label={`Search or jump to (${paletteCombo})`}
        >
          <Icon name="search" size={15} />
          <span>Search or jump to</span>
          <kbd className="kbd">{paletteCombo}</kbd>
        </button>

        <nav
          ref={navRef}
          className="sbx-nv"
          onPointerOver={showTip}
          onPointerLeave={() => setTip(null)}
        >
          <span ref={pillRef} className="sbx-pillbar" aria-hidden="true" />
          {GROUPS.map((g) => {
            const isOpen = !closed.includes(g.id);
            return (
              <section
                key={g.id}
                className={cn("sbx-grp", isOpen && "sbx-grp-open")}
              >
                <button
                  type="button"
                  className="sbx-gh"
                  aria-expanded={isOpen}
                  aria-controls={`sbx-g-${g.id}`}
                  onClick={() => toggleGroup(g.id)}
                >
                  <span>{g.label}</span>
                  <svg
                    width="12"
                    height="12"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M6 9l6 6 6-6" />
                  </svg>
                </button>
                <div className="sbx-gl" id={`sbx-g-${g.id}`} inert={!isOpen}>
                  <div>
                    {g.items.map((e) => {
                      const active = e.href === bestHref;
                      return (
                        <Link
                          key={e.href}
                          href={e.href}
                          className={cn("sbx-it", active && "sbx-on")}
                          aria-current={active ? "page" : undefined}
                          data-tip={e.label}
                        >
                          <Icon name={e.icon} />
                          <b>{e.label}</b>
                          {badgeFor(e)}
                        </Link>
                      );
                    })}
                  </div>
                </div>
              </section>
            );
          })}
        </nav>

        <div className="sbx-foot">
          {activeLab ? (
            <Link
              href={`/monitor/${activeLab.id}`}
              className="sbx-lab"
              data-tip={activeLab.name}
            >
              <span className="sbx-lt">
                <IsoIcon name="dcserver" />
              </span>
              <span className="sbx-li">
                <b>{activeLab.name}</b>
                <small>
                  <i className="sbx-pd" />
                  {activeLab.status}
                  {labNodes
                    ? `, ${labNodes.up} of ${labNodes.total} nodes`
                    : ""}
                  {runningCount > 1 ? `, +${runningCount - 1} more` : ""}
                </small>
              </span>
            </Link>
          ) : (
            <Link href="/labs" className="sbx-lab sbx-lab-idle" data-tip="Labs">
              <span className="sbx-lt">
                <Icon name="labs" size={20} />
              </span>
              <span className="sbx-li">
                <b>No lab running</b>
                <small>Open Labs to start one</small>
              </span>
            </Link>
          )}
          <Link
            href="/settings#profile"
            className="sbx-prof"
            aria-label="Open profile settings"
          >
            <span className="sbx-av">{initials}</span>
            <span className="sbx-pi">
              <b>{profileName || "Set your name"}</b>
              <small>
                <i className={cn("sbx-pd", !apiOk && "sbx-pd-off")} />
                {workspaceName ? `${workspaceName} · ` : ""}
                {apiOk ? "API online" : "API offline"}
              </small>
            </span>
          </Link>
          <button
            type="button"
            className="sbx-th"
            onClick={onToggleTheme}
            aria-label={`Switch to ${isDark ? "light" : "dark"} theme`}
            suppressHydrationWarning
          >
            <Icon name={isDark ? "sun" : "moon"} size={15} />
          </button>
        </div>
      </aside>
      {tip && (
        <div
          className="sbx-tip"
          style={{ left: tip.x, top: tip.y }}
          role="presentation"
        >
          {tip.text}
        </div>
      )}
    </>
  );
}
