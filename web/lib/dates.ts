/** Today's date where the visitor is, as YYYY-MM-DD. The server's own "today" is UTC, which can be
 * a day behind or ahead of the visitor's. */
export function localToday(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
