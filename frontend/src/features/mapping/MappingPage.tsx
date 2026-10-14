import { useQueryClient } from "@tanstack/react-query";
import { Download, Sparkles, Upload } from "lucide-react";
import { useMemo, useRef, useState, type ChangeEvent } from "react";
import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { BpmnCanvas } from "@/features/processes/BpmnCanvas";
import { useJobProgress } from "@/hooks/useJobProgress";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { exportMapping } from "@/lib/api/mapping";
import { mappingKeys, useImportMapping, useMapping, useSuggest } from "@/lib/api/mappingQueries";
import { useCancelJob, useProcess, useProcessXml, useProject } from "@/lib/api/queries";
import type { ImportResult, Mapping, Process } from "@/lib/api/types";
import { isRunning } from "@/lib/jobs/jobState";
import { t } from "@/messages/en";
import { CoverageSummary } from "./CoverageSummary";
import { firstOpenTask, markersForCoverage } from "./coverage";
import { OrphanLinks } from "./OrphanLinks";
import { SuggestStatus } from "./SuggestStatus";
import { TaskList } from "./TaskList";
import { TaskPanel } from "./TaskPanel";
import { downloadJson, exportFileName, parseMappingFile } from "./transfer";

export function MappingPage() {
  const { processId = "" } = useParams();
  const process = useProcess(processId);
  const mapping = useMapping(processId);

  if (process.isPending || mapping.isPending) {
    return <div className="h-[560px] animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />;
  }
  const error = process.error ?? mapping.error;
  if (error || !process.data || !mapping.data) {
    const missing = error instanceof ApiError && error.status === 404;
    return (
      <Alert tone={missing ? "warning" : "error"} title={t.common.loadFailed}>
        {errorMessage(error)}
      </Alert>
    );
  }
  return <MappingWorkspace key={processId} process={process.data} mapping={mapping.data} />;
}

function MappingWorkspace({ process, mapping }: { process: Process; mapping: Mapping }) {
  const project = useProject(process.project_id);
  const baseline = useProcessXml(process.id, "baseline");
  const [chosen, setChosen] = useState<string | null>(null);
  const selectedId = chosen && mapping.activities.some((a) => a.id === chosen) ? chosen : firstOpenTask(mapping.activities);
  const selected = mapping.activities.find((a) => a.id === selectedId) ?? null;
  const markers = useMemo(() => markersForCoverage(mapping.activities, selectedId), [mapping.activities, selectedId]);

  const suggest = useSuggest(process.id);
  const cancel = useCancelJob();
  const client = useQueryClient();
  const job = useJobProgress(mapping.job, () => {
    void client.invalidateQueries({ queryKey: mappingKeys.mapping(process.id) });
  });
  const running = isRunning(job);
  const [dismissedJob, setDismissedJob] = useState<string | null>(null);
  const canSuggest = Boolean(mapping.snapshot_id) && !running && !suggest.isPending;

  const importer = useImportMapping(process.id);
  const fileInput = useRef<HTMLInputElement>(null);
  const [imported, setImported] = useState<ImportResult | null>(null);
  const [transferError, setTransferError] = useState<string | null>(null);

  async function exportFile() {
    setTransferError(null);
    try {
      downloadJson(await exportMapping(process.id), exportFileName(process.name));
    } catch (error) {
      setTransferError(errorMessage(error));
    }
  }

  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setTransferError(null);
    setImported(null);
    const parsed = parseMappingFile(await file.text());
    if (!parsed) {
      setTransferError(t.mapping.importInvalid);
      return;
    }
    importer.mutate(parsed, { onSuccess: setImported, onError: (error) => setTransferError(errorMessage(error)) });
  }

  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: project.data?.name ?? "…", to: `/projects/${process.project_id}` },
          { label: process.name, to: `/processes/${process.id}` },
          { label: t.mapping.title },
        ]}
        title={t.mapping.title}
        description={t.mapping.description}
        actions={
          <>
            <input ref={fileInput} type="file" accept=".json,application/json" className="sr-only" tabIndex={-1} onChange={(e) => void importFile(e)} />
            <Button variant="secondary" icon={Upload} onClick={() => fileInput.current?.click()} disabled={importer.isPending}>
              {t.mapping.importFile}
            </Button>
            <Button variant="secondary" icon={Download} onClick={() => void exportFile()}>
              {t.mapping.exportFile}
            </Button>
            <Button icon={Sparkles} onClick={() => suggest.mutate(null)} disabled={!canSuggest}>
              {t.mapping.suggestAll}
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-4">
        <CoverageSummary summary={mapping.summary} model={mapping.model} />
        {!mapping.snapshot_id && <Alert tone="warning" title={t.mapping.needsIndex} />}
        {mapping.snapshot_id && !mapping.model && (
          <Alert tone="info" title={t.mapping.noModelTitle}>
            {t.mapping.noModelBody}
          </Alert>
        )}
        {suggest.isError && <Alert tone="error" title={errorMessage(suggest.error)} />}
        {transferError && <Alert tone="error" title={transferError} />}
        {imported && (
          <Alert tone="success" title={t.mapping.importDone(imported.links, imported.exemptions)} action={<Button size="sm" variant="tertiary" onClick={() => setImported(null)}>{t.common.dismiss}</Button>}>
            {imported.skipped_activities.length > 0 && t.mapping.importSkipped(imported.skipped_activities.join(", "))}
          </Alert>
        )}
        {job && job.id !== dismissedJob && (
          <SuggestStatus
            job={job}
            stopping={cancel.isPending || (cancel.isSuccess && cancel.variables === job.id)}
            onStop={() => cancel.mutate(job.id)}
            onDismiss={() => setDismissedJob(job.id)}
          />
        )}

        <div className="grid gap-4 lg:h-[calc(100dvh-220px)] lg:min-h-[680px] lg:grid-cols-[300px_minmax(0,1fr)]">
          <div className="flex max-h-[420px] min-h-0 flex-col overflow-hidden rounded-card border border-line bg-white lg:max-h-none">
            <TaskList activities={mapping.activities} selectedId={selectedId} onSelect={setChosen} />
          </div>
          <div className="grid min-h-0 gap-4 lg:grid-rows-[300px_minmax(0,1fr)]">
            <div className="relative h-[300px] overflow-hidden rounded-card border border-line">
              {baseline.data && (
                <BpmnCanvas
                  xml={baseline.data}
                  mode="view"
                  markers={markers}
                  onElementClick={(id) => mapping.activities.some((a) => a.id === id) && setChosen(id)}
                  label={t.mapping.diagramLabel}
                  className="is-clickable min-h-0"
                />
              )}
            </div>
            <div className="flex min-h-[480px] flex-col overflow-hidden rounded-card border border-line bg-white lg:min-h-0">
              {selected ? (
                <TaskPanel
                  key={selected.id}
                  processId={process.id}
                  projectId={process.project_id}
                  task={selected}
                  canSuggest={canSuggest}
                  onSuggest={() => suggest.mutate([selected.id])}
                />
              ) : (
                <p className="p-5 text-small text-ink-2">{t.mapping.selectHint}</p>
              )}
            </div>
          </div>
        </div>

        {mapping.orphans.length > 0 && <OrphanLinks processId={process.id} links={mapping.orphans} />}
      </div>
    </>
  );
}
