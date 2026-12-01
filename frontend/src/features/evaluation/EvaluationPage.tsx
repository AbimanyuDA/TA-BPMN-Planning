import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { useLocation, useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { type EvalReport, getEvalReport } from "@/lib/api/evaluation";
import { useProject } from "@/lib/api/queries";
import { t } from "@/messages/en";
import { LayerRecallCard, ScenarioOverview } from "./ScenarioOverview";
import { ScenarioSection } from "./ScenarioSection";
import { ReadingGuide, ScoreTiles } from "./ScoreTiles";
import { evalText, projectSlug } from "./text";

/** One E3 evaluation of a project: the plan against an LLM-written reference implementation. */
export function EvaluationPage() {
  const { projectId = "", reportId = "" } = useParams();
  const project = useProject(projectId);
  // Always fresh: the point is to see an edited pencocokan.json at once.
  const report = useQuery({
    queryKey: ["projects", projectId, "eval-reports", reportId],
    queryFn: () => getEvalReport(projectId, reportId),
    staleTime: 0,
  });
  const projectName = project.data?.name ?? t.common.loading;
  const { hash } = useLocation();
  const loaded = Boolean(report.data);

  // A link from a plan page points at one scenario (#skenario-A); the section exists only once
  // the report has loaded, so the browser cannot scroll there by itself.
  useEffect(() => {
    if (!loaded || !hash) return;
    document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView({ block: "start" });
  }, [loaded, hash]);

  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: projectName, to: `/projects/${projectId}` },
          { label: evalText.crumb },
        ]}
        title={report.data ? `${evalText.titlePrefix}: ${report.data.title}` : evalText.titlePrefix}
        description={report.data?.description}
        actions={<Tag tone="warning">{evalText.temporary}</Tag>}
      />
      {report.isPending && (
        <div className="h-64 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={evalText.loading} />
      )}
      {report.isError && (
        <Alert tone="error" title={evalText.loadFailed}>
          {errorMessage(report.error)}
        </Alert>
      )}
      {report.data && <Report report={report.data} slug={project.data ? projectSlug(project.data.root_path) : "<proyek>"} />}
    </>
  );
}

function Report({ report, slug }: { report: EvalReport; slug: string }) {
  return (
    <div className="flex flex-col gap-6">
      <ScoreTiles scores={report.scores} />
      <ReadingGuide scores={report.scores} />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <ScenarioOverview scenarios={report.scenarios} />
        <LayerRecallCard layers={report.layers} />
      </div>
      {report.scenarios.map((scenario) => (
        <ScenarioSection key={scenario.id} scenario={scenario} />
      ))}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card title={evalText.findings}>
          <ol className="flex list-decimal flex-col gap-4 pl-5">
            {report.findings.map((f) => (
              <li key={f.title} className="pl-1">
                <p className="font-semibold text-ink">{f.title}</p>
                <p className="mt-1 text-body text-ink-2">{f.body}</p>
              </li>
            ))}
          </ol>
        </Card>
        <div className="flex flex-col gap-6">
          <Alert tone="warning" title={evalText.threats}>
            <ul className="mt-1 flex list-disc flex-col gap-2 pl-5">
              {report.threats.map((threat) => (
                <li key={threat}>{threat}</li>
              ))}
            </ul>
          </Alert>
          <SourceCard report={report} slug={slug} />
        </div>
      </div>
    </div>
  );
}

function SourceCard({ report, slug }: { report: EvalReport; slug: string }) {
  const s = evalText.source;
  const rows = [
    [s.implementor, report.implementor],
    [s.judge, report.judge],
    [s.rule, report.point_rule],
    [s.repo, report.implementation_repo],
  ].filter(([, value]) => value);
  return (
    <Card title={s.title}>
      <dl className="flex flex-col gap-3 text-small">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-label text-ink-2">{label}</dt>
            <dd className="text-ink">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-4 border-t border-line pt-4 text-small text-ink-3">{s.files(slug, report.id)}</p>
    </Card>
  );
}
