const FORMAT = "bpmn-change-planner/mapping";

/** The parsed file when it is a mapping export, otherwise null. The backend validates the rest. */
export function parseMappingFile(text: string): Record<string, unknown> | null {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return (value as { format?: unknown }).format === FORMAT ? (value as Record<string, unknown>) : null;
}

export function exportFileName(processName: string): string {
  const slug = processName
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return `${slug || "process"}.mapping.json`;
}

export function downloadJson(data: unknown, fileName: string): void {
  const blob = new Blob([`${JSON.stringify(data, null, 2)}\n`], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
}
