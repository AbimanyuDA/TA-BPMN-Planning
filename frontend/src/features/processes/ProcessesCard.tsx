import { Network, Plus, Workflow } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { Status } from "@/components/ui/Status";
import { errorMessage } from "@/lib/api/errors";
import { useProcesses } from "@/lib/api/queries";
import { t } from "@/messages/en";
import { AddProcessDialog } from "./AddProcessDialog";
import { byLevel, levelPath } from "./levels";

export function ProcessesCard({ projectId }: { projectId: string }) {
  const processes = useProcesses(projectId);
  const [adding, setAdding] = useState(false);

  return (
    <Card
      title={t.processes.title}
      className="max-w-[880px]"
      bodyClassName="p-0"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {processes.data && processes.data.length > 0 && (
            <Button size="sm" variant="tertiary" icon={Network} to={`/projects/${projectId}/levels/map`}>
              {t.processMap.title}
            </Button>
          )}
          <Button size="sm" variant="secondary" icon={Plus} onClick={() => setAdding(true)}>
            {t.processes.add}
          </Button>
        </div>
      }
    >
      {processes.isError && (
        <div className="p-6">
          <Alert tone="error" title={t.common.loadFailed}>{errorMessage(processes.error)}</Alert>
        </div>
      )}
      {processes.isPending && <div className="m-6 h-16 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
      {processes.data?.length === 0 && (
        <div className="flex items-start gap-4 p-6">
          <Icon icon={Workflow} className="mt-1 shrink-0 text-brand" />
          <div>
            <p className="text-body font-semibold text-heading">{t.processes.emptyTitle}</p>
            <p className="mt-1 max-w-[560px] text-small text-ink-2">{t.processes.emptyBody}</p>
          </div>
        </div>
      )}
      {processes.data && processes.data.length > 0 && (
        <div>
          {byLevel(processes.data)
            .filter((group) => group.level !== null || group.processes.length > 0)
            .map((group) => (
              <section key={group.level ?? "none"} aria-labelledby={`level-${group.level ?? "none"}-title`} className="border-b border-line last:border-b-0">
                <header className="flex items-center justify-between gap-3 bg-gray-25 px-6 py-2">
                  <h4 id={`level-${group.level ?? "none"}-title`} className="text-label text-ink-2">
                    {group.level === null ? t.processes.noLevel : t.levels.badge(group.level, t.levels.name[group.level] ?? "")}
                    {" "}
                    <span className="ml-1 font-normal text-ink-3">{t.levels.count(group.processes.length)}</span>
                  </h4>
                  <Link to={levelPath(projectId, group.level)} className="rounded-control text-small font-semibold text-link hover:underline">
                    {group.level === null ? t.processes.noLevel : t.processes.openLevel(group.level)}
                  </Link>
                </header>
                {group.processes.length > 0 && (
                  <ul>
                    {group.processes.map((process) => (
                      <li key={process.id} className="border-t border-line first:border-t-0">
                        <Link
                          to={`/processes/${process.id}`}
                          className="flex flex-col gap-1 px-6 py-4 hover:bg-gray-25 sm:flex-row sm:items-center sm:gap-6"
                        >
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-body font-semibold text-link">{process.name}</span>
                            {process.source_path && (
                              <span className="block truncate font-mono text-code text-ink-3">{process.source_path}</span>
                            )}
                          </span>
                          <Status tone={process.draft ? "warning" : "neutral"}>
                            {process.draft ? t.processes.draft : t.processes.noDraft}
                          </Status>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
        </div>
      )}
      {adding && <AddProcessDialog projectId={projectId} onClose={() => setAdding(false)} />}
    </Card>
  );
}
