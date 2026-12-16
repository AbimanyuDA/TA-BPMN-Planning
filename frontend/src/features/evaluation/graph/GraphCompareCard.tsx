import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { getGraphComparison } from "@/lib/api/graphCompare";
import { formatRatio } from "../stack/stackText";
import { graphText } from "./graphText";

/** A link to the comparison, shown only on the project the case study belongs to. */
export function GraphCompareCard({ projectId }: { projectId: string }) {
  const comparison = useQuery({ queryKey: ["projects", projectId, "graph-comparison"], queryFn: () => getGraphComparison(projectId) });
  if (!comparison.data) return null;

  return (
    <Card bodyClassName="p-0">
      <Link to={`/projects/${projectId}/eval-graph`} className="flex items-center gap-4 px-6 py-5 hover:bg-gray-25 focus-visible:bg-gray-25">
        <span className="min-w-0 flex-1">
          <h3 className="text-h4 text-heading">{graphText.title}</h3>
          <span className="mt-1 block text-small text-ink-2">{graphText.card.hint}</span>
          {comparison.data.plans.map((group) => {
            const f1 = group.metrics.find((m) => m.metric === "f1")?.modes;
            if (!f1) return null;
            return (
              <span key={`${group.iteration}-${group.part}`} className="mt-1 block text-small tabular-nums text-ink first-of-type:mt-2">
                {graphText.card.f1(group.iteration, group.part, formatRatio(f1.full.mean), formatRatio(f1.text.mean), formatRatio(f1.elements.mean))}
              </span>
            );
          })}
        </span>
        <Icon icon={ChevronRight} size={20} className="shrink-0 text-ink-3" />
      </Link>
    </Card>
  );
}
