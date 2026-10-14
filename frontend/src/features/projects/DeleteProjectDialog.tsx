import { useNavigate } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { errorMessage } from "@/lib/api/errors";
import { useDeleteProject } from "@/lib/api/queries";
import type { Project } from "@/lib/api/types";
import { t } from "@/messages/en";

export function DeleteProjectDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const navigate = useNavigate();
  const remove = useDeleteProject();

  function confirm() {
    remove.mutate(project.id, { onSuccess: () => navigate("/", { replace: true }) });
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.project.deleteTitle}
      closeLabel={t.common.cancel}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button variant="danger" onClick={confirm} disabled={remove.isPending}>
            {remove.isPending ? t.project.deleting : t.project.delete}
          </Button>
        </>
      }
    >
      <p className="text-body text-ink">{t.project.deleteBody(project.name, project.root_path)}</p>
      {remove.isError && <Alert tone="error" title={errorMessage(remove.error)} className="mt-4" />}
    </Dialog>
  );
}
