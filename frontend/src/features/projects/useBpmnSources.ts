import { useState } from "react";
import { processesInXml } from "@/features/processes/bpmnOutline";
import { useDebounced } from "@/hooks/useDebounced";
import { useFolderBpmnFiles } from "@/lib/api/queries";
import type { BpmnFile } from "@/lib/api/types";
import { t } from "@/messages/en";
import { choicesFromFolder, choicesFromUpload, isAbsoluteFolder, withUploads, type BpmnChoice } from "./bpmnChoices";

const SCAN_DELAY_MS = 400;

export interface BpmnSources {
  /** The folder being scanned, or "" while no usable folder is given. */
  folder: string;
  scan: { isPending: boolean; error: unknown; files: readonly BpmnFile[] | undefined };
  found: readonly BpmnChoice[];
  uploaded: readonly BpmnChoice[];
  uploadErrors: readonly string[];
  isChecked: (key: string) => boolean;
  toggle: (key: string) => void;
  upload: (files: readonly File[]) => Promise<void>;
  /** What to register once the project exists, in the order shown. */
  selected: readonly BpmnChoice[];
}

/** The processes a new project starts with: what its folder holds, plus what the user uploads.
 * Everything is ticked until the user unticks it. */
export function useBpmnSources(rootPath: string): BpmnSources {
  const current = rootPath.trim();
  const typed = useDebounced(current, SCAN_DELAY_MS);
  const folder = isAbsoluteFolder(typed) ? typed : "";
  // The path changed and the scan is about to start: say "looking", not "choose a folder".
  const waiting = isAbsoluteFolder(current) && current !== typed;
  const scan = useFolderBpmnFiles(folder, folder !== "");
  const [uploaded, setUploaded] = useState<readonly BpmnChoice[]>([]);
  const [uploadErrors, setUploadErrors] = useState<readonly string[]>([]);
  const [unticked, setUnticked] = useState<ReadonlySet<string>>(new Set());

  const found = folder && !waiting && scan.data ? choicesFromFolder(folder, scan.data) : [];
  const isChecked = (key: string) => !unticked.has(key);

  function toggle(key: string) {
    setUnticked((current) => {
      const next = new Set(current);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  }

  async function upload(files: readonly File[]) {
    const read = await Promise.all(files.map(readUpload));
    const added = read.flatMap((result) => result.choices);
    setUploadErrors(read.flatMap((result) => (result.error ? [result.error] : [])));
    setUploaded((current) => withUploads(current, added));
    // A file uploaded again starts ticked, like the first time.
    setUnticked((current) => new Set([...current].filter((key) => !added.some((c) => c.key === key))));
  }

  return {
    folder,
    scan: {
      isPending: waiting || (folder !== "" && scan.isPending),
      error: waiting ? null : scan.error,
      files: folder && !waiting ? scan.data : undefined,
    },
    found,
    uploaded,
    uploadErrors,
    isChecked,
    toggle,
    upload,
    selected: [...found, ...uploaded].filter((choice) => isChecked(choice.key)),
  };
}

async function readUpload(file: File): Promise<{ choices: BpmnChoice[]; error: string | null }> {
  let xml: string;
  try {
    xml = await file.text();
  } catch {
    return { choices: [], error: t.newProject.bpmn.unreadableUpload(file.name) };
  }
  const processes = processesInXml(xml);
  if (processes.length === 0) return { choices: [], error: t.newProject.bpmn.noProcess(file.name) };
  return { choices: choicesFromUpload(file.name, xml, processes), error: null };
}
