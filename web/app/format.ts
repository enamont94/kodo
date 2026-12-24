export function duration(ms: number) {
  if (ms < 1000) return Math.max(0, Math.round(ms)) + " ms";
  const s = ms / 1000;
  if (s < 10) return s.toFixed(1).replace(".", ",") + " s";
  if (s < 60) return Math.round(s) + " s";
  const m = Math.floor(s / 60);
  if (m < 60) return m + " min " + String(Math.floor(s % 60)).padStart(2, "0");
  return Math.floor(m / 60) + " h " + String(m % 60).padStart(2, "0");
}
export const clock = (unix: number) =>
  new Date(unix * 1000).toLocaleTimeString("fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
  });
/** "14:05" today, "demain à 09:00" or "24 déc. à 09:00" otherwise. */
export function moment(unix: number) {
  const day = (d: Date) => new Date(d).setHours(0, 0, 0, 0);
  const days = Math.round(
    (day(new Date(unix * 1000)) - day(new Date())) / 86400000,
  );
  if (!days) return "à " + clock(unix);
  if (days === 1) return "demain à " + clock(unix);
  return (
    "le " +
    new Date(unix * 1000).toLocaleDateString("fr-FR", {
      day: "numeric",
      month: "short",
    }) +
    " à " +
    clock(unix)
  );
}
export function ago(unix?: number) {
  if (!unix) return "";
  const s = Date.now() / 1000 - unix;
  if (s < 60) return "à l’instant";
  if (s < 3600) return Math.floor(s / 60) + " min";
  if (s < 86400) return Math.floor(s / 3600) + " h";
  if (s < 7 * 86400) return Math.floor(s / 86400) + " j";
  return new Date(unix * 1000).toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "short",
  });
}
/** Drop ANSI/OSC sequences and control characters, keeping tabs and newlines. */
export const plain = (text: string) =>
  text
    .replace(/\x1b\][^\x07\x1b]*(\x07|\x1b\\)?/g, "")
    .replace(/[\x1b\x9b][[\]()#;?]*[0-9;]*[ -/]*[@-~]?/g, "")
    .replace(/\r\n?/g, "\n")
    .replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f]/g, "");
export const short = (repo: string) => repo.split("/").pop() || repo;
export const plural = (n: number, word: string) =>
  n + " " + word + (n > 1 ? "s" : "");
