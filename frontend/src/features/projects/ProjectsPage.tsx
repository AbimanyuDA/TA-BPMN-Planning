import { Plus } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useProjects } from "@/lib/api/queries";
import { errorMessage } from "@/lib/api/errors";
import { t } from "@/messages/en";
import { ProjectsEmptyState } from "./ProjectsEmptyState";
import { ProjectsTable, ProjectsTableSkeleton } from "./ProjectsTable";

export function ProjectsPage() {
  const projects = useProjects();
  const count = projects.data?.length;

  return (
    <>
      <PageHeader
        crumbs={[{ label: t.nav.workspace }, { label: t.projects.title }]}
        title={t.projects.title}
        description={count ? t.projects.count(count) : undefined}
        actions={
          count ? (
            <Button to="/projects/new" variant="secondary" icon={Plus}>
              {t.nav.newProject}
            </Button>
          ) : undefined
        }
      />
      {projects.isPending && <ProjectsTableSkeleton />}
      {projects.isError && (
        <Alert
          tone="error"
          title={t.common.loadFailed}
          action={
            <Button variant="secondary" size="sm" onClick={() => projects.refetch()}>
              {t.common.retry}
            </Button>
          }
        >
          {errorMessage(projects.error)}
        </Alert>
      )}
      {projects.data?.length === 0 && <ProjectsEmptyState />}
      {projects.data && projects.data.length > 0 && <ProjectsTable projects={projects.data} />}
    </>
  );
}
