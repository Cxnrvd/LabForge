"use client";

/**
 * Settings, Sources: folders on this computer that hold roles, templates and scenarios.
 * Nothing is downloaded or cloned. A folder that is a Git repository shows whether its last
 * commit is signed; "Require signed commits" keeps an unsigned one from loading.
 */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderGit2, MoreHorizontal } from "lucide-react";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { notify } from "@/components/ui/toaster";
import type { ApiError } from "@/lib/api/client";
import { hub, type LocalSource } from "@/lib/api/hub";
import { shortWhen } from "@/lib/settings/hub-format";

function counts(s: LocalSource): string {
  const c = s.counts;
  const parts = [
    s.branch && `branch ${s.branch}`,
    c.roles && `${c.roles} role${c.roles === 1 ? "" : "s"}`,
    c.templates && `${c.templates} template${c.templates === 1 ? "" : "s"}`,
    c.scenarios && `${c.scenarios} scenario${c.scenarios === 1 ? "" : "s"}`,
    c.packs && `${c.packs} pack${c.packs === 1 ? "" : "s"}`,
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Nothing found yet";
}

function SignatureChip({ s }: { s: LocalSource }): React.ReactElement | null {
  if (s.state === "missing") return <Chip tone="err">Folder missing</Chip>;
  if (s.signature === "signed") return <Chip tone="ok">{s.signer ? `Signed by ${s.signer}` : "Signed"}</Chip>;
  if (s.signature === "bad") return <Chip tone="err">Bad signature</Chip>;
  if (s.signature === "unsigned") return <Chip tone="warn">Unsigned</Chip>;
  return <Chip tone="mute">Not a Git folder</Chip>;
}

export default function SourcesPage(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["sources"], queryFn: hub.sources });
  const refresh = (): Promise<void> => qc.invalidateQueries({ queryKey: ["sources"] });
  const [adding, setAdding] = React.useState(false);
  const [editing, setEditing] = React.useState<LocalSource | null>(null);
  const [removing, setRemoving] = React.useState<LocalSource | null>(null);
  const fail = (title: string) => (e: ApiError) => notify.error(title, { description: e.detail });

  const toggle = useMutation({
    mutationFn: (v: { id: number; enabled: boolean }) => hub.editSource(v.id, { enabled: v.enabled }),
    onSuccess: refresh,
    onError: fail("Could not change the source"),
  });
  const sync = useMutation({
    mutationFn: (id: number) => hub.syncSource(id),
    onSuccess: (s) => {
      void refresh();
      notify.success(`Synced ${s.name}`);
    },
    onError: fail("Could not sync"),
  });
  const remove = useMutation({
    mutationFn: (id: number) => hub.removeSource(id),
    onSuccess: () => {
      setRemoving(null);
      void refresh();
      notify.success("Source removed", { description: "The folder itself was not touched." });
    },
    onError: fail("Could not remove"),
  });

  const list = q.data?.sources ?? [];
  const bad = list.filter((s) => s.state === "bad");

  return (
    <>
      <PageHead
        title="Sources"
        description="Roles, templates and scenarios that come from folders on this computer."
        actions={<Button onClick={() => setAdding(true)}>Add source</Button>}
      />
      {bad.map((s) => (
        <Callout
          key={s.id}
          tone="bad"
          title={`${s.path} has a bad signature`}
          action={
            <Button size="sm" variant="secondary" onClick={() => setRemoving(s)}>
              Remove source
            </Button>
          }
        >
          The last commit does not match the signing key. Nothing from it is loaded.
        </Callout>
      ))}
      {q.isLoading && <Skeleton className="h-24 w-full" />}
      {q.isError && <Callout tone="bad" title="Could not load sources">Check that the API is running, then reload.</Callout>}
      {q.data && list.length === 0 && (
        <EmptyState
          Icon={FolderGit2}
          title="No sources yet"
          description="Add a folder with templates, roles or scenarios in it. LabForge reads it where it is and sends nothing anywhere."
          action={{ label: "Add source", onClick: () => setAdding(true) }}
        />
      )}
      <ul className="flex list-none flex-col gap-3 p-0">
        {list.map((s) => (
          <li key={s.id}>
            <article className="rounded-lg border border-line bg-elev p-3.5" aria-label={s.path}>
              <div className="flex flex-wrap items-center gap-2">
                <FolderGit2 aria-hidden="true" className="size-4 shrink-0 text-ink-mute" />
                <div className="min-w-0 flex-1 basis-48">
                  <b className="block break-all font-mono text-xs font-semibold">{s.path}</b>
                  <div className="text-[11px] text-ink-mute">{counts(s)}</div>
                </div>
                <SignatureChip s={s} />
                <div className="flex items-center gap-2 text-[13px]">
                  <Switch
                    checked={s.enabled}
                    onCheckedChange={(enabled) => toggle.mutate({ id: s.id, enabled })}
                    aria-label={`Enable ${s.path}`}
                  />
                  <span aria-hidden="true" className="text-ink-dim">{s.enabled ? "On" : "Off"}</span>
                </div>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button variant="ghost" size="iconSm" aria-label={`Options for ${s.name}`}>
                      <MoreHorizontal aria-hidden="true" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-44">
                    <DropdownMenuItem onSelect={() => sync.mutate(s.id)}>Sync now</DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => setEditing(s)}>Edit</DropdownMenuItem>
                    <DropdownMenuItem className="text-err" onSelect={() => setRemoving(s)}>
                      Remove
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-x-3 text-xs text-ink-mute">
                <span>Last sync {s.last_sync_at ? shortWhen(s.last_sync_at).toLowerCase() : "never"}</span>
                {s.state === "unsigned_blocked" && <span className="text-warn-fg">Not loaded: signed commits are required.</span>}
                {s.state === "missing" && <span className="text-err-fg">{s.problem}</span>}
                {!s.enabled && <span>Not loaded: turned off.</span>}
              </div>
            </article>
          </li>
        ))}
      </ul>
      <SourceDialog
        key={adding ? "add" : editing ? `edit-${editing.id}` : "closed"}
        open={adding || editing !== null}
        source={editing}
        onClose={() => {
          setAdding(false);
          setEditing(null);
        }}
        onDone={() => void refresh()}
      />
      <Dialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Remove this source?</DialogTitle>
            <DialogDescription>
              LabForge stops offering what is in {removing?.path}. The folder and its files are not touched.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              Cancel
            </Button>
            <Button variant="dangerSolid" loading={remove.isPending} onClick={() => removing && remove.mutate(removing.id)}>
              Remove source
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function SourceDialog({
  open,
  source,
  onClose,
  onDone,
}: {
  open: boolean;
  source: LocalSource | null;
  onClose: () => void;
  onDone: () => void;
}): React.ReactElement {
  const [path, setPath] = React.useState(source?.path ?? "");
  const [name, setName] = React.useState(source?.name ?? "");
  const [signed, setSigned] = React.useState(source?.require_signed ?? true);
  const [error, setError] = React.useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      source
        ? hub.editSource(source.id, { name, require_signed: signed })
        : hub.addSource({ path, name: name || undefined, require_signed: signed }),
    onSuccess: (s) => {
      onDone();
      onClose();
      notify.success(source ? "Source saved" : `Added ${s.name}`);
    },
    onError: (e: ApiError) => setError(e.detail),
  });
  const pathId = React.useId();
  const nameId = React.useId();
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{source ? "Edit source" : "Add source"}</DialogTitle>
          <DialogDescription>A folder on this computer. LabForge reads it where it is.</DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            save.mutate();
          }}
        >
          <Field label="Folder" htmlFor={pathId} error={error} hint={source ? undefined : "The full path, for example /Users/you/lab-templates."}>
            <Input
              id={pathId}
              className="font-mono"
              value={path}
              readOnly={source !== null}
              aria-invalid={error ? true : undefined}
              onChange={(e) => setPath(e.target.value)}
              spellCheck={false}
              autoComplete="off"
            />
          </Field>
          <Field label="Name (optional)" htmlFor={nameId}>
            <Input id={nameId} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <label className="flex items-center gap-2 text-[13px]">
            <Switch checked={signed} onCheckedChange={setSigned} aria-label="Require signed commits" />
            Require signed commits
          </label>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={save.isPending} disabled={!source && !path.trim()}>
              {source ? "Save" : "Add and sync"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
