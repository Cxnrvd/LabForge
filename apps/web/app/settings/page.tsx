"use client";

/**
 * /settings: profile, workspace, network defaults, default passwords and the NVD key are saved on
 * the server (GET and PUT /api/v1/settings). Appearance, shortcuts and the API token stay in this
 * browser. One Save bar covers every server field and counts the edits waiting.
 */

import * as React from "react";
import Link from "next/link";
import { useTheme } from "next-themes";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { NODE_TYPE_LABELS, NodeType } from "@labforge/schema";

import { PageToolbars } from "@/components/dashboard/AppShell";
import {
  WorkspaceLocation,
  useWorkspace,
} from "@/components/settings/WorkspaceLocation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { DataTable, Td, Th } from "@/components/ui/table";
import {
  api,
  getStoredToken,
  type ApiError,
  type NetworkDefaults,
  type Vendor,
} from "@/lib/api/client";
import { useSaveSettings, useSettings, useVendors } from "@/lib/api/hooks";
import {
  countChanges,
  draftFromSettings,
  firstNodeAddress,
  resetFallback,
  resetNetwork,
  resetRow,
  rowLogin,
  rowSource,
  setRowLogin,
  toUpdate,
  type SettingsDraft,
} from "@/lib/settings/draft";
import { useUiStore } from "@/lib/store/ui-store";
import { cn } from "@/lib/utils/cn";
import {
  SHORTCUTS,
  comboFromEvent,
  comboProblem,
  effectiveCombo,
  formatCombo,
  isMac,
  useShortcutStore,
  type ShortcutId,
} from "@/lib/shortcuts";
import { profileInitials } from "@/lib/utils/profile";

const TOKEN_KEY = "labforge.token";
/** Keys an older LabForge wrote in this browser. Only the Settings page ever read them. */
const LEGACY_WS_NAME = "labforge.workspace-name";
const LEGACY_NVD_KEY = "labforge.nvd-key";

const SECTIONS = [
  { id: "profile", label: "Profile" },
  { id: "workspace", label: "Workspace" },
  { id: "network", label: "Network defaults" },
  { id: "passwords", label: "Default passwords" },
  { id: "nvd", label: "NVD and CVEs" },
  { id: "catalog", label: "Catalog overrides" },
  { id: "api", label: "API access" },
  { id: "appearance", label: "Appearance" },
  { id: "shortcuts", label: "Shortcuts" },
  { id: "data", label: "Data and storage" },
] as const;

const PROVIDERS: Array<NetworkDefaults["provider"]> = [
  "docker",
  "virtualbox",
  "vmware",
  "libvirt",
];

function ls(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function Section({
  id,
  title,
  description,
  tag,
  children,
}: {
  id: string;
  title: string;
  description: string;
  tag: "server" | "browser";
  children: React.ReactNode;
}): React.ReactElement {
  return (
    <section
      id={id}
      className="scroll-mt-4 rounded-xl border border-border bg-card p-5 text-card-foreground"
    >
      <div className="mb-4 flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold">{title}</h2>
          <p className="text-xs text-muted-foreground">{description}</p>
        </div>
        <Chip>
          {tag === "server" ? "Stored on the server" : "This browser only"}
        </Chip>
      </div>
      {children}
    </section>
  );
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}): React.ReactElement {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium">{label}</span>
      {children}
      {hint && (
        <span className="mt-1 block text-xs text-muted-foreground">{hint}</span>
      )}
    </label>
  );
}

const SOURCE_BADGE = {
  custom: { variant: "default", text: "Custom" },
  builtin: { variant: "secondary", text: "Built-in" },
  fallback: { variant: "neutral", text: "Fallback" },
} as const;

/** Click a shortcut to rebind it: the next key combination pressed becomes the new binding. */
function ShortcutsEditor(): React.ReactElement {
  const overrides = useShortcutStore((s) => s.overrides);
  const { rebind, reset, resetAll } = useShortcutStore.getState();
  const [capturing, setCapturing] = React.useState<ShortcutId | null>(null);
  const [problem, setProblem] = React.useState<{
    id: ShortcutId;
    text: string;
  } | null>(null);
  const [mac, setMac] = React.useState(false);
  React.useEffect(() => setMac(isMac()), []);

  React.useEffect(() => {
    if (!capturing) return;
    const onKey = (e: KeyboardEvent): void => {
      e.preventDefault();
      e.stopPropagation();
      if (e.key === "Escape") {
        setCapturing(null);
        setProblem(null);
        return;
      }
      const combo = comboFromEvent(e);
      if (!combo) return; // only a modifier so far
      const text = comboProblem(capturing, combo, overrides);
      if (text) {
        setProblem({ id: capturing, text });
        return;
      }
      rebind(capturing, combo);
      setCapturing(null);
      setProblem(null);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [capturing, overrides, rebind]);

  const changed = Object.keys(overrides).length > 0;
  return (
    <div>
      <ul className="divide-y divide-border text-sm">
        {SHORTCUTS.map((s) => {
          const combo = effectiveCombo(s.id, overrides);
          const active = capturing === s.id;
          return (
            <li key={s.id} className="py-2">
              <div className="flex items-center gap-3">
                <span className="flex-1">
                  {s.label}
                  <span className="ml-2 text-xs text-muted-foreground">
                    {s.scope}
                  </span>
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setProblem(null);
                    setCapturing(active ? null : s.id);
                  }}
                  aria-label={`${s.label}: ${formatCombo(combo, mac).join(" ")}. Click to change.`}
                  className={cn(
                    "min-w-24 rounded border px-2 py-1 font-mono text-xs",
                    active
                      ? "border-foreground bg-foreground/5"
                      : "border-border bg-muted hover:bg-accent",
                  )}
                >
                  {active ? "Press keys..." : formatCombo(combo, mac).join(" ")}
                </button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={!(s.id in overrides)}
                  onClick={() => reset(s.id)}
                >
                  Reset
                </Button>
              </div>
              {problem?.id === s.id && (
                <p role="alert" className="mt-1 text-xs text-destructive">
                  {problem.text}
                </p>
              )}
            </li>
          );
        })}
        <li className="flex items-center gap-3 py-2">
          <span className="flex-1">
            Deselect and close panels
            <span className="ml-2 text-xs text-muted-foreground">Fixed</span>
          </span>
          <kbd className="min-w-24 rounded border border-border bg-muted px-2 py-1 text-center font-mono text-xs">
            Esc
          </kbd>
          <span className="w-[62px]" />
        </li>
      </ul>
      <div className="mt-3">
        <Button
          variant="outline"
          size="sm"
          disabled={!changed}
          onClick={resetAll}
        >
          Reset all shortcuts
        </Button>
      </div>
    </div>
  );
}

const IMAGE_HINT = "name:tag or registry/name:tag";

/** One vendor: a Hide switch and a pinned image field. Each change is saved to the server at once. */
function OverrideRow({ vendor }: { vendor: Vendor }): React.ReactElement {
  const qc = useQueryClient();
  const [image, setImage] = React.useState(vendor.pinned_image ?? "");
  const [error, setError] = React.useState<string | null>(null);
  React.useEffect(
    () => setImage(vendor.pinned_image ?? ""),
    [vendor.pinned_image],
  );

  const save = useMutation<
    Vendor,
    ApiError,
    { hidden: boolean; pinned_image: string | null }
  >({
    mutationFn: (body) => api.putVendorOverride(vendor.id, body),
    onSuccess: () => {
      setError(null);
      void qc.invalidateQueries({ queryKey: ["vendors"] });
      void qc.invalidateQueries({ queryKey: ["summary"] });
    },
    onError: (e) => setError(e.detail),
  });
  const dirty = image.trim() !== (vendor.pinned_image ?? "");

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-40 flex-1">
          <div className="text-sm font-medium">{vendor.label}</div>
          <div className="text-xs text-muted-foreground">{vendor.category}</div>
        </div>
        <Input
          aria-label={`Pinned image for ${vendor.label}`}
          className="h-8 w-64 font-mono text-xs"
          placeholder={IMAGE_HINT}
          value={image}
          onChange={(e) => setImage(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && dirty)
              save.mutate({
                hidden: vendor.hidden,
                pinned_image: image.trim() || null,
              });
          }}
        />
        <Button
          size="sm"
          variant="outline"
          disabled={!dirty || save.isPending}
          onClick={() =>
            save.mutate({
              hidden: vendor.hidden,
              pinned_image: image.trim() || null,
            })
          }
        >
          Pin
        </Button>
        <label className="flex items-center gap-2 text-sm">
          Hidden
          <Switch
            aria-label={`Hide ${vendor.label}`}
            checked={vendor.hidden}
            disabled={save.isPending}
            onCheckedChange={(v) =>
              save.mutate({ hidden: v, pinned_image: vendor.pinned_image })
            }
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="mt-1 text-xs text-destructive">
          {error}
        </p>
      )}
    </li>
  );
}

function CatalogOverrides(): React.ReactElement {
  const vendorsQ = useVendors();
  const [query, setQuery] = React.useState("");
  const all = React.useMemo(() => vendorsQ.data ?? [], [vendorsQ.data]);
  const changed = all.filter((v) => v.hidden || v.pinned_image);
  const q = query.trim().toLowerCase();
  // With no search, show only what is already changed so the section stays short.
  const rows = q
    ? all
        .filter((v) =>
          `${v.label} ${v.id} ${v.category}`.toLowerCase().includes(q),
        )
        .slice(0, 25)
    : changed;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Input
          aria-label="Search vendors to change"
          className="h-8 w-64"
          placeholder={
            all.length ? `Search ${all.length} vendors` : "Search vendors"
          }
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span className="text-xs text-muted-foreground">
          {changed.filter((v) => v.hidden).length} hidden,{" "}
          {changed.filter((v) => v.pinned_image).length} with a pinned image
        </span>
        <Button asChild variant="outline" size="sm">
          <a href="/vendors">Open vendors</a>
        </Button>
      </div>
      {vendorsQ.isError ? (
        <p className="mt-3 text-sm text-destructive">
          Could not load the vendor list.
        </p>
      ) : rows.length === 0 ? (
        <p className="mt-3 text-xs text-muted-foreground">
          {q
            ? "No vendor matches that search."
            : "Nothing is hidden or pinned. Search for a vendor to change it."}
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-border">
          {rows.map((v) => (
            <OverrideRow key={v.id} vendor={v} />
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted-foreground">
        A hidden vendor disappears from the node picker and the sidebar count,
        but nodes that already use it keep working. A pinned image is filled in
        when you add that vendor to a node that has no image chosen yet.
      </p>
    </div>
  );
}

export default function SettingsPage(): React.ReactElement {
  const settingsQ = useSettings();
  const save = useSaveSettings();
  const workspaceQ = useWorkspace();
  const { theme, setTheme } = useTheme();
  const ui = useUiStore();
  const server = settingsQ.data;

  const [draft, setDraft] = React.useState<SettingsDraft | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [mounted, setMounted] = React.useState(false);
  const [token, setToken] = React.useState("");
  const [showToken, setShowToken] = React.useState(false);
  const [showNvd, setShowNvd] = React.useState(false);
  const [legacy, setLegacy] = React.useState<{
    name: string | null;
    nvd: string | null;
  } | null>(null);
  const [importedLegacy, setImportedLegacy] = React.useState(false);
  const importRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    setMounted(true);
    setToken(getStoredToken() ?? "");
    setLegacy({ name: ls(LEGACY_WS_NAME), nvd: ls(LEGACY_NVD_KEY) });
  }, []);

  // Fill the form from the server the first time it answers, and again after every save.
  const serverStamp = server?.updated_at;
  React.useEffect(() => {
    if (server) setDraft(draftFromSettings(server));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverStamp]);

  // A link such as /settings#nvd arrives before the sections exist. Scroll once the form is there.
  const formReady = draft !== null;
  React.useEffect(() => {
    if (!formReady) return;
    const id = window.location.hash.slice(1);
    if (id) document.getElementById(id)?.scrollIntoView({ block: "start" });
  }, [formReady]);

  const patch = (p: Partial<SettingsDraft>): void =>
    setDraft((d) => (d ? { ...d, ...p } : d));
  const changes = server && draft ? countChanges(draft, server) : 0;

  const onSave = (): void => {
    if (!draft || !server) return;
    setError(null);
    save.mutate(toUpdate(draft), {
      onSuccess: () => {
        toast.success("Settings saved");
        if (importedLegacy) {
          try {
            window.localStorage.removeItem(LEGACY_WS_NAME);
            window.localStorage.removeItem(LEGACY_NVD_KEY);
          } catch {
            /* ignore */
          }
          setLegacy({ name: null, nvd: null });
          setImportedLegacy(false);
        }
      },
      onError: (e: ApiError) =>
        setError(e.detail || "The server rejected these settings."),
    });
  };

  const onDiscard = (): void => {
    if (server) setDraft(draftFromSettings(server));
    setError(null);
  };

  const showLegacyBanner =
    !!server?.untouched &&
    !!legacy &&
    (!!legacy.name || !!legacy.nvd) &&
    !importedLegacy;

  const importLegacy = (): void => {
    if (!legacy) return;
    patch({
      ...(legacy.name ? { workspace_name: legacy.name } : {}),
      ...(legacy.nvd ? { nvd_input: legacy.nvd } : {}),
    });
    setImportedLegacy(true);
    toast.info("Imported into the form", {
      description:
        "Check it, then Save changes. Nothing is sent until you save.",
    });
  };

  const removeLegacy = (): void => {
    if (
      !window.confirm(
        "Remove the old LabForge values from this browser? They are not used any more.",
      )
    )
      return;
    try {
      window.localStorage.removeItem(LEGACY_WS_NAME);
      window.localStorage.removeItem(LEGACY_NVD_KEY);
    } catch {
      /* ignore */
    }
    setLegacy({ name: null, nvd: null });
  };

  const saveToken = (v: string): void => {
    setToken(v);
    try {
      if (v) window.localStorage.setItem(TOKEN_KEY, v);
      else window.localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* ignore */
    }
  };

  const copy = async (text: string, what: string): Promise<void> => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(`${what} copied`);
    } catch {
      toast.error("Copy failed");
    }
  };

  const healthQ = useQuery<{ status?: string }>({
    queryKey: ["api-health-settings"],
    queryFn: async () => {
      const res = await fetch("/api/v1/health", { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      return (await res.json()) as { status?: string };
    },
    refetchInterval: 15_000,
    retry: 1,
  });

  const onExport = (): void => {
    if (!server) return;
    const body = {
      app: "labforge",
      exported_at: new Date().toISOString(),
      settings: toUpdate(draftFromSettings(server)),
      browser: {
        ui: {
          snapToGrid: ui.snapToGrid,
          protocolChips: ui.protocolChips,
          arrowheads: ui.arrowheads,
        },
        shortcuts: useShortcutStore.getState().overrides,
      },
    };
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(body, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "labforge-settings.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast.success("Exported labforge-settings.json", {
      description: "The NVD key is not included.",
    });
  };

  const onImportFile = async (file: File): Promise<void> => {
    try {
      const parsed = JSON.parse(await file.text()) as {
        app?: string;
        settings?: ReturnType<typeof toUpdate>;
        browser?: {
          ui?: Record<string, unknown>;
          shortcuts?: Record<string, unknown>;
        };
      };
      const s = parsed.settings;
      if (
        parsed.app !== "labforge" ||
        !s?.network_defaults ||
        !s.credential_defaults
      ) {
        toast.error("That is not a LabForge settings export");
        return;
      }
      setDraft((d) =>
        d
          ? {
              ...d,
              profile_name: s.profile_name ?? d.profile_name,
              profile_initials: s.profile_initials ?? "",
              workspace_name: s.workspace_name ?? d.workspace_name,
              provider: s.network_defaults.provider,
              cidr: s.network_defaults.cidr,
              gateway: s.network_defaults.gateway,
              dns: s.network_defaults.dns.join(", "),
              subnet_size: String(s.network_defaults.subnet_size),
              first_host: String(s.network_defaults.first_host),
              fallback: s.credential_defaults.fallback,
              by_type: s.credential_defaults.by_type,
            }
          : d,
      );
      // Canvas display switches apply at once; they are browser only and not part of the save bar.
      const bu = parsed.browser?.ui;
      if (bu) {
        const next: Partial<
          Record<"snapToGrid" | "protocolChips" | "arrowheads", boolean>
        > = {};
        for (const k of [
          "snapToGrid",
          "protocolChips",
          "arrowheads",
        ] as const) {
          if (typeof bu[k] === "boolean") next[k] = bu[k] as boolean;
        }
        if (Object.keys(next).length) ui.set(next);
      }
      // Rebindings that are still valid on this build apply at once.
      const sc = parsed.browser?.shortcuts;
      if (sc) {
        const store = useShortcutStore.getState();
        store.resetAll();
        for (const def of SHORTCUTS) {
          const c = sc[def.id];
          if (
            typeof c === "string" &&
            !comboProblem(def.id, c, useShortcutStore.getState().overrides)
          )
            store.rebind(def.id, c);
        }
      }
      toast.success("Loaded into the form", {
        description: "Review it, then Save changes.",
      });
    } catch {
      toast.error("Could not read that file");
    }
  };

  const clearBrowser = (): void => {
    if (
      !window.confirm(
        "Clear the canvas autosave and the other LabForge values in this browser? Saved labs on the server are not touched.",
      )
    )
      return;
    try {
      const keys: string[] = [];
      for (let i = 0; i < window.localStorage.length; i++) {
        const k = window.localStorage.key(i);
        if (k && k.startsWith("labforge.") && k !== TOKEN_KEY) keys.push(k);
      }
      keys.forEach((k) => window.localStorage.removeItem(k));
    } catch {
      /* ignore */
    }
    window.location.reload();
  };

  const scrollTo = (id: string): void => {
    document
      .getElementById(id)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
    window.history.replaceState(null, "", `#${id}`);
  };

  if (settingsQ.isError) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6">
          <Callout tone="bad" title="Could not load settings">
            The API did not answer. Check that it is running, then reload.
          </Callout>
        </div>
      </>
    );
  }
  if (!server || !draft) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6 text-sm text-muted-foreground">
          Loading settings...
        </div>
      </>
    );
  }

  const builtin = server.builtin_by_type;
  const first = firstNodeAddress(draft.cidr, draft.first_host);
  const initials = profileInitials(draft.profile_name, draft.profile_initials);

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className="mx-auto flex max-w-5xl gap-8 p-6">
          <nav
            aria-label="Settings sections"
            className="sticky top-0 hidden h-fit w-44 shrink-0 lg:block"
          >
            <ul className="space-y-0.5 text-sm">
              {SECTIONS.map((s) => (
                <li key={s.id}>
                  <a
                    href={`#${s.id}`}
                    onClick={(e) => {
                      e.preventDefault();
                      scrollTo(s.id);
                    }}
                    className="block rounded-md px-2.5 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                  >
                    {s.label}
                  </a>
                </li>
              ))}
            </ul>
            <p className="mb-1 mt-4 px-2.5 text-xs font-medium text-ink-mute">More settings</p>
            <ul className="space-y-0.5 text-sm">
              {[
                ["Providers", "/settings/providers"],
                ["Sources", "/settings/sources"],
                ["API", "/settings/api"],
                ["Storage", "/settings/storage"],
                ["Downloads and mirror", "/settings/mirror"],
                ["Limits", "/settings/limits"],
                ["Notifications", "/settings/notifications"],
              ].map(([label, href]) => (
                <li key={href}>
                  <Link href={href!} className="block rounded-md px-2.5 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground">
                    {label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>

          <div className="min-w-0 flex-1 space-y-5 pb-6">
            <div>
              <h1 className="text-lg font-semibold">Settings</h1>
              <p className="text-xs text-muted-foreground">
                Make LabForge yours. Profile, network and password defaults are
                saved on the server, so they follow you to any browser.
              </p>
            </div>

            {showLegacyBanner && (
              <Callout
                tone="info"
                title="This browser has settings from an older LabForge"
                action={
                  <div className="flex gap-2">
                    <Button size="sm" onClick={importLegacy}>
                      Import from this browser
                    </Button>
                    <Button size="sm" variant="outline" onClick={removeLegacy}>
                      Remove them
                    </Button>
                  </div>
                }
              >
                {[
                  legacy?.name ? `workspace name "${legacy.name}"` : null,
                  legacy?.nvd ? "an NVD key" : null,
                ]
                  .filter(Boolean)
                  .join(" and ")}
                . Nothing is uploaded until you review and save.
              </Callout>
            )}

            <Section
              id="profile"
              title="Profile"
              tag="server"
              description="Shown in the sidebar and on the home page. Nothing here is sent anywhere else."
            >
              <div className="flex items-start gap-4">
                <span
                  className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground"
                  aria-hidden="true"
                >
                  {initials}
                </span>
                <div className="grid flex-1 gap-4 sm:grid-cols-2">
                  <Field label="Display name">
                    <Input
                      value={draft.profile_name}
                      maxLength={64}
                      onChange={(e) => patch({ profile_name: e.target.value })}
                    />
                  </Field>
                  <Field
                    label="Initials"
                    hint="Up to three letters. Taken from your name when empty."
                  >
                    <Input
                      value={draft.profile_initials}
                      maxLength={3}
                      onChange={(e) =>
                        patch({ profile_initials: e.target.value })
                      }
                    />
                  </Field>
                </div>
              </div>
            </Section>

            <Section
              id="workspace"
              title="Workspace"
              tag="server"
              description="The folder where generated labs, exports and the database live."
            >
              <div className="mb-4 max-w-sm">
                <Field
                  label="Workspace name"
                  hint="Shown under your name in the sidebar."
                >
                  <Input
                    value={draft.workspace_name}
                    maxLength={64}
                    onChange={(e) => patch({ workspace_name: e.target.value })}
                  />
                </Field>
              </div>
              <div className="text-xs font-medium">Workspace folder</div>
              <p className="mb-2 text-xs text-muted-foreground">
                Changing this does not move existing labs unless you choose to.
              </p>
              <WorkspaceLocation />
            </Section>

            <Section
              id="network"
              title="Network defaults"
              tag="server"
              description="Used for every new lab and node unless you override them on the canvas. Existing labs keep what they have."
            >
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Provider">
                  <select
                    value={draft.provider}
                    onChange={(e) =>
                      patch({
                        provider: e.target.value as NetworkDefaults["provider"],
                      })
                    }
                    className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm"
                  >
                    {PROVIDERS.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Base CIDR">
                  <Input
                    className="font-mono"
                    value={draft.cidr}
                    onChange={(e) => patch({ cidr: e.target.value })}
                  />
                </Field>
                <Field label="Gateway" hint="Must sit inside the base CIDR.">
                  <Input
                    className="font-mono"
                    value={draft.gateway}
                    onChange={(e) => patch({ gateway: e.target.value })}
                  />
                </Field>
                <Field label="DNS" hint="Comma separated.">
                  <Input
                    className="font-mono"
                    value={draft.dns}
                    onChange={(e) => patch({ dns: e.target.value })}
                  />
                </Field>
                <Field label="Subnet size per zone" hint="Between /16 and /30.">
                  <select
                    value={draft.subnet_size}
                    onChange={(e) => patch({ subnet_size: e.target.value })}
                    className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm"
                  >
                    {Array.from({ length: 15 }, (_, i) => 16 + i).map((n) => (
                      <option key={n} value={String(n)}>
                        /{n}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field
                  label="First host address"
                  hint="The last number of the first node in a zone."
                >
                  <Input
                    className="font-mono"
                    inputMode="numeric"
                    value={draft.first_host}
                    onChange={(e) => patch({ first_host: e.target.value })}
                  />
                </Field>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-3 rounded-lg bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
                <span>
                  Next new lab:{" "}
                  <span className="font-mono text-foreground">
                    {draft.cidr || "n/a"}
                  </span>
                  , first node at{" "}
                  <span className="font-mono text-foreground">
                    {first ?? "n/a"}
                  </span>
                  , then one /{draft.subnet_size || "?"} per zone counting up.
                </span>
                <Button
                  className="ml-auto"
                  size="sm"
                  variant="outline"
                  onClick={() => setDraft(resetNetwork(draft, server))}
                >
                  Reset to built-in defaults
                </Button>
              </div>
            </Section>

            <Section
              id="passwords"
              title="Default passwords"
              tag="server"
              description="The login a node gets when you drop it on the canvas. Types you have not changed use the built-in value LabForge ships with, or the fallback."
            >
              <div className="mb-4 flex items-center gap-3 rounded-lg border border-border p-3">
                <div className="flex-1">
                  <div className="text-sm font-medium">
                    Generate a strong password for each new node
                  </div>
                  <div className="text-xs text-muted-foreground">
                    New nodes get their own random 16 character password instead
                    of the values below. You can still edit it on the node. The
                    password is stored in the lab file in plain text.
                  </div>
                </div>
                <Switch
                  aria-label="Generate a strong password for each new node"
                  checked={draft.generate_strong}
                  onCheckedChange={(v) => patch({ generate_strong: v })}
                />
              </div>
              <div className="mb-4 flex flex-wrap items-end gap-3 rounded-lg border border-border p-3">
                <div className="min-w-48 flex-1">
                  <div className="text-sm font-medium">
                    Fallback for every other node
                  </div>
                  <div className="text-xs text-muted-foreground">
                    Used by types that have no built-in or custom value.
                  </div>
                </div>
                <Input
                  aria-label="Fallback username"
                  className="w-36 font-mono"
                  value={draft.fallback.username}
                  onChange={(e) =>
                    patch({
                      fallback: { ...draft.fallback, username: e.target.value },
                    })
                  }
                />
                <Input
                  aria-label="Fallback password"
                  className="w-44 font-mono"
                  value={draft.fallback.password}
                  onChange={(e) =>
                    patch({
                      fallback: { ...draft.fallback, password: e.target.value },
                    })
                  }
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={
                    draft.fallback.username ===
                      server.builtin_fallback.username &&
                    draft.fallback.password === server.builtin_fallback.password
                  }
                  onClick={() => setDraft(resetFallback(draft, server))}
                >
                  Reset
                </Button>
              </div>
              <DataTable>
                <thead>
                  <tr>
                    <Th>Node type</Th>
                    <Th>Username</Th>
                    <Th>Password</Th>
                    <Th>Source</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody>
                  {NodeType.options.map((t) => {
                    const login = rowLogin(t, draft, builtin);
                    const src = rowSource(t, draft, builtin);
                    const badge = SOURCE_BADGE[src];
                    return (
                      <tr key={t}>
                        <Td className="whitespace-nowrap font-medium">
                          {NODE_TYPE_LABELS[t]}
                        </Td>
                        <Td>
                          <Input
                            aria-label={`${NODE_TYPE_LABELS[t]} username`}
                            className="h-8 w-36 font-mono"
                            value={login.username}
                            onChange={(e) =>
                              setDraft(
                                setRowLogin(draft, t, {
                                  ...login,
                                  username: e.target.value,
                                }),
                              )
                            }
                          />
                        </Td>
                        <Td>
                          <Input
                            aria-label={`${NODE_TYPE_LABELS[t]} password`}
                            className="h-8 w-44 font-mono"
                            value={login.password}
                            onChange={(e) =>
                              setDraft(
                                setRowLogin(draft, t, {
                                  ...login,
                                  password: e.target.value,
                                }),
                              )
                            }
                          />
                        </Td>
                        <Td>
                          <Badge variant={badge.variant}>{badge.text}</Badge>
                        </Td>
                        <Td className="text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={src !== "custom"}
                            onClick={() => setDraft(resetRow(draft, t))}
                          >
                            Reset
                          </Button>
                        </Td>
                      </tr>
                    );
                  })}
                </tbody>
              </DataTable>
              <Callout tone="warn" className="mt-4">
                Passwords are saved in topology files and generated Compose env
                files in plain text. They are meant for lab machines, not real
                accounts.
              </Callout>
            </Section>

            <Section
              id="nvd"
              title="NVD and CVEs"
              tag="server"
              description="Optional key for faster NVD lookups. The key is never shown again after you save it."
            >
              <div className="max-w-md">
                <Field
                  label="NVD API key"
                  hint="Free from nvd.nist.gov. Without it, requests are rate limited."
                >
                  <div className="flex gap-2">
                    <Input
                      type={showNvd ? "text" : "password"}
                      className="font-mono"
                      autoComplete="off"
                      placeholder={
                        server.nvd_key_set && !draft.nvd_clear
                          ? "A key is saved. Type to replace it."
                          : "Paste a key"
                      }
                      value={draft.nvd_input}
                      onChange={(e) =>
                        patch({ nvd_input: e.target.value, nvd_clear: false })
                      }
                    />
                    <Button
                      variant="outline"
                      onClick={() => setShowNvd((v) => !v)}
                    >
                      {showNvd ? "Hide" : "Show"}
                    </Button>
                  </div>
                </Field>
                <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
                  {draft.nvd_clear ? (
                    <Chip>Key will be removed</Chip>
                  ) : server.nvd_key_set ? (
                    <Chip>Key saved</Chip>
                  ) : (
                    <Chip>No key set</Chip>
                  )}
                  {server.nvd_key_set && !draft.nvd_clear && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => patch({ nvd_clear: true, nvd_input: "" })}
                    >
                      Remove key
                    </Button>
                  )}
                  {draft.nvd_clear && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => patch({ nvd_clear: false })}
                    >
                      Keep key
                    </Button>
                  )}
                </div>
              </div>
            </Section>

            <Section
              id="catalog"
              title="Catalog overrides"
              tag="server"
              description="Hide vendors you never use, or pin the container image new nodes of a vendor start with. Changes save as you make them."
            >
              <CatalogOverrides />
            </Section>

            <Section
              id="api"
              title="API access"
              tag="browser"
              description="If the API was started with LABFORGE_AGENT_TOKEN, paste the same token here so this browser can make changes."
            >
              <div className="grid max-w-xl gap-4">
                <Field label="Base URL">
                  <div className="flex gap-2">
                    <Input readOnly className="font-mono" value="/api/v1" />
                    <Button
                      variant="outline"
                      onClick={() => void copy("/api/v1", "Base URL")}
                    >
                      Copy
                    </Button>
                  </div>
                </Field>
                <Field label="Token">
                  <div className="flex gap-2">
                    <Input
                      type={showToken ? "text" : "password"}
                      className="font-mono"
                      autoComplete="off"
                      placeholder="No token"
                      value={token}
                      onChange={(e) => saveToken(e.target.value)}
                    />
                    <Button
                      variant="outline"
                      onClick={() => setShowToken((v) => !v)}
                    >
                      {showToken ? "Hide" : "Show"}
                    </Button>
                    <Button
                      variant="outline"
                      disabled={!token}
                      onClick={() => void copy(token, "Token")}
                    >
                      Copy
                    </Button>
                  </div>
                </Field>
                <div className="text-xs text-muted-foreground">
                  API status:{" "}
                  {healthQ.data?.status === "ok"
                    ? "healthy"
                    : healthQ.isError
                      ? "not answering"
                      : "checking"}
                </div>
              </div>
            </Section>

            <Section
              id="appearance"
              title="Appearance"
              tag="browser"
              description="Light, dark or follow the system."
            >
              <div className="space-y-4">
                {mounted && (
                  <Segmented
                    aria-label="Theme"
                    value={
                      theme === "light" || theme === "dark" ? theme : "system"
                    }
                    onChange={(v) => setTheme(v)}
                    options={[
                      { value: "light", label: "Light" },
                      { value: "dark", label: "Dark" },
                      { value: "system", label: "System" },
                    ]}
                  />
                )}
                {[
                  {
                    key: "protocolChips" as const,
                    label: "Show protocol chips on links",
                    hint: "Small labels like HTTPS 443 on the canvas.",
                  },
                  {
                    key: "snapToGrid" as const,
                    label: "Snap nodes to grid",
                    hint: "Nodes line up when you drag them.",
                  },
                ].map((row) => (
                  <div key={row.key} className="flex items-center gap-3">
                    <div className="flex-1">
                      <div className="text-sm">{row.label}</div>
                      <div className="text-xs text-muted-foreground">
                        {row.hint}
                      </div>
                    </div>
                    <Switch
                      aria-label={row.label}
                      checked={ui[row.key]}
                      onCheckedChange={(v) => ui.set({ [row.key]: v })}
                    />
                  </div>
                ))}
              </div>
            </Section>

            <Section
              id="shortcuts"
              title="Shortcuts"
              tag="browser"
              description="Click a shortcut, then press the keys you want. Esc is fixed and cannot be changed."
            >
              <ShortcutsEditor />
            </Section>

            <Section
              id="data"
              title="Data and storage"
              tag="server"
              description="Where your work actually lives, so nothing is a surprise."
            >
              <dl className="space-y-3 text-sm">
                <div>
                  <dt className="font-medium">This browser</dt>
                  <dd className="text-xs text-muted-foreground">
                    Canvas autosave, theme and canvas toggles. Cleared if you
                    wipe site data.
                  </dd>
                  <dd className="font-mono text-xs">
                    localStorage labforge.canvas.v1, labforge.ui.v1
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">Server database</dt>
                  <dd className="text-xs text-muted-foreground">
                    Labs, settings, profile and saved topologies.
                  </dd>
                  <dd className="break-all font-mono text-xs">
                    {workspaceQ.data?.database ?? "not a local SQLite file"}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">Workspace folder</dt>
                  <dd className="text-xs text-muted-foreground">
                    Generated Compose files and exports.
                  </dd>
                  <dd className="break-all font-mono text-xs">
                    {workspaceQ.data?.path ?? "..."}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">Downloads and mirror</dt>
                  <dd className="text-xs text-muted-foreground">
                    The pinned files packs download, kept on this machine, and air-gapped mode.
                  </dd>
                  <dd className="text-xs">
                    <Link href="/settings/mirror" className="text-info-fg hover:underline">
                      Open downloads and mirror
                    </Link>
                  </dd>
                </div>
              </dl>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button variant="outline" onClick={onExport}>
                  Export settings
                </Button>
                <Button
                  variant="outline"
                  onClick={() => importRef.current?.click()}
                >
                  Import settings
                </Button>
                <input
                  ref={importRef}
                  type="file"
                  accept="application/json,.json"
                  hidden
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void onImportFile(f);
                    e.target.value = "";
                  }}
                />
                <Button
                  variant="outline"
                  className="text-destructive hover:bg-destructive/10"
                  onClick={clearBrowser}
                >
                  Clear browser data
                </Button>
              </div>
            </Section>
          </div>
        </div>
      </div>

      {changes > 0 && (
        <div
          role="region"
          aria-label="Unsaved changes"
          className="flex shrink-0 flex-wrap items-center gap-3 border-t border-border bg-background px-6 py-3"
        >
          <span className="text-sm font-medium">
            {changes} unsaved {changes === 1 ? "change" : "changes"}
          </span>
          {error && (
            <span role="alert" className="text-sm text-destructive">
              {error}
            </span>
          )}
          <div className="ml-auto flex gap-2">
            <Button
              variant="outline"
              onClick={onDiscard}
              disabled={save.isPending}
            >
              Discard
            </Button>
            <Button onClick={onSave} disabled={save.isPending}>
              {save.isPending ? "Saving" : "Save changes"}
            </Button>
          </div>
        </div>
      )}
    </>
  );
}
