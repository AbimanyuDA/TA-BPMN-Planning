import { Code2, LayoutDashboard, Network } from "lucide-react";
import { useId, useState } from "react";
import { Link, NavLink } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { useProjectPlans } from "@/lib/api/planQueries";
import { useProcessMap } from "@/lib/api/queries";
import { cn } from "@/lib/cn";
import { formatShortDateTime } from "@/lib/format";
import { t } from "@/messages/en";
import { ProcessTreeNav, rowClass } from "./ProcessTreeNav";
import { ProjectSwitcher } from "./ProjectSwitcher";

const PLANS_SHOWN = 5;

interface ProjectNavProps {
  projectId: string;
  processId?: string | null;
  planId?: string | null;
  projectPlanId?: string | null;
}

const pageLink = ({ isActive }: { isActive: boolean }) => cn(rowClass(isActive), "gap-3 text-body");

function SectionTitle({ id, children }: { id?: string; children: string }) {
  return (
    <h2 id={id} className="px-2 pb-1.5 text-label text-ink-2">
      {children}
    </h2>
  );
}

/** The sidebar while a project is open: switch project, its own pages, its processes with their
 * plans, and its whole-project plans. */
export function ProjectNav({ projectId, processId = null, planId = null, projectPlanId = null }: ProjectNavProps) {
  // The map as the project is being redesigned, the same default as the process map page.
  const map = useProcessMap(projectId, "draft");
  const pickerId = useId();

  return (
    <div className="flex flex-col gap-6">
      <ProjectSwitcher projectId={projectId} />

      <nav aria-label={t.nav.project} className="flex flex-col gap-px">
        <NavLink to={`/projects/${projectId}`} end className={pageLink}>
          <Icon icon={LayoutDashboard} size={18} />
          {t.nav.overview}
        </NavLink>
        <NavLink to={`/projects/${projectId}/levels/map`} className={pageLink}>
          <Icon icon={Network} size={18} />
          {t.nav.processMap}
        </NavLink>
        <NavLink to={`/projects/${projectId}/code`} className={pageLink}>
          <Icon icon={Code2} size={18} />
          {t.nav.code}
        </NavLink>
      </nav>

      <section aria-labelledby={`${pickerId}-processes`}>
        <SectionTitle id={`${pickerId}-processes`}>{t.nav.processes}</SectionTitle>
        {map.isPending ? (
          <div aria-hidden className="mx-2 h-24 animate-pulse rounded-control bg-gray-50" />
        ) : (
          <ProcessTreeNav processes={map.data?.processes ?? []} links={map.data?.links ?? []} processId={processId} planId={planId} />
        )}
      </section>

      <ProjectPlans projectId={projectId} current={projectPlanId} />
    </div>
  );
}

function ProjectPlans({ projectId, current }: { projectId: string; current: string | null }) {
  const plans = useProjectPlans(projectId);
  const [all, setAll] = useState(false);
  const items = plans.data?.items ?? [];
  if (items.length === 0) return null;
  const shown = all ? items : items.slice(0, PLANS_SHOWN);
  return (
    <section aria-label={t.nav.projectPlans}>
      <SectionTitle>{t.nav.projectPlans}</SectionTitle>
      <ul className="flex flex-col gap-px">
        {shown.map((plan) => {
          const here = plan.id === current;
          return (
            <li key={plan.id}>
              <Link to={`/project-plans/${plan.id}`} aria-current={here ? "page" : undefined} className={rowClass(here)}>
                <span className="w-6 shrink-0 font-mono text-label">{t.nav.planItem(plan.version)}</span>
                <span className={cn("truncate", !here && "text-ink-3")}>{formatShortDateTime(plan.created_at)}</span>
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
    </section>
  );
}
