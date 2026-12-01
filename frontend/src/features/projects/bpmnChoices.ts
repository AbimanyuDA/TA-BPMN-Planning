import type { BpmnFile, ProcessCreate } from "@/lib/api/types";

/** One process the new project can start with: found in its folder, or uploaded. */
export interface BpmnChoice {
  key: string;
  label: string;
  /** Where the process comes from, shown under its name. */
  where: string;
  level: number | null;
  request: ProcessCreate;
}

/** One process per choice, in the order the folder scan listed them. */
export function choicesFromFolder(folder: string, files: readonly BpmnFile[]): BpmnChoice[] {
  return files.flatMap((file) =>
    file.processes.map((process) => ({
      // The folder is part of the key, so ticks made for another folder never carry over.
      key: `folder:${folder}:${file.path}#${process.id}`,
      label: process.name,
      where: `${file.path} · ${process.id}`,
      level: process.level,
      request: { source_path: file.path, bpmn_process_id: process.id },
    })),
  );
}

export function choicesFromUpload(
  fileName: string,
  xml: string,
  processes: readonly { id: string; name: string }[],
): BpmnChoice[] {
  return processes.map((process) => ({
    key: `upload:${fileName}#${process.id}`,
    label: process.name,
    where: `${fileName} · ${process.id}`,
    level: null,
    request: { xml, file_name: fileName, bpmn_process_id: process.id },
  }));
}

/** Uploads so far plus a new batch; a file uploaded again replaces its earlier copy. */
export function withUploads(current: readonly BpmnChoice[], added: readonly BpmnChoice[]): BpmnChoice[] {
  const replaced = new Set(added.map((choice) => choice.request.file_name));
  return [...current.filter((choice) => !replaced.has(choice.request.file_name)), ...added];
}

/** Absolute on macOS and Linux, or a Windows drive path; anything else is not worth a scan. */
export function isAbsoluteFolder(path: string): boolean {
  return path.startsWith("/") || /^[A-Za-z]:[\\/]/.test(path);
}
