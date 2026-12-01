import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { listEvalReports } from "@/lib/api/evaluation";
import { evalText, formatPercent, projectSlug } from "./text";

const text = evalText.card;

/** The project's E3 evaluations, found by folder name under eval/ground_truth. */
export function EvaluationsCard({ projectId, rootPath }: { projectId: string; rootPath: string }) {
  const reports = useQuery({ queryKey: ["projects", projectId, "eval-reports"], queryFn: () => listEvalReports(projectId) });

  return (
    <Card title={text.title} actions={<Tag tone="warning">{evalText.temporary}</Tag>} bodyClassName="p-0">
      <p className="border-b border-line px-6 py-3 text-small text-ink-2">{text.hint}</p>
      {reports.isPending && <div className="m-6 h-12 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
      {reports.isError && (
        <div className="p-6">
          <Alert tone="error" title={text.loadFailed}>
            {errorMessage(reports.error)}
          </Alert>
        </div>
      )}
      {reports.data?.length === 0 && <p className="px-6 py-5 text-small text-ink-3">{text.empty(projectSlug(rootPath))}</p>}
      {reports.data && reports.data.length > 0 && (
        <ul>
          {reports.data.map((r) => (
            <li key={r.id} className="border-b border-line last:border-0">
              <Link
                to={`/projects/${projectId}/eval/${r.id}`}
                className="flex items-center gap-4 px-6 py-4 hover:bg-gray-25 focus-visible:bg-gray-25"
              >
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-baseline gap-x-3">
                    <span className="font-semibold text-link">{r.title}</span>
                    {r.date && <span className="text-small text-ink-3">{r.date}</span>}
                  </span>
                  {r.scores ? (
                    <span className="mt-1 block text-small tabular-nums text-ink-2">
                      {text.metrics(formatPercent(r.scores.recall_lenient), formatPercent(r.scores.precision), formatPercent(r.scores.f1_lenient))}
                    </span>
                  ) : (
                    <span className="mt-1 block text-small text-error">
                      {text.broken}: {r.problem}
                    </span>
                  )}
                </span>
                <Icon icon={ChevronRight} size={20} className="shrink-0 text-ink-3" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
