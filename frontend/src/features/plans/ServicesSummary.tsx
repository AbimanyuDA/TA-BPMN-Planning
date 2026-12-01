import { Link } from "react-router";
import type { PlanStep } from "@/lib/api/types";
import { t } from "@/messages/en";
import { groupByService } from "./services";

const SHOWN_FILES = 4;

/** Which parts of the system the plan touches, as a developer would list them before starting. */
export function ServicesSummary({ steps }: { steps: PlanStep[] }) {
  const groups = groupByService(steps);
  if (groups.length === 0) return <p className="text-small text-ink-2">{t.services.none}</p>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {groups.map((group) => {
        const files = [...new Map(group.steps.map((s) => [s.target.path, s.action])).entries()];
        return (
          <li key={group.service} className="flex flex-col rounded-card border border-line bg-white px-4 py-3">
            <p className="text-body font-semibold text-heading">{t.services.name[group.service]}</p>
            <p className="text-small text-ink-2">{t.services.files(group.created, group.changed, group.removed)}</p>
            <ul className="mt-2 flex flex-col gap-1">
              {files.slice(0, SHOWN_FILES).map(([path, action]) => (
                <li key={path} className="flex min-w-0 items-baseline gap-1.5 text-small">
                  <span className="w-12 shrink-0 text-label text-ink-3">{t.plans.actions[action]}</span>
                  <span className="truncate font-mono text-code text-ink" title={path}>
                    {path.split("/").slice(-2).join("/")}
                  </span>
                </li>
              ))}
              {files.length > SHOWN_FILES && <li className="text-small text-ink-3">+{files.length - SHOWN_FILES}</li>}
            </ul>
            <Link
              to={{ search: "?tab=steps", hash: `#service-${group.service}` }}
              className="mt-auto pt-2 text-small font-semibold text-link hover:underline"
            >
              {t.services.steps(group.steps.length)}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
