/** "0 B", "310 KB", "4.4 GB": decimal units, one decimal only below 10. */
export function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = n;
  let i = 0;
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000;
    i += 1;
  }
  const text = i > 0 && v < 10 ? v.toFixed(1) : String(Math.round(v));
  return `${text} ${units[i]}`;
}
