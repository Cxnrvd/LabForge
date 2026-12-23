"use client";

import * as React from "react";
import { useTopologyStore } from "@/lib/store/topology-store";

/**
 * Thin ribbon above the canvas showing the Scenario Story's stages. One chip per
 * stage, with its ATT&CK techniques below. No interaction yet; hover reveals the
 * narrative. See docs/design/canvas-attack-paths.md for the full composer plan.
 */
export function ScenarioStoryRibbon(): React.ReactElement | null {
  const story = useTopologyStore((s) => s.meta.story);
  if (!story || story.stages.length === 0) return null;
  const stages = [...story.stages].sort((a, b) => a.index - b.index);
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-elev px-4 py-2 text-xs">
      <div className="flex min-w-0 items-baseline gap-2">
        <span className="shrink-0 text-ink-mute">Story:</span>
        <span className="truncate font-medium" title={story.headline}>{story.headline}</span>
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-1">
        {stages.map((s) => (
          <div
            key={s.index}
            title={`${s.title}\n${s.narrative}`}
            className="flex items-center gap-1 rounded-full border border-line bg-bg-1 px-2 py-0.5"
          >
            <span className="font-mono text-[10px] text-ink-mute">{s.index}</span>
            <span className="font-medium">{s.title}</span>
            {s.techniques.length > 0 && (
              <span className="ml-1 font-mono text-[10px] text-ink-mute">{s.techniques.join(" ")}</span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
