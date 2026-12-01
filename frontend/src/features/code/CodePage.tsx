import { useParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { useProject } from "@/lib/api/queries";
import { t } from "@/messages/en";
import { CodeExplorer } from "./CodeExplorer";

/** The project's code as it runs today, folder by folder, from the index. */
export function CodePage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: project.data?.name ?? "…", to: `/projects/${projectId}` },
          { label: t.code.title },
        ]}
        title={t.code.pageTitle}
      />
      <p className="mb-5 max-w-[760px] text-body text-ink-2">{t.code.pageBody}</p>
      <CodeExplorer projectId={projectId} />
    </>
  );
}
