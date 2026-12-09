/**
 * The API stores UTC but sends some times without a zone ("2026-12-09T20:50:26"). A browser reads
 * those as LOCAL time, so a lab created just now looks hours old (or in the future). Treat a time
 * with no zone as UTC.
 */
export function parseServerTime(iso: string): number {
  if (!iso) return Number.NaN;
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/i.test(iso.trim());
  return Date.parse(hasZone || !iso.includes("T") ? iso : `${iso}Z`);
}
