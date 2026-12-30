"use client";

/**
 * Follow-along walkthrough for a running lab. One panel per lab: the story's stages in a
 * list, each stage a card, each card its steps with a copyable command, Run (advance) and
 * Verify buttons. Progress is persisted in the API.
 */

import * as React from "react";
import { toast } from "sonner";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import type { WalkthroughResponse, WalkthroughStage, WalkthroughStep } from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";

function copyText(text: string) {
  if (!text) return;
  navigator.clipboard
    .writeText(text)
    .then(() => toast.success("Copied command"))
    .catch(() => toast.error("Could not copy"));
}

function progressFor(
  rows: WalkthroughResponse["progress"],
  stage: number,
  step: number,
): { completed_at: string | null; verified_at: string | null } {
  const row = rows.find((r) => r.stage_index === stage && r.step_index === step);
  return { completed_at: row?.completed_at ?? null, verified_at: row?.verified_at ?? null };
}

function StepCard({
  labId,
  stage,
  stepIndex,
  step,
  rows,
}: {
  labId: number;
  stage: WalkthroughStage;
  stepIndex: number;
  step: WalkthroughStep;
  rows: WalkthroughResponse["progress"];
}): React.ReactElement {
  const qc = useQueryClient();
  const [hintOpen, setHintOpen] = React.useState(false);
  const progress = progressFor(rows, stage.index, stepIndex);
  const done = progress.completed_at !== null;
  const verified = progress.verified_at !== null;

  const invalidate = () => qc.invalidateQueries({ queryKey: ["walkthrough", labId] });

  const advance = useMutation({
    mutationFn: () => api.advanceWalkthroughStep(labId, stage.index, stepIndex),
    onSuccess: () => {
      invalidate();
      toast.success("Marked done");
    },
    onError: (err: { detail?: string }) => toast.error(err?.detail ?? "Could not mark done"),
  });

  const verify = useMutation({
    mutationFn: () => api.verifyWalkthroughStep(labId, stage.index, stepIndex),
    onSuccess: (data) => {
      invalidate();
      if (data.ok) {
        toast.success(data.detail || "Verified");
      } else {
        toast.error(data.detail || "Verify failed");
      }
    },
    onError: (err: { detail?: string }) => toast.error(err?.detail ?? "Could not verify"),
  });

  const hasVerify = step.verify && typeof step.verify === "object" && "kind" in step.verify;

  return (
    <div className="card" style={{ padding: 12, marginBottom: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{ fontWeight: 600 }}>
          {verified ? "✓ " : done ? "• " : ""}
          {step.title}
        </div>
        {step.on_node && <Chip>{step.on_node}</Chip>}
        {verified && <Chip tone="ok">Verified</Chip>}
        {!verified && done && <Chip>Marked done</Chip>}
      </div>
      {step.body && (
        <div className="sub" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>
          {step.body}
        </div>
      )}
      {step.command && (
        <div style={{ marginTop: 8 }}>
          <pre
            className="mono"
            style={{
              padding: 8,
              background: "var(--bg-2)", color: "var(--ink)",
              borderRadius: 4,
              overflow: "auto",
              fontSize: 12,
              margin: 0,
            }}
          >
            {step.command}
          </pre>
          <Button size="sm" variant="ghost" onClick={() => copyText(step.command)} style={{ marginTop: 4 }}>
            Copy
          </Button>
        </div>
      )}
      <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
        {hasVerify && (
          <Button size="sm" onClick={() => verify.mutate()} disabled={verify.isPending}>
            {verify.isPending ? "Verifying..." : verified ? "Re-verify" : "Verify"}
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={() => advance.mutate()} disabled={advance.isPending}>
          {done ? "Mark done again" : "Mark done"}
        </Button>
        {step.hint && (
          <Button size="sm" variant="ghost" onClick={() => setHintOpen((v) => !v)}>
            {hintOpen ? "Hide hint" : "Show hint"}
          </Button>
        )}
      </div>
      {hintOpen && step.hint && (
        <div className="sub" style={{ marginTop: 8, padding: 8, background: "var(--bg-2)", color: "var(--ink)", borderRadius: 4 }}>
          {step.hint}
        </div>
      )}
    </div>
  );
}

function StageCard({
  labId,
  stage,
  rows,
}: {
  labId: number;
  stage: WalkthroughStage;
  rows: WalkthroughResponse["progress"];
}): React.ReactElement {
  return (
    <div className="card" style={{ padding: 12, marginBottom: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <div style={{ fontWeight: 700 }}>
          Stage {stage.index}: {stage.title}
        </div>
        {stage.techniques.map((t) => (
          <Chip key={t}>{t}</Chip>
        ))}
      </div>
      {stage.narrative && (
        <div className="sub" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>
          {stage.narrative}
        </div>
      )}
      {stage.detect_hint && (
        <div className="sub" style={{ marginTop: 6, fontStyle: "italic" }}>
          Detect: {stage.detect_hint}
        </div>
      )}
      <div style={{ marginTop: 10 }}>
        {stage.steps.map((step, i) => (
          <StepCard key={i} labId={labId} stage={stage} stepIndex={i} step={step} rows={rows} />
        ))}
      </div>
      {stage.artefacts.length > 0 && (
        <div className="sub" style={{ marginTop: 10 }}>
          Artefacts:{" "}
          {stage.artefacts
            .map((a) => `${a.path}${a.on_node ? ` on ${a.on_node}` : ""}`)
            .join("; ")}
        </div>
      )}
    </div>
  );
}

export function WalkthroughPanel({
  labId,
  labStatus,
}: {
  labId: number;
  labStatus: string | undefined;
}): React.ReactElement {
  const running = labStatus === "running" || labStatus === "partial";
  const q = useQuery({
    queryKey: ["walkthrough", labId],
    queryFn: () => api.getWalkthrough(labId),
  });

  if (q.isLoading) {
    return <div className="sub p-4">Loading walkthrough...</div>;
  }
  if (q.isError) {
    return <div className="sub p-4">Could not load walkthrough.</div>;
  }
  const data = q.data!;
  const empty = !data.story || Object.keys(data.story).length === 0;
  if (empty) {
    return (
      <div className="p-4">
        <div className="sub">This lab has no follow-along walkthrough.</div>
      </div>
    );
  }
  const story = data.story as Exclude<WalkthroughResponse["story"], Record<string, never>>;

  return (
    <div className="p-4" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="card" style={{ padding: 12 }}>
        <div style={{ fontWeight: 700, fontSize: 16 }}>{story.headline}</div>
        {story.source_title && (
          <div className="sub" style={{ marginTop: 4 }}>
            Based on: {story.source_url ? (
              <a href={story.source_url} target="_blank" rel="noreferrer">
                {story.source_title}
              </a>
            ) : (
              story.source_title
            )}
            {story.authors.length > 0 && ` — ${story.authors.join(", ")}`}
          </div>
        )}
        {story.prerequisites.length > 0 && (
          <div className="sub" style={{ marginTop: 8 }}>
            <div style={{ fontWeight: 600 }}>Before you start:</div>
            <ul style={{ marginTop: 4, paddingLeft: 18 }}>
              {story.prerequisites.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          </div>
        )}
        {!running && (
          <div className="sub" style={{ marginTop: 8, color: "var(--warning, #c9a227)" }}>
            Lab is not running; Verify buttons will fail until every container is healthy.
          </div>
        )}
      </div>
      {story.stages.map((stage) => (
        <StageCard key={stage.index} labId={labId} stage={stage} rows={data.progress} />
      ))}
    </div>
  );
}
