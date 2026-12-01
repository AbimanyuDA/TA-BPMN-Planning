/** Note texts from a change's untyped details; anything that is not a list of strings is dropped. */
export function notesIn(details: Record<string, unknown> | undefined, key: "notes" | "from" | "to"): string[] {
  const value = details?.[key];
  return Array.isArray(value) ? value.filter((n): n is string => typeof n === "string" && n !== "") : [];
}
