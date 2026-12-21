"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { MAX_DROP_BYTES } from "@/lib/live";

/** Choose a file and a folder on the machine. Also used for a file dropped on a card. */
export function UploadDialog({
  hostname,
  file,
  busy,
  onClose,
  onSend,
}: {
  hostname: string | null;
  /** A file already chosen, for example dropped on the card. */
  file: File | null;
  busy: boolean;
  onClose: () => void;
  onSend: (file: File, directory: string) => void;
}): React.ReactElement {
  const [picked, setPicked] = React.useState<File | null>(null);
  const [dir, setDir] = React.useState("/tmp");
  React.useEffect(() => {
    setPicked(file);
    setDir("/tmp");
  }, [hostname, file]);
  const tooBig = !!picked && picked.size > MAX_DROP_BYTES;
  const badDir = !dir.startsWith("/");
  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Upload a file to {hostname}</DialogTitle>
          <DialogDescription>Small files only, up to {MAX_DROP_BYTES / 1024} KB. The file is written as root.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="up-file">File</Label>
            <Input id="up-file" type="file" onChange={(e) => setPicked(e.target.files?.[0] ?? null)} />
            {tooBig && <p role="alert" className="text-xs text-err-fg">That file is {Math.round((picked?.size ?? 0) / 1024)} KB. The limit is {MAX_DROP_BYTES / 1024} KB.</p>}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="up-dir">Folder on the machine</Label>
            <Input id="up-dir" className="font-mono" value={dir} aria-invalid={badDir} onChange={(e) => setDir(e.target.value)} />
            {badDir && <p role="alert" className="text-xs text-err-fg">Use an absolute path such as /tmp.</p>}
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!picked || tooBig || badDir} loading={busy} loadingLabel="Uploading" onClick={() => picked && onSend(picked, dir)}>
            Upload
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Ask for a path on the machine, then download it. */
export function DownloadDialog({ hostname, onClose, onGet }: { hostname: string | null; onClose: () => void; onGet: (path: string) => void }): React.ReactElement {
  const [path, setPath] = React.useState("");
  React.useEffect(() => setPath(""), [hostname]);
  const bad = path !== "" && !path.startsWith("/");
  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Download a file from {hostname}</DialogTitle>
          <DialogDescription>Give the full path of one file, up to 5 MB.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-1.5">
          <Label htmlFor="dl-path">Path on the machine</Label>
          <Input id="dl-path" className="font-mono" placeholder="/var/log/syslog" value={path} aria-invalid={bad} onChange={(e) => setPath(e.target.value)} />
          {bad && <p role="alert" className="text-xs text-err-fg">Use an absolute path such as /var/log/syslog.</p>}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!path || bad} onClick={() => onGet(path)}>
            Download
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
