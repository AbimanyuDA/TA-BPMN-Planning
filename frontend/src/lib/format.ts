const dateFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

export function formatDateTime(iso: string): string {
  return dateTimeFormat.format(new Date(iso));
}

/** "/Users/abi/Project/Simple-ERP" -> "~/Project/Simple-ERP" when the home folder is known. */
export function shortenHome(path: string): string {
  const match = /^\/(Users|home)\/[^/]+/.exec(path);
  return match ? `~${path.slice(match[0].length)}` : path;
}
