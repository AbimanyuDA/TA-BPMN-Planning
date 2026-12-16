import { ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { usePlans } from "@/lib/api/planQueries";
import type { CallLink, Process } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { formatShortDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { ancestorsOf, buildProcessTree, type ProcessNode } from "./processTree";

const PLANS_SHOWN = 5;
const INDENT = 14;

export const rowClass = (current: boolean) =>
  cn(
    "relative flex min-h-8 min-w-0 flex-1 items-center gap-2 rounded-control px-2 py-1 text-small",
    current
      ? "bg-white font-semibold text-heading before:absolute before:inset-y-1 before:left-0 before:w-[3px] before:rounded-pill before:bg-brand"
      : "text-ink-2 hover:bg-gray-50 hover:text-ink",
  );

interface ProcessTreeNavProps {
  processes: Process[];
  links: CallLink[];
  processId: string | null;
  planId: string | null;
}

/** The project's processes as their call activities nest them. The open process and the ones above
 * it start unfolded; the reader can fold or unfold any other. An unfolded process shows its plans,
 * then the processes it calls. */
export function ProcessTreeNav({ processes, links, processId, planId }: ProcessTreeNavProps) {
  const tree = useMemo(() => buildProcessTree(processes, links), [processes, links]);
  const auto = useMemo(
    // With no process open, the top level starts unfolded so the tree is not a single line.
    () => new Set(processId ? [...ancestorsOf(tree, processId), processId] : tree.map((n) => n.process.id)),
    [tree, processId],
  );
  // What the reader folded or unfolded by hand wins over the automatic unfolding.
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const [closed, setClosed] = useState<ReadonlySet<string>>(new Set());
  const isOpen = (id: string) => !closed.has(id) && (opened.has(id) || auto.has(id));

  function toggle(id: string) {
    const without = (set: ReadonlySet<string>) => new Set([...set].filter((x) => x !== id));
    if (isOpen(id)) {
      setOpened(without);
      setClosed((set) => new Set(set).add(id));
    } else {
      setClosed(without);
      setOpened((set) => new Set(set).add(id));
    }
  }

  if (processes.length === 0) return <p className="px-2 text-small text-ink-3">{t.nav.noProcesses}</p>;
  return (
    <ul aria-label={t.nav.processes} className="flex flex-col gap-px">
      {tree.map((node) => (
        <Branch key={node.process.id} node={node} depth={0} isOpen={isOpen} toggle={toggle} processId={processId} planId={planId} />
      ))}
    </ul>
  );
}

interface BranchProps {
  node: ProcessNode;
  depth: number;
  isOpen: (id: string) => boolean;
  toggle: (id: string) => void;
  processId: string | null;
  planId: string | null;
}

function Branch({ node, depth, isOpen, toggle, processId, planId }: BranchProps) {
  const { process } = node;
  const open = isOpen(process.id);
  const here = process.id === processId;
  const groupId = `nav-process-${process.id}`;
  return (
    <li>
      <div className="flex items-center gap-0.5" style={{ paddingLeft: depth * INDENT }}>
        <button
          type="button"
          onClick={() => toggle(process.id)}
          aria-expanded={open}
          aria-controls={groupId}
          aria-label={open ? t.nav.hideInside(process.name) : t.nav.showInside(process.name)}
          className="grid size-6 shrink-0 place-items-center rounded-control text-ink-3 hover:bg-gray-50 hover:text-ink"
        >
          <Icon icon={ChevronRight} size={14} className={cn("transition-transform", open && "rotate-90")} />
        </button>
        <Link
          to={`/processes/${process.id}`}
          aria-current={here ? (planId ? "location" : "page") : undefined}
          className={rowClass(here && !planId)}
          title={process.name}
        >
          {process.level !== null && (
            <span className={cn("w-5 shrink-0 font-mono text-label font-normal", here ? "text-brand" : "text-ink-3")}>
              {t.levels.short(process.level)}
            </span>
          )}
          <span className={cn("truncate", here && planId && "font-semibold text-heading")}>{process.name}</span>
        </Link>
      </div>
      {open && (
        <ul id={groupId} className="flex flex-col gap-px">
          <PlanItems processId={process.id} planId={planId} depth={depth + 1} quietWhenEmpty={node.children.length > 0} />
          {node.children.map((child) => (
            <Branch key={child.process.id} node={child} depth={depth + 1} isOpen={isOpen} toggle={toggle} processId={processId} planId={planId} />
          ))}
        </ul>
      )}
    </li>
  );
}

/** The plans of one process, newest first, as rows under it. */
interface PlanItemsProps {
  processId: string;
  planId: string | null;
  depth: number;
  /** A process that only groups others says nothing when it has no plans of its own. */
  quietWhenEmpty: boolean;
}

function PlanItems({ processId, planId, depth, quietWhenEmpty }: PlanItemsProps) {
  const plans = usePlans(processId);
  const [all, setAll] = useState(false);
  const items = plans.data?.items ?? [];
  // The ruler lines the plans up under the process name, past the fold button.
  const indent = { marginLeft: depth * INDENT + 12 };
  if (plans.isPending) return <li aria-hidden className="my-1 h-6 animate-pulse rounded-control bg-gray-50" style={indent} />;
  if (items.length === 0) {
    if (quietWhenEmpty) return null;
    return (
      <li className="py-1 pl-3 text-label font-normal text-ink-3" style={indent}>
        {t.nav.noPlans}
      </li>
    );
  }
  // Keep the open plan in view even when it is older than the first few.
  const openIndex = items.findIndex((p) => p.id === planId);
  const shown = all ? items : items.slice(0, Math.max(PLANS_SHOWN, openIndex + 1));
  return (
    <li style={indent} className="border-l border-line pl-1.5">
      <ul aria-label={t.nav.plans} className="flex flex-col gap-px py-0.5">
        {shown.map((plan) => {
          const here = plan.id === planId;
          return (
            <li key={plan.id}>
              <Link to={`/plans/${plan.id}`} aria-current={here ? "page" : undefined} className={rowClass(here)}>
                <span className="w-6 shrink-0 font-mono text-label">{t.nav.planItem(plan.version)}</span>
                <span className={cn("truncate", !here && "text-ink-3")}>{formatShortDateTime(plan.created_at)}</span>
                {plan.status === "partial" && <span aria-hidden className="ml-auto size-1.5 shrink-0 rounded-full bg-token" />}
              </Link>
            </li>
          );
        })}
        {shown.length < items.length && (
          <li>
            <button type="button" onClick={() => setAll(true)} className="px-2 py-1 text-label text-link hover:text-link-hover">
              {t.nav.showAll(items.length)}
            </button>
          </li>
        )}
      </ul>
    </li>
  );
}
