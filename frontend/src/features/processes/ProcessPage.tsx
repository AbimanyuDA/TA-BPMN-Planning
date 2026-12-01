import { FolderOpen, ListChecks, RotateCcw, Save } from "lucide-react";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SegmentedTabs } from "@/components/ui/SegmentedTabs";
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
import { bpmnFileProblem } from "./bpmnFile";
import { PlanBar } from "@/features/plans/PlanBar";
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
  // Once opened, the baseline viewer stays mounted next to the editor, like the editor itself.
  const [baselineOpened, setBaselineOpened] = useState(false);
  const baseline = useProcessXml(process.id, "baseline", baselineOpened);

  // The editor is loaded once with `editorXml` and stays mounted across tab switches; edits only
  // flow out, so re-renders never reset it.
  const [editorXml, setEditorXml] = useState<string | null>(null);
  const [canvasKey, setCanvasKey] = useState(0);
  // bpmn-js's own export right after import: "unchanged" means equal to this or to the last save.
  const [importedXml, setImportedXml] = useState<string | null>(null);
  const [editedXml, setEditedXml] = useState<string | null>(null);
  const [savedXml, setSavedXml] = useState<string | null>(null);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [discardError, setDiscardError] = useState<string | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  // A diagram opened from a file is an edit: once bpmn-js has imported it, it is what Save stores.
  const [openedFile, setOpenedFile] = useState(false);
  const [openError, setOpenError] = useState<string | null>(null);
  const canvas = useRef<BpmnCanvasHandle>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  if (editorXml === null && start.data) setEditorXml(start.data);

  const currentXml = editedXml ?? editorXml;
  const dirty = editedXml !== null && editedXml !== (savedXml ?? importedXml);
  const live = useLiveDiff(process.id, currentXml);
  const markers = useMemo(() => (live.diff ? markersFor(live.diff) : {}), [live.diff]);

  const save = useSaveDraft(process.id);
  const discard = useDiscardDraft(process.id);

  function saveDraft() {
    if (editedXml) save.mutate(editedXml, { onSuccess: () => setSavedXml(editedXml) });
  }

  async function openFile(file: File | undefined) {
    if (!file) return;
    setOpenError(null);
    try {
      const xml = await file.text();
      const problem = bpmnFileProblem(xml, process.bpmn_process_id);
      if (problem) {
        setOpenError(problem);
        return;
      }
      setEditorXml(xml);
      setOpenedFile(true);
      setCanvasKey((key) => key + 1);
      selectTab("edit");
    } catch (error) {
      setOpenError(errorMessage(error));
    } finally {
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  function selectTab(next: Tab) {
    if (next === "baseline") setBaselineOpened(true);
    setTab(next);
  }

  async function discardDraft() {
    setDiscardError(null);
    try {
      await discard.mutateAsync();
      const baselineXml = baseline.data ?? (await getProcessXml(process.id, "baseline"));
      setEditorXml(baselineXml);
      setEditedXml(null);
      setSavedXml(null);
      setImportedXml(null);
      setOpenedFile(false);
      setCanvasKey((key) => key + 1);
      live.reset();
      setConfirmDiscard(false);
    } catch (error) {
      setDiscardError(errorMessage(error));
    }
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
            <Button variant="secondary" icon={ListChecks} to={`/processes/${process.id}/mapping`}>
              {t.mapping.open}
            </Button>
            <input
              ref={fileInput}
              type="file"
              accept=".bpmn,.xml,application/xml,text/xml"
              className="hidden"
              aria-label={t.workspace.openFile}
              onChange={(event) => void openFile(event.target.files?.[0])}
            />
            <Button variant="secondary" icon={FolderOpen} onClick={() => fileInput.current?.click()}>
              {t.workspace.openFile}
            </Button>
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
        <SegmentedTabs
          tabs={[
            { value: "edit", label: t.workspace.editTab },
            { value: "baseline", label: t.workspace.baselineTab },
          ]}
          value={tab}
          onChange={selectTab}
          label={t.workspace.tabsLabel}
          idPrefix="diagram"
        />
        <SaveStatus dirty={dirty} process={process} />
      </div>

      <PlanBar
        processId={process.id}
        draftSaved={Boolean(process.draft) && !dirty}
        undecided={live.diff?.matching.ambiguous.length ?? 0}
        decisions={live.decisions}
      />
      {save.isError && <Alert tone="error" title={errorMessage(save.error)} className="mb-3" />}
      {importError && <Alert tone="error" title={t.workspace.importFailed} className="mb-3">{importError}</Alert>}
      {openError && <Alert tone="error" title={t.workspace.openFailed} className="mb-3">{openError}</Alert>}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="relative h-[calc(100dvh-280px)] min-h-[520px] overflow-hidden rounded-card border border-line">
          {editorXml && (
            <TabPanel id="edit" active={tab === "edit"}>
              <BpmnCanvas
                key={canvasKey}
                ref={canvas}
                xml={editorXml}
                mode="edit"
                markers={markers}
                onChange={setEditedXml}
                onReady={(xml) => (openedFile ? setEditedXml(xml) : setImportedXml(xml))}
                onError={setImportError}
                label={t.workspace.canvasEdit}
              />
            </TabPanel>
          )}
          {baseline.data && (
            <TabPanel id="baseline" active={tab === "baseline"}>
              <BpmnCanvas xml={baseline.data} mode="view" label={t.workspace.canvasBaseline} />
            </TabPanel>
          )}
        </div>
        <aside className="flex max-h-[calc(100dvh-280px)] min-h-[520px] flex-col overflow-hidden rounded-card border border-line bg-gray-25">
          <ChangesPanel
            diff={live.diff}
            comparing={live.comparing}
            error={live.error}
            onDecide={live.decide}
            onShow={(id) => {
              selectTab("edit");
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
          {discardError && <Alert tone="error" title={discardError} className="mt-3" />}
        </Dialog>
      )}
      <LeaveGuard dirty={dirty} />
    </>
  );
}

/** Both diagrams stay mounted; the inactive one is hidden but keeps its size and its state. */
function TabPanel({ id, active, children }: { id: string; active: boolean; children: ReactNode }) {
  return (
    <div
      role="tabpanel"
      id={`diagram-panel-${id}`}
      aria-labelledby={`diagram-tab-${id}`}
      inert={!active}
      className={cn("absolute inset-0", !active && "invisible")}
    >
      {children}
    </div>
  );
}

function SaveStatus({ dirty, process }: { dirty: boolean; process: Process }) {
  if (dirty) return <Status tone="warning">{t.workspace.unsaved}</Status>;
  if (process.draft) return <Status tone="success">{t.workspace.savedAt(formatDateTime(process.draft.updated_at))}</Status>;
  return <Status tone="neutral">{t.workspace.noDraft}</Status>;
}
