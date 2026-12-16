import { Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { useProject } from "@/lib/api/queries";
import type { Project } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { CodeIndexCard } from "@/features/codeIndex/CodeIndexCard";
import { EvaluationsCard } from "@/features/evaluation/EvaluationsCard";
import { GraphCompareCard } from "@/features/evaluation/graph/GraphCompareCard";
import { StackEvalCard } from "@/features/evaluation/stack/StackEvalCard";
import { CodeSearch } from "@/features/codeIndex/CodeSearch";
import { ProcessesCard } from "@/features/processes/ProcessesCard";
import { ProjectPlansCard } from "@/features/plans/ProjectPlansCard";
import { t } from "@/messages/en";
import { DeleteProjectDialog } from "./DeleteProjectDialog";
import { ProcessImportNotice } from "./ProcessImportNotice";
import { RenameProjectDialog } from "./RenameProjectDialog";

type OpenDialog = "rename" | "delete" | null;

export function ProjectPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const [dialog, setDialog] = useState<OpenDialog>(null);

  if (project.isPending) {
    return <div className="h-64 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />;
  }
  if (project.isError) {
    const missing = project.error instanceof ApiError && project.error.status === 404;
    return (
      <Alert
        tone={missing ? "warning" : "error"}
        title={missing ? t.project.notFoundTitle : t.common.loadFailed}
        action={
          <Button size="sm" variant="secondary" to="/">
            {t.project.backToList}
          </Button>
        }
      >
        {missing ? t.project.notFoundBody : errorMessage(project.error)}
      </Alert>
    );
  }

  const data = project.data;
  return (
    <>
      <PageHeader
        back={{ label: t.nav.allProjects, to: "/" }}
        context={t.nav.project}
        title={data.name}
        actions={
          <>
            <Button variant="secondary" icon={Pencil} onClick={() => setDialog("rename")}>
              {t.project.rename}
            </Button>
            <Button variant="secondary" icon={Trash2} onClick={() => setDialog("delete")} className="text-error">
              {t.project.delete}
            </Button>
          </>
        }
      />
      <div className="flex flex-col gap-6">
        <ProcessImportNotice />
        <ProcessesCard projectId={data.id} />
        <ProjectPlansCard projectId={data.id} />
        <StackEvalCard projectId={data.id} />
        <GraphCompareCard projectId={data.id} />
        <EvaluationsCard projectId={data.id} rootPath={data.root_path} />
        <CodeIndexCard projectId={data.id} />
        <CodeSearch projectId={data.id} />
        <ProjectDetails project={data} />
      </div>
      {dialog === "rename" && <RenameProjectDialog project={data} onClose={() => setDialog(null)} />}
      {dialog === "delete" && <DeleteProjectDialog project={data} onClose={() => setDialog(null)} />}
    </>
  );
}

function ProjectDetails({ project }: { project: Project }) {
  return (
    <Card title={t.project.folder} className="max-w-[880px]">
      <p className="break-all font-mono text-code text-ink">{project.root_path}</p>
      <dl className="mt-6 grid gap-x-8 gap-y-4 border-t border-line pt-6 sm:grid-cols-2">
        <div>
          <dt className="text-label text-ink-2">{t.project.created}</dt>
          <dd className="mt-1 text-body">{formatDateTime(project.created_at)}</dd>
        </div>
        <div>
          <dt className="text-label text-ink-2">{t.project.updated}</dt>
          <dd className="mt-1 text-body">{formatDateTime(project.updated_at)}</dd>
        </div>
        <div className="sm:col-span-2">
          <dt className="text-label text-ink-2">{t.project.layerRules}</dt>
          <dd className="mt-1">
            {project.layer_rules.length === 0 ? (
              <span className="text-body text-ink-2">{t.project.noRules}</span>
            ) : (
              <ul className="flex flex-col gap-1">
                {project.layer_rules.map((rule) => (
                  <li key={`${rule.glob}-${rule.layer}`} className="flex flex-wrap items-center gap-2">
                    <code className="font-mono text-code text-ink">{rule.glob}</code>
                    <span className="text-small text-ink-3">→</span>
                    <span className="text-body">{t.layers[rule.layer]}</span>
                  </li>
                ))}
              </ul>
            )}
          </dd>
        </div>
      </dl>
    </Card>
  );
}
