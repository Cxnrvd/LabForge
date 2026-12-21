"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";

export function ScheduleDialog({
  open,
  runAt,
  enabled,
  saving,
  error,
  onClose,
  onSave,
}: {
  open: boolean;
  runAt: string;
  enabled: boolean;
  saving: boolean;
  error: string | null;
  onClose: () => void;
  onSave: (runAt: string, enabled: boolean) => void;
}): React.ReactElement {
  const [time, setTime] = React.useState(runAt);
  const [on, setOn] = React.useState(enabled);
  React.useEffect(() => {
    if (open) {
      setTime(runAt);
      setOn(enabled);
    }
  }, [open, runAt, enabled]);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Health check schedule</DialogTitle>
          <DialogDescription>LabForge must be running at that time. If it was off, the check runs when it starts.</DialogDescription>
        </DialogHeader>
        <div className="flex items-center gap-3">
          <label htmlFor="hc-time" className="text-sm">Run every night at</label>
          <input
            id="hc-time"
            type="time"
            value={time}
            onChange={(e) => setTime(e.target.value)}
            className="h-9 rounded-md border border-line bg-bg-1 px-2 font-mono text-sm"
          />
        </div>
        <div className="flex items-center gap-3">
          <Switch id="hc-on" checked={on} onCheckedChange={setOn} aria-label="Run health checks every night" />
          <label htmlFor="hc-on" className="text-sm">Run health checks every night</label>
        </div>
        {error && <p role="alert" className="text-sm text-err">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={saving || !time} onClick={() => onSave(time, on)}>Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
