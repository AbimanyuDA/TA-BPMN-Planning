import { RotateCcw, Save } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Status } from "@/components/ui/Status";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { getProcessXml } from "@/lib/api/processes";
import {
  useDiscardDraft,
  useProcess,
  useProcessXml,
  useProject,
  useSaveDraft,
} from "@/lib/api/queries";
import type { Process } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { BpmnCanvas, type BpmnCanvasHandle } from "./BpmnCanvas";
import { ChangesPanel } from "./ChangesPanel";
import { LeaveGuard } from "./LeaveGuard";
import { markersFor } from "./markers";
import { useLiveDiff } from "./useLiveDiff";

type Tab = "edit" | "baseline";

export function ProcessPage() {
  const { processId = "" } = useParams();
  const process = useProcess(processId);

  if (process.isPending) {
    return <div className="h-[560px] animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />;
  }
  if (process.isError) {
    const missing = process.error instanceof ApiError && process.error.status === 404;
    return (
      <Alert tone={missing ? "warning" : "error"} title={t.common.loadFailed} action={<Button size="sm" variant="secondary" to="/">{t.project.backToList}</Button>}>
        {errorMessage(process.error)}
      </Alert>
    );
  }
  // Keyed by id so moving to another process starts a fresh editor.
  return <Workspace key={process.data.id} process={process.data} />;
}

function Workspace({ process }: { process: Process }) {
  const project = useProject(process.project_id);
  const startVersion = process.draft ? "draft" : "baseline";
  const start = useProcessXml(process.id, startVersion);
  const [tab, setTab] = useState<Tab>("edit");
  const baseline = useProcessXml(process.id, "baseline", tab === "baseline");

  // The editor is loaded once with `editorXml`; edits only flow out, so re-renders never reset it.
  const [editorXml, setEditorXml] = useState<string | null>(null);
  const [canvasKey, setCanvasKey] = useState(0);
  const [editedXml, setEditedXml] = useState<string | null>(null);
  const [savedXml, setSavedXml] = useState<string | null>(null);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const canvas = useRef<BpmnCanvasHandle>(null);

  if (editorXml === null && start.data) {
    setEditorXml(start.data);
    setSavedXml(process.draft ? start.data : null);
  }

  const currentXml = editedXml ?? editorXml;
  const dirty = editedXml !== null && editedXml !== (savedXml ?? editorXml);
  const live = useLiveDiff(process.id, currentXml);
  const markers = useMemo(() => (live.diff ? markersFor(live.diff) : {}), [live.diff]);

  const save = useSaveDraft(process.id);
  const discard = useDiscardDraft(process.id);

  function saveDraft() {
    if (editedXml) save.mutate(editedXml, { onSuccess: () => setSavedXml(editedXml) });
  }

  async function discardDraft() {
    await discard.mutateAsync();
    setConfirmDiscard(false);
    setEditorXml(baseline.data ?? (await getProcessXml(process.id, "baseline")));
    setEditedXml(null);
    setSavedXml(null);
    setCanvasKey((key) => key + 1);
  }

  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: project.data?.name ?? "…", to: `/projects/${process.project_id}` },
          { label: process.name },
        ]}
        title={process.name}
        actions={
          <>
            {(process.draft || dirty) && (
              <Button variant="secondary" icon={RotateCcw} onClick={() => setConfirmDiscard(true)}>
                {t.workspace.discardDraft}
              </Button>
            )}
            <Button icon={Save} onClick={saveDraft} disabled={!dirty || save.isPending}>
              {save.isPending ? t.workspace.saving : t.workspace.saveDraft}
            </Button>
          </>
        }
      />

      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label={t.workspace.tabsLabel} className="inline-flex rounded-pill border border-line-strong p-0.5">
          {(["edit", "baseline"] as const).map((value) => (
            <button
              key={value}
              type="button"
              role="tab"
              aria-selected={tab === value}
              onClick={() => setTab(value)}
              className={cn(
                "h-8 rounded-pill px-4 text-small font-semibold",
                tab === value ? "bg-brand text-white" : "text-ink-2 hover:bg-gray-50",
              )}
            >
              {value === "edit" ? t.workspace.editTab : t.workspace.baselineTab}
            </button>
          ))}
        </div>
        <SaveStatus dirty={dirty} process={process} />
      </div>

      {save.isError && <Alert tone="error" title={errorMessage(save.error)} className="mb-3" />}
      {importError && <Alert tone="error" title={t.workspace.importFailed} className="mb-3">{importError}</Alert>}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="h-[calc(100dvh-280px)] min-h-[520px] overflow-hidden rounded-card border border-line">
          {tab === "edit" && editorXml && (
            <BpmnCanvas
              key={canvasKey}
              ref={canvas}
              xml={editorXml}
              mode="edit"
              markers={markers}
              onChange={setEditedXml}
              onError={setImportError}
              label={t.workspace.canvasEdit}
            />
          )}
          {tab === "baseline" && baseline.data && (
            <BpmnCanvas xml={baseline.data} mode="view" label={t.workspace.canvasBaseline} />
          )}
        </div>
        <aside className="flex max-h-[calc(100dvh-280px)] min-h-[520px] flex-col overflow-hidden rounded-card border border-line bg-gray-25">
          <ChangesPanel
            diff={live.diff}
            comparing={live.comparing}
            error={live.error}
            onDecide={live.decide}
            onShow={(id) => {
              setTab("edit");
              canvas.current?.focus(id);
            }}
          />
        </aside>
      </div>

      {confirmDiscard && (
        <Dialog
          open
          onClose={() => setConfirmDiscard(false)}
          title={t.workspace.discardTitle}
          closeLabel={t.common.cancel}
          footer={
            <>
              <Button variant="secondary" onClick={() => setConfirmDiscard(false)}>
                {t.common.cancel}
              </Button>
              <Button variant="danger" onClick={() => void discardDraft()} disabled={discard.isPending}>
                {t.workspace.discardDraft}
              </Button>
            </>
          }
        >
          <p className="text-body">{t.workspace.discardBody}</p>
          {discard.isError && <Alert tone="error" title={errorMessage(discard.error)} className="mt-3" />}
        </Dialog>
      )}
      <LeaveGuard dirty={dirty} />
    </>
  );
}

function SaveStatus({ dirty, process }: { dirty: boolean; process: Process }) {
  if (dirty) return <Status tone="warning">{t.workspace.unsaved}</Status>;
  if (process.draft) return <Status tone="success">{t.workspace.savedAt(formatDateTime(process.draft.updated_at))}</Status>;
  return <Status tone="neutral">{t.workspace.noDraft}</Status>;
}
