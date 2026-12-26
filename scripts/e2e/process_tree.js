"use strict";

// All processes that descend from rootPid. Returns a Map<pid, {ppid, start, cmd}> that includes
// rootPid itself when it is in procs.
//
// Windows keeps the parent number of a process after that parent is gone, and gives old numbers to
// new processes. A program that has been open for days can therefore look like a child of one we
// just started. A child is never older than its parent, so entries that carry a start time in
// milliseconds (startedMs) must be at least as young as their parent.
function descendantsOf(procs, rootPid) {
  const byParent = new Map();
  for (const p of procs) {
    if (!byParent.has(p.ppid)) byParent.set(p.ppid, []);
    byParent.get(p.ppid).push(p);
  }
  const root = procs.find((p) => p.pid === rootPid);
  const out = new Map();
  if (!root) return out;
  const keep = (p) => out.set(p.pid, { ppid: p.ppid, start: p.start, cmd: p.cmd });
  keep(root);
  const queue = [root];
  while (queue.length) {
    const parent = queue.shift();
    for (const kid of byParent.get(parent.pid) || []) {
      if (out.has(kid.pid)) continue;
      if (kid.startedMs !== undefined && !(kid.startedMs >= parent.startedMs)) continue;
      keep(kid);
      queue.push(kid);
    }
  }
  return out;
}

module.exports = { descendantsOf };
