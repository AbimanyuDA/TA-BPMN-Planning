import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { errorMessage } from "@/lib/api/errors";
import { COMPARE_MODES, getGraphComparison } from "@/lib/api/graphCompare";
import { useProject } from "@/lib/api/queries";
import { t } from "@/messages/en";
import { ConclusionCard } from "./ConclusionCard";
import { DetectionTable } from "./DetectionTable";
import { graphText, MODE } from "./graphText";
import { PlanComparison } from "./PlanComparison";

/** Why a graph: the same BPMN changes read and planned with the activity graph and without it. */
export function GraphComparePage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const comparison = useQuery({
    queryKey: ["projects", projectId, "graph-comparison"],
    queryFn: () => getGraphComparison(projectId),
    staleTime: 0,
  });

  return (
    <>
      <PageHeader
        back={{ label: project.data?.name ?? t.common.loading, to: `/projects/${projectId}` }}
        title={graphText.title}
        description={graphText.description}
      />
      {comparison.isPending && <div className="h-64 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={graphText.loading} />}
      {comparison.isError && (
        <Alert tone="error" title={graphText.loadFailed}>
          {errorMessage(comparison.error)}
        </Alert>
      )}
      {comparison.data && (
        <div className="flex flex-col gap-6">
          <ConclusionCard comparison={comparison.data} />
          <Setup />
          <DetectionTable detection={comparison.data.detection} />
          {comparison.data.plans.map((group) => (
            <PlanComparison key={`${group.iteration}-${group.part}`} group={group} />
          ))}
          <Alert tone="warning" title={graphText.limits.title}>
            <ul className="mt-1 flex list-disc flex-col gap-1.5 pl-5">
              {graphText.limits.items.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </Alert>
        </div>
      )}
    </>
  );
}

function Setup() {
  return (
    <Card title={graphText.setup.title} bodyClassName="flex flex-col gap-5">
      <div className="grid gap-6 md:grid-cols-2">
        {[true, false].map((graph) => (
          <section key={String(graph)}>
            <h3 className="mb-2 text-body font-semibold text-heading">{graph ? graphText.withGraph : graphText.withoutGraph}</h3>
            <dl className="flex flex-col gap-3 border-l-2 border-line pl-4">
              {COMPARE_MODES.filter((mode) => MODE[mode].graph === graph).map((mode) => (
                <div key={mode}>
                  <dt className="text-small font-semibold text-ink">{MODE[mode].label}</dt>
                  <dd className="text-small text-ink-2">{MODE[mode].input}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
      <p className="text-small text-ink-2">{graphText.setup.same}</p>
    </Card>
  );
}
