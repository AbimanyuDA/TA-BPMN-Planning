import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Input } from "@/components/ui/Input";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { useUpdateProject } from "@/lib/api/queries";
import type { Project } from "@/lib/api/types";
import { t } from "@/messages/en";

export function RenameProjectDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const update = useUpdateProject(project.id);
  const [name, setName] = useState(project.name);
  const formId = "rename-project-form";

  function submit(event: FormEvent) {
    event.preventDefault();
    update.mutate({ name: name.trim() }, { onSuccess: onClose });
  }

  const error =
    update.error instanceof ApiError
      ? (update.error.fieldErrors().name ?? update.error.message)
      : update.error && errorMessage(update.error);

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.project.rename}
      closeLabel={t.common.cancel}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button type="submit" form={formId} disabled={update.isPending}>
            {t.common.save}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={submit}>
        <Field id="rename-name" label={t.project.nameLabel} errorText={error || undefined} required>
          {(describedBy) => (
            <Input
              id="rename-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={80}
              required
              data-autofocus
              invalid={Boolean(error)}
              aria-describedby={describedBy}
            />
          )}
        </Field>
      </form>
    </Dialog>
  );
}
