import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { getStackReport } from "@/lib/api/stackEval";
import { formatRatio, stackText } from "./stackText";

const text = stackText.card;

/** A link to the stack evaluation, shown only on the project the case study belongs to. */
export function StackEvalCard({ projectId }: { projectId: string }) {
  const report = useQuery({ queryKey: ["projects", projectId, "stack-eval"], queryFn: () => getStackReport(projectId) });
  const data = report.data;
  if (!data) return null;

  const stack = data.e3s.iterations[0]?.metrics.find((m) => m.metric === "recall_stack");
  const labelled = data.e1s.levels.full.label;
  const changes = data.e2s.summary.full;

  return (
    <Card bodyClassName="p-0">
      <Link to={`/projects/${projectId}/eval-stack`} className="flex items-center gap-4 px-6 py-5 hover:bg-gray-25 focus-visible:bg-gray-25">
        <span className="min-w-0 flex-1">
          <h3 className="text-h4 text-heading">{text.title}</h3>
          <span className="mt-1 block text-small text-ink-2">{text.hint}</span>
          <span className="mt-2 block text-small tabular-nums text-ink">
            {stack && text.metrics(formatRatio(stack.full.mean), formatRatio(stack.generic.mean))}
            {" · "}
            {text.detection(labelled.tp, labelled.tp + labelled.fn, changes.tp, changes.tp + changes.fn)}
          </span>
        </span>
        <Icon icon={ChevronRight} size={20} className="shrink-0 text-ink-3" />
      </Link>
    </Card>
  );
}
