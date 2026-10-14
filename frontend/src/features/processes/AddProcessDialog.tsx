import { FileUp } from "lucide-react";
import { useState, type ChangeEvent } from "react";
import { useNavigate } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Icon } from "@/components/ui/Icon";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { useAddProcess, useBpmnFiles } from "@/lib/api/queries";
import type { ProcessCreate } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { processesInXml } from "./bpmnOutline";

interface Choice {
  key: string;
  label: string;
  where: string;
  request: ProcessCreate;
}

export function AddProcessDialog({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const navigate = useNavigate();
  const files = useBpmnFiles(projectId, true);
  const add = useAddProcess(projectId);
  const [uploaded, setUploaded] = useState<Choice[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const fromRepo: Choice[] = (files.data ?? []).flatMap((file) =>
    file.processes.map((process) => ({
      key: `${file.path}#${process.id}`,
      label: process.name,
      where: `${file.path} · ${process.id}`,
      request: { source_path: file.path, bpmn_process_id: process.id },
    })),
  );
  const choices = [...fromRepo, ...uploaded];
  const choice = choices.find((c) => c.key === selected);
  const existingId = add.error instanceof ApiError && add.error.code === "PROCESS_EXISTS" ? add.error.details.process_id : null;

  async function readUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const xml = await file.text();
    const processes = processesInXml(xml);
    setUploadError(processes.length ? null : t.addProcess.uploadParseFailed);
    const added = processes.map((process) => ({
      key: `upload:${file.name}#${process.id}`,
      label: process.name,
      where: `${file.name} · ${process.id}`,
      request: { xml, file_name: file.name, bpmn_process_id: process.id },
    }));
    setUploaded(added);
    setSelected(added[0]?.key ?? null);
  }

  function submit() {
    if (choice) add.mutate(choice.request, { onSuccess: (process) => navigate(`/processes/${process.id}`) });
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.addProcess.title}
      closeLabel={t.common.cancel}
      className="max-w-[640px]"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button onClick={submit} disabled={!choice || add.isPending}>
            {add.isPending ? t.addProcess.submitting : t.addProcess.submit}
          </Button>
        </>
      }
    >
      {add.isError && (
        <Alert
          tone="error"
          title={errorMessage(add.error)}
          className="mb-4"
          action={
            typeof existingId === "string" && (
              <Button size="sm" variant="secondary" to={`/processes/${existingId}`}>
                {t.addProcess.existsAction}
              </Button>
            )
          }
        />
      )}

      <fieldset>
        <legend className="text-label text-ink-2">{t.addProcess.fromRepo}</legend>
        {files.isPending && <p className="mt-3 text-small text-ink-3">{t.addProcess.scanning}</p>}
        {files.isError && <Alert tone="error" title={errorMessage(files.error)} className="mt-3" />}
        {files.data?.length === 0 && <p className="mt-3 text-small text-ink-2">{t.addProcess.noFiles}</p>}
        <ul className="mt-3 flex flex-col gap-2">
          {choices.map((item) => (
            <li key={item.key}>
              <label
                className={cn(
                  "flex cursor-pointer items-start gap-3 rounded-card border p-3 hover:bg-gray-25",
                  selected === item.key ? "border-link bg-info-bg" : "border-line",
                )}
              >
                <input
                  type="radio"
                  name="process"
                  value={item.key}
                  checked={selected === item.key}
                  onChange={() => setSelected(item.key)}
                  className="mt-1 accent-[var(--color-brand)]"
                />
                <span className="min-w-0">
                  <span className="block text-body font-semibold text-ink">{item.label}</span>
                  <span className="block truncate font-mono text-code text-ink-3">{item.where}</span>
                </span>
              </label>
            </li>
          ))}
          {files.data
            ?.filter((file) => file.error)
            .map((file) => (
              <li key={file.path} className="rounded-card border border-dashed border-line p-3 text-small text-ink-3">
                <span className="font-mono">{file.path}</span> · {t.addProcess.unreadable}: {file.error}
              </li>
            ))}
        </ul>
      </fieldset>

      <div className="mt-6 border-t border-line pt-4">
        <label className="inline-flex cursor-pointer items-center gap-2 text-small font-semibold text-link hover:underline">
          <Icon icon={FileUp} size={18} />
          {t.addProcess.upload}
          <input type="file" accept=".bpmn,.xml" onChange={(event) => void readUpload(event)} className="sr-only" />
        </label>
        <p className="mt-1 text-small text-ink-3">{t.addProcess.uploadHint}</p>
        {uploadError && <p className="mt-2 text-small text-error">{uploadError}</p>}
      </div>
    </Dialog>
  );
}
