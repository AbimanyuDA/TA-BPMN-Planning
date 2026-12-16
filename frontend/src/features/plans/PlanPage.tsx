import { Download, FolderArchive } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Select";
import { Status } from "@/components/ui/Status";
import { Tabs } from "@/components/ui/Tabs";
import { Tag } from "@/components/ui/Tag";
import { downloadJson } from "@/features/mapping/transfer";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { usePlan, usePlans } from "@/lib/api/planQueries";
import { getPlanMarkdown } from "@/lib/api/plans";
import { API_BASE_URL } from "@/lib/config";
import { useProcess, useProject } from "@/lib/api/queries";
import { PLAN_LAYER_ORDER, type Plan, type PlanChange } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { CodeExplorer } from "@/features/code/CodeExplorer";
import { changesFromPlans } from "@/features/code/planChanges";
import { PlanEvaluation } from "@/features/evaluation/PlanEvaluation";
import { ChangeMapTable } from "./ChangeMapTable";
import { ImplementerNotes } from "./ImplementerNotes";
import { notesOf } from "./planNotes";
import { PlanCompare } from "./PlanCompare";
import { PlanOverview } from "./PlanOverview";
import { PlanTrace } from "./PlanTrace";
import { RevisionPanel } from "./RevisionPanel";
import { StepCard } from "./StepCard";
import { PlanDiagramTab } from "./PlanDiagramTab";
import { TauTrace } from "./TauTraceTab";
import { tauTrace } from "./tauTrace";
import { groupByService } from "./services";

type Tab = "overview" | "diagram" | "tau" | "steps" | "files" | "trace" | "compare";
const TABS: Tab[] = ["overview", "diagram", "tau", "steps", "files", "trace", "compare"];

export function PlanPage() {
  const { planId = "" } = useParams();
  const plan = usePlan(planId);

  if (plan.isPending) {
    return <div className="h-[560px] animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />;
  }
  if (plan.isError) {
    const missing = plan.error instanceof ApiError && plan.error.status === 404;
    return <Alert tone={missing ? "warning" : "error"} title={t.common.loadFailed}>{errorMessage(plan.error)}</Alert>;
  }
  // Keyed by id so state such as an export error does not carry over to another version.
  return <PlanView key={plan.data.id} plan={plan.data} />;
}

function PlanView({ plan }: { plan: Plan }) {
  const process = useProcess(plan.process_id);
  const project = useProject(process.data?.project_id ?? "", Boolean(process.data));
  const versions = usePlans(plan.process_id);
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const items = versions.data?.items ?? [];
  // Compare needs a second version, the τ trace a τ change; until then the tab is not offered.
  const tauChanges = tauTrace(plan).length;
  const tabs = TABS.filter((x) => (x !== "compare" || items.length > 1) && (x !== "tau" || tauChanges > 0));
  const tab: Tab = tabs.includes(params.get("tab") as Tab) ? (params.get("tab") as Tab) : "overview";
  const [exportError, setExportError] = useState<string | null>(null);
  const done = plan.checklist_coverage.filter((c) => c.status === "addressed").length;
  const na = plan.checklist_coverage.filter((c) => c.status === "not_applicable").length;
  const missing = plan.checklist_coverage.length - done - na;
  const processName = process.data?.name ?? "…";
  const wide = tab === "diagram";

  // Links to a step land on the Steps tab; scroll once its card is there.
  useEffect(() => {
    if (tab !== "steps" || !location.hash) return;
    document.getElementById(location.hash.slice(1))?.scrollIntoView({ block: "start" });
  }, [tab, location.hash]);

  async function exportMarkdown() {
    setExportError(null);
    try {
      const text = await getPlanMarkdown(plan.id);
      const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `plan-v${plan.version}.md`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setExportError(errorMessage(error));
    }
  }

  return (
    <>
      <PageHeader
        back={{ label: processName, to: `/processes/${plan.process_id}` }}
        context={project.data?.name}
        title={t.plans.title(plan.version)}
        actions={
          <>
            {items.length > 1 && (
              <Select
                aria-label={t.plans.version}
                value={plan.id}
                onChange={(event) => navigate(`/plans/${event.target.value}${location.search}`)}
                className="w-full sm:w-72"
              >
                {items.map((v) => (
                  <option key={v.id} value={v.id}>
                    {t.plans.versionOption(v.version, formatDateTime(v.created_at), v.parent_version)}
                  </option>
                ))}
              </Select>
            )}
            <Button variant="secondary" icon={Download} onClick={() => void exportMarkdown()}>
              {t.plans.exportMarkdown}
            </Button>
            <Button variant="secondary" icon={FolderArchive} href={`${API_BASE_URL}/plans/${encodeURIComponent(plan.id)}/export.zip`}>
              {t.plans.exportServices}
            </Button>
            <Button variant="secondary" icon={Download} onClick={() => downloadJson(plan, `plan-v${plan.version}.json`)}>
              {t.plans.exportJson}
            </Button>
          </>
        }
      />

      <PlanFacts
        facts={[
          { label: t.plans.facts.status, value: <Status tone={plan.status === "complete" ? "success" : "warning"}>{t.plans.status[plan.status] ?? plan.status}</Status> },
          { label: t.plans.facts.steps, value: t.plans.counts(plan.steps.length, plan.changes.length) },
          { label: t.plans.facts.checklist, value: t.plans.coverageCounts(done, na, missing) },
          { label: t.plans.facts.made, value: formatDateTime(plan.created_at) },
          process.data && {
            label: t.plans.facts.process,
            value: (
              <span className="flex flex-wrap items-center gap-2">
                {process.data.level !== null && (
                  <Tag tone="info">{t.levels.badge(process.data.level, t.levels.name[process.data.level] ?? "")}</Tag>
                )}
                {processName}
              </span>
            ),
          },
          plan.parent_version && {
            label: t.plans.facts.revised,
            value: (
              <>
                {t.plans.revisedFrom(plan.parent_version)}
                {plan.revision && <q className="ml-1">{plan.revision.constraint}</q>}
              </>
            ),
          },
        ]}
      />
      {plan.status === "partial" && <Alert tone="warning" title={t.plans.partialNote} className="mb-5" />}
      <div className="mb-5 empty:hidden">
        <PlanEvaluation projectId={process.data?.project_id} planId={plan.id} processId={plan.process_id} version={plan.version} />
      </div>
      <div className="mb-5 empty:hidden">
        <ImplementerNotes notes={notesOf(plan)} />
      </div>
      {exportError && <Alert tone="error" title={exportError} className="mb-5" />}

      {/* The tabs do not fit a phone; the row scrolls instead of widening the page. */}
      <div className="overflow-x-auto">
        <Tabs
          tabs={tabs.map((value) => ({ value, label: t.plans.tabs[value], count: value === "tau" ? tauChanges : undefined }))}
          value={tab}
          onChange={(next) => setParams(next === "overview" ? {} : { tab: next }, { replace: true })}
          label={t.plans.tabsLabel}
          idPrefix="plan"
        />
      </div>

      {/* The diagram needs the width more than the thread needs to sit beside it; there the thread
          moves under the tab. */}
      <div className={cn("mt-6 grid items-start gap-6", !wide && "lg:grid-cols-[minmax(0,1fr)_360px]")}>
        <div className="min-w-0">
          <div role="tabpanel" id={`plan-panel-${tab}`} aria-labelledby={`plan-tab-${tab}`}>
            {tab === "overview" && <PlanOverview plan={plan} />}
            {tab === "diagram" && <PlanDiagramTab plan={plan} />}
            {tab === "tau" && <TauTrace plan={plan} projectId={process.data?.project_id} />}
            {tab === "steps" && <Steps plan={plan} />}
            {tab === "files" && process.data && (
              <CodeExplorer projectId={process.data.project_id} changes={changesFromPlans([{ steps: plan.steps }])} />
            )}
            {tab === "trace" && <PlanTrace plan={plan} />}
            {tab === "compare" && (
              <PlanCompare
                plan={plan}
                versions={items}
                otherId={params.get("with")}
                onPick={(other) => setParams({ tab: "compare", with: other }, { replace: true })}
              />
            )}
          </div>
        </div>
        <aside className={cn(!wide && "lg:sticky lg:top-20", wide && "max-w-[720px]")}>
          <RevisionPanel plan={plan} />
        </aside>
      </div>
    </>
  );
}

interface Fact {
  label: string;
  value: ReactNode;
}

/** The plan's facts as labelled cells on one rule-separated strip, instead of loose fragments. */
function PlanFacts({ facts }: { facts: (Fact | null | undefined | false | 0)[] }) {
  const shown = facts.filter((fact): fact is Fact => Boolean(fact));
  return (
    <dl
      aria-label={t.plans.facts.label}
      className="mb-6 grid grid-cols-2 gap-y-4 border-y border-line py-4 sm:flex sm:flex-wrap sm:gap-y-3 sm:divide-x sm:divide-line"
    >
      {shown.map((fact) => (
        <div key={fact.label} className="min-w-0 pr-6 sm:px-6 sm:first:pl-0">
          <dt className="text-label font-normal text-ink-3">{fact.label}</dt>
          <dd className="mt-1 text-small text-ink">{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Steps({ plan }: { plan: Plan }) {
  const changes = new Map(plan.changes.map((c) => [c.id, c]));
  const groups = groupByService(plan.steps);
  if (groups.length === 0) return <p className="text-body text-ink-2">{t.services.none}</p>;
  return (
    <div className="flex flex-col gap-10">
      <ChangeMapTable plan={plan} />
      {groups.map((group) => (
        <section key={group.service} id={`service-${group.service}`} aria-labelledby={`service-${group.service}-title`} className="scroll-mt-24">
          <header className="mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line pb-2">
            <h2 id={`service-${group.service}-title`} className="text-h3 text-heading">
              {t.services.name[group.service]}
            </h2>
            <span className="text-small text-ink-2">
              {t.services.steps(group.steps.length)} · {t.services.files(group.created, group.changed, group.removed)}
            </span>
          </header>
          <div className="flex flex-col gap-6">
            {PLAN_LAYER_ORDER.map((layer) => {
              const steps = group.steps.filter((s) => s.layer === layer);
              if (steps.length === 0) return null;
              return (
                <div key={layer}>
                  <h3 className="mb-2 text-label text-ink-2">{t.layers[layer]}</h3>
                  <div className="flex flex-col gap-4">
                    {steps.map((step) => (
                      <StepCard
                        key={step.id}
                        step={step}
                        sources={step.change_ids.map((id) => changes.get(id)).filter((c): c is PlanChange => c !== undefined)}
                      />
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}
