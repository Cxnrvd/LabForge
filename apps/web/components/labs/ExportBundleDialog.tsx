"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Download, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { SwitchRow } from "@/components/ui/switch";
import { api, type ApiError } from "@/lib/api/client";
import { downloadBlob } from "@/lib/utils/download";

interface Props {
  lab: { id: number; name: string } | null;
  onOpenChange: (open: boolean) => void;
}

/** Export a lab as a .labforge bundle: its topology, and optionally its scenario, behind a password. */
export function ExportBundleDialog({ lab, onOpenChange }: Props): React.ReactElement {
  const [scenarios, setScenarios] = React.useState(true);
  const [encrypt, setEncrypt] = React.useState(false);
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (lab) {
      setScenarios(true);
      setEncrypt(false);
      setPassword("");
      setError(null);
    }
  }, [lab]);

  const mut = useMutation<Blob, ApiError, void>({
    mutationFn: () =>
      api.exportBundle(lab?.id ?? 0, {
        scenarios,
        ...(encrypt ? { password } : {}),
      }),
    onSuccess: (blob) => {
      downloadBlob(blob, `${lab?.name ?? "lab"}.labforge`);
      toast.success("Bundle exported", { description: lab?.name });
      onOpenChange(false);
    },
    onError: (e) => setError(e.detail),
  });

  const submit = (): void => {
    if (encrypt && password.length === 0) {
      setError("Enter a password, or turn encryption off.");
      return;
    }
    setError(null);
    mut.mutate();
  };

  return (
    <Dialog open={lab !== null} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Export {lab?.name} as a bundle</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-2.5">
          <SwitchRow
            label="Include built images"
            hint="Not available yet. The bundle rebuilds machines from the topology."
            checked={false}
            disabled
            onCheckedChange={() => undefined}
          />
          <SwitchRow
            label="Include snapshots"
            hint="Not available yet."
            checked={false}
            disabled
            onCheckedChange={() => undefined}
          />
          <SwitchRow
            label="Include scenarios"
            checked={scenarios}
            onCheckedChange={setScenarios}
          />
          <SwitchRow
            label="Encrypt with a password"
            checked={encrypt}
            onCheckedChange={setEncrypt}
          />
          {encrypt && (
            <Field label="Password" htmlFor="bundle-password" error={error}>
              <Input
                id="bundle-password"
                type="password"
                autoComplete="new-password"
                value={password}
                aria-invalid={error ? true : undefined}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
          )}
          {!encrypt && error && (
            <div role="alert" className="text-[11px] text-err">
              {error}
            </div>
          )}
          <div className="rounded-lg border border-[color-mix(in_srgb,var(--info)_30%,transparent)] bg-[color-mix(in_srgb,var(--info)_8%,transparent)] px-3 py-2">
            <b className="text-xs">The bundle holds the topology and settings</b>
            <div className="text-[11px] text-ink-mute">
              It downloads when it is ready. Anyone with LabForge can import it.
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={submit} disabled={mut.isPending}>
            {mut.isPending ? (
              <Loader2 className="mr-1.5 size-4 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="mr-1.5 size-4" aria-hidden="true" />
            )}
            Export
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
