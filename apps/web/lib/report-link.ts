const uuid = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
const linkPattern = new RegExp(`^/report-links/${uuid}/${uuid}/versions/[1-9][0-9]{0,9}$`, 'i');

// Only the internal, version-pinned report landing route may continue after sign-in.
export function safeReportLink(value: unknown): string | undefined {
  if (typeof value !== 'string' || !linkPattern.test(value)) return undefined;
  return Number(value.split('/').at(-1)) <= 2147483647 ? value : undefined;
}
