import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { getStackReport, type StackReport } from "@/lib/api/stackEval";
import { useProject } from "@/lib/api/queries";
import { t } from "@/messages/en";
import { evalText } from "../text";
import { CaseStudySection } from "./CaseStudySection";
import { E1sSection, E2sSection } from "./DetectionSections";
import { PlanQualitySection } from "./PlanQualitySection";
import { formatP, formatRatio, stackText } from "./stackText";

/** E1-S, E2-S and E3-S: the stack case study, the full method against the ablation. */
export function StackEvalPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const report = useQuery({
    queryKey: ["projects", projectId, "stack-eval"],
    queryFn: () => getStackReport(projectId),
    staleTime: 0,
  });

  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: project.data?.name ?? t.common.loading, to: `/projects/${projectId}` },
          { label: stackText.crumb },
        ]}
        title={stackText.title}
        description={stackText.description}
        actions={<Tag tone="warning">{evalText.temporary}</Tag>}
      />
      {report.isPending && <div className="h-64 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={stackText.loading} />}
      {report.isError && (
        <Alert tone="error" title={stackText.loadFailed}>
          {errorMessage(report.error)}
        </Alert>
      )}
      {report.data && <Report projectId={projectId} report={report.data} />}
    </>
  );
}

function Report({ projectId, report }: { projectId: string; report: StackReport }) {
  return (
    <div className="flex flex-col gap-6">
      <Setup report={report} />
      <CaseStudySection study={report.case} />
      <E1sSection e1s={report.e1s} />
      <E2sSection e2s={report.e2s} />
      <PlanQualitySection projectId={projectId} iterations={report.e3s.iterations} />
      <p className="text-small text-ink-3">{stackText.source}</p>
    </div>
  );
}

interface HeadlineProps {
  href: string;
  name: string;
  question: string;
  value: string;
  ablation: string;
}

function Headline({ href, name, question, value, ablation }: HeadlineProps) {
  return (
    <a href={href} className="group rounded-card border border-line bg-white p-5 transition-colors hover:border-brand-line focus-visible:outline-2 focus-visible:outline-brand">
      <span className="flex items-baseline justify-between gap-2">
        <span className="font-mono text-label font-semibold text-brand">{name}</span>
        <span className="text-small text-ink-3 transition-transform group-hover:translate-x-0.5" aria-hidden>
          →
        </span>
      </span>
      <span className="mt-1 block text-small text-ink-2">{question}</span>
      <span className="mt-3 block text-[2rem] font-bold leading-none tabular-nums text-heading">{value}</span>
      <span className="mt-2 block text-small tabular-nums text-ink-3">{ablation}</span>
    </a>
  );
}

function Setup({ report }: { report: StackReport }) {
  const s = stackText.setup;
  const h = stackText.summary;
  const labelled = report.e1s.levels;
  const changes = report.e2s.summary;
  const stack = report.e3s.iterations[0]?.metrics.find((m) => m.metric === "recall_stack");
  const taus = report.e1s.taus;
  const total = changes.full.tp + changes.full.fn;
  return (
    <Card title={s.title} bodyClassName="flex flex-col gap-5">
      <ul className="flex list-disc flex-col gap-1.5 pl-5 text-body text-ink-2">
        <li>{s.process(report.case.process)}</li>
        <li>{s.modes}</li>
        <li>{s.split}</li>
        <li>{s.order}</li>
      </ul>
      <section aria-label={h.label} className="grid gap-4 md:grid-cols-3">
        <Headline
          href="#e1s"
          name={h.e1s.name}
          question={h.e1s.question}
          value={h.of(labelled.full.label.tp, taus)}
          ablation={h.e1s.ablation(labelled.generic.label.tp, taus)}
        />
        <Headline
          href="#e2s"
          name={h.e2s.name}
          question={h.e2s.question}
          value={h.of(changes.full.tp, total)}
          ablation={h.e2s.ablation(changes.generic.tp, total)}
        />
        {stack && (
          <Headline
            href="#e3s"
            name={h.e3s.name}
            question={h.e3s.question}
            value={formatRatio(stack.full.mean)}
            ablation={h.e3s.ablation(formatRatio(stack.generic.mean), formatP(stack.p))}
          />
        )}
      </section>
    </Card>
  );
}
