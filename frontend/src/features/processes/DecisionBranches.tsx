import { ArrowRight, Diamond } from "lucide-react";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import type { DecisionBranch, DecisionView } from "./decision";

interface DecisionBranchesProps {
  decision: DecisionView;
  removed?: boolean; // the whole decision is gone: show it muted
  branchChange?: "added" | "removed"; // what happened to the highlighted branch
}

/** A decision as it reads on the diagram: the question, then one row per outcome. */
export function DecisionBranches({ decision, removed = false, branchChange }: DecisionBranchesProps) {
  return (
    <figure className={cn("mt-2 rounded-control border border-line bg-gray-25 px-3 py-2.5", removed && "opacity-70")}>
      <figcaption>
        <span className="flex items-start gap-1.5 text-small font-semibold text-ink">
          <Icon icon={Diamond} size={16} className="mt-0.5 shrink-0 text-brand" />
          <span className={cn(removed && "line-through decoration-ink-3")}>
            {decision.question || t.decision.unnamedQuestion}
          </span>
        </span>
        {decision.after && <span className="mt-0.5 block pl-[22px] text-small text-ink-3">{t.decision.after(decision.after)}</span>}
      </figcaption>
      <ul
        aria-label={t.decision.outcomes}
        className="mt-2 ml-[7px] grid grid-cols-[max-content_minmax(0,1fr)] gap-x-2.5 gap-y-2 border-l-2 border-line-strong pl-3"
      >
        {decision.branches.map((branch) => (
          <Branch key={branch.to} branch={branch} change={branch.isNew ? branchChange : undefined} />
        ))}
      </ul>
    </figure>
  );
}

function Branch({ branch, change }: { branch: DecisionBranch; change?: "added" | "removed" }) {
  const condition = branch.isDefault ? (
    t.decision.otherwise
  ) : branch.condition ? (
    <>
      {t.decision.when} <code className="font-mono text-[13px] text-ink">{branch.condition}</code>
    </>
  ) : (
    t.decision.noCondition
  );
  return (
    <li className="col-span-2 grid grid-cols-subgrid items-start text-small">
      <span className="flex flex-col items-start gap-0.5">
        <Tag tone={change === "added" ? "success" : change === "removed" ? "error" : "neutral"}>
          {branch.label ?? t.decision.unnamedBranch}
        </Tag>
        {change && <span className="text-label text-ink-2">{change === "added" ? t.decision.newBranch : t.decision.removedBranch}</span>}
      </span>
      <span className="min-w-0">
        <span className="flex items-start gap-1 text-ink">
          <Icon icon={ArrowRight} size={14} className="mt-[5px] shrink-0 text-ink-3" />
          <span className={cn("min-w-0", change === "removed" && "line-through decoration-ink-3")}>{branch.toName}</span>
        </span>
        <span className="mt-0.5 block pl-[18px] text-ink-3">{condition}</span>
      </span>
    </li>
  );
}
