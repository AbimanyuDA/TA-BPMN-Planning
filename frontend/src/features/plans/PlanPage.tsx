import { Download } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { SegmentedTabs } from "@/components/ui/SegmentedTabs";
import { Select } from "@/components/ui/Select";
import { Status } from "@/components/ui/Status";
import { downloadJson } from "@/features/mapping/transfer";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { usePlan, usePlans } from "@/lib/api/planQueries";
import { getPlanMarkdown } from "@/lib/api/plans";
import { useProcess, useProject } from "@/lib/api/queries";
import { PLAN_LAYER_ORDER, type Plan } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { PlanCompare } from "./PlanCompare";
import { PlanOverview } from "./PlanOverview";
import { PlanTrace } from "./PlanTrace";
import { RevisionPanel } from "./RevisionPanel";
import { StepCard } from "./StepCard";

type Tab = "overview" | "steps" | "trace" | "compare";
const TABS: Tab[] = ["overview", "steps", "trace", "compare"];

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
  // Compare needs a second version; until there is one the tab is not offered.
  const tabs = items.length > 1 ? TABS : TABS.filter((x) => x !== "compare");
  const tab: Tab = tabs.includes(params.get("tab") as Tab) ? (params.get("tab") as Tab) : "overview";
  const [exportError, setExportError] = useState<string | null>(null);
  const done = plan.checklist_coverage.filter((c) => c.status === "addressed").length;
  const na = plan.checklist_coverage.filter((c) => c.status === "not_applicable").length;
  const missing = plan.checklist_coverage.length - done - na;
  const processName = process.data?.name ?? "…";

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
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: project.data?.name ?? "…", to: process.data ? `/projects/${process.data.project_id}` : undefined },
          { label: processName, to: `/processes/${plan.process_id}` },
          { label: t.plans.crumb(plan.version) },
        ]}
        title={t.plans.title(plan.version)}
        actions={
          <>
            {items.length > 1 && (
              <Select
                aria-label={t.plans.version}
                value={plan.id}
                onChange={(event) => navigate(`/plans/${event.target.value}${location.search}`)}
                className="w-72"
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
            <Button variant="secondary" icon={Download} onClick={() => downloadJson(plan, `plan-v${plan.version}.json`)}>
              {t.plans.exportJson}
            </Button>
          </>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-x-6 gap-y-2">
        <Status tone={plan.status === "complete" ? "success" : "warning"}>{t.plans.status[plan.status]}</Status>
        <span className="text-small text-ink">{t.plans.counts(plan.steps.length, plan.changes.length)}</span>
        <span className="text-small text-ink-2">{t.plans.coverageCounts(done, na, missing)}</span>
        <span className="text-small text-ink-3">{formatDateTime(plan.created_at)}</span>
        {plan.parent_version && (
          <span className="text-small text-ink-2">
            {t.plans.revisedFrom(plan.parent_version)}
            {plan.revision && <q className="ml-1 text-ink">{plan.revision.constraint}</q>}
          </span>
        )}
      </div>
      {plan.status === "partial" && <Alert tone="warning" title={t.plans.partialNote} className="mb-5" />}
      {exportError && <Alert tone="error" title={exportError} className="mb-5" />}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0">
          <SegmentedTabs
            tabs={tabs.map((value) => ({ value, label: t.plans.tabs[value] }))}
            value={tab}
            onChange={(next) => setParams(next === "overview" ? {} : { tab: next }, { replace: true })}
            label={t.plans.tabsLabel}
            idPrefix="plan"
          />

          <div role="tabpanel" id={`plan-panel-${tab}`} aria-labelledby={`plan-tab-${tab}`} className="mt-5">
            {tab === "overview" && <PlanOverview plan={plan} />}
            {tab === "steps" && <Steps plan={plan} />}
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
        <aside className="lg:sticky lg:top-20">
          <RevisionPanel plan={plan} />
        </aside>
      </div>
    </>
  );
}

function Steps({ plan }: { plan: Plan }) {
  return (
    <div className="flex flex-col gap-8">
      {PLAN_LAYER_ORDER.map((layer) => {
        const steps = plan.steps.filter((s) => s.layer === layer);
        if (steps.length === 0) return null;
        return (
          <section key={layer} aria-labelledby={`layer-${layer}`}>
            <h2 id={`layer-${layer}`} className="mb-3 text-h3 text-heading">
              {t.layers[layer]}
            </h2>
            <div className="flex flex-col gap-4">
              {steps.map((step) => (
                <StepCard key={step.id} step={step} />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
