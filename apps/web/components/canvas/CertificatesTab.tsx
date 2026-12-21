"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";

const STATUS = { valid: "Valid", expires_soon: "Expires soon", expired: "Expired" } as const;

/** Certificates for the lab's domains, signed by a lab CA kept on this computer. */
export function CertificatesTab({ domains }: { domains: Array<{ domain: string; machine: string | null }> }): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["certs"], queryFn: api.certs, retry: 0 });
  const issue = useMutation<unknown, ApiError, { domain: string; machine: string | null }>({
    mutationFn: (v) => api.issueCert(v.domain, v.machine),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["certs"] }),
    onError: (e) => notify.error("Could not issue the certificate", { description: e.detail }),
  });
  const issued = new Map((q.data?.issued ?? []).map((c) => [c.domain, c]));
  const rows = [...new Map(domains.map((d) => [d.domain, d])).values()];
  const ca = q.data?.ca;
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-line p-3 text-sm">
        {ca ? (
          <>
            <div className="font-medium">{ca.name}</div>
            <div className="text-xs text-muted-foreground">Expires {ca.expires}</div>
            <div className="mt-1 break-all font-mono text-[11px]">SHA-256 {ca.sha256}</div>
            <Button asChild variant="secondary" size="sm" className="mt-2"><a href="/api/v1/certs/ca.pem" download>Download CA certificate</a></Button>
          </>
        ) : (
          <p className="text-muted-foreground">No certificate authority yet. It is made the first time you issue a certificate.</p>
        )}
      </div>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">Add an A or CNAME record on the Records tab to issue a certificate for it.</p>
      ) : (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-muted-foreground"><th className="p-1">Domain</th><th className="p-1">Machine</th><th className="p-1">Expires</th><th className="p-1">Status</th><th className="p-1"><span className="sr-only">Action</span></th></tr></thead>
          <tbody>
            {rows.map((r) => {
              const c = issued.get(r.domain);
              return (
                <tr key={r.domain}>
                  <td className="p-1 font-mono text-xs">{r.domain}</td>
                  <td className="p-1">{r.machine ?? c?.machine ?? ""}</td>
                  <td className="p-1">{c?.expires ?? ""}</td>
                  <td className="p-1">{c ? STATUS[c.status] : "Not issued"}</td>
                  <td className="p-1 text-right"><Button size="sm" variant="secondary" disabled={issue.isPending} onClick={() => issue.mutate({ domain: r.domain, machine: r.machine })}>{c ? "Re-issue" : "Issue"}</Button></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <Callout tone="info" title="Certificates stay inside the lab">Certificates are made on this computer and are only trusted by machines and computers where you install the CA. They are not yet put on lab machines for you.</Callout>
    </div>
  );
}
