import { useState, type FormEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Input } from "@/components/ui/Input";
import { errorMessage } from "@/lib/api/errors";
import { useMarkNotApplicable } from "@/lib/api/mappingQueries";
import type { MappedActivity, MappedLayer } from "@/lib/api/types";
import { t } from "@/messages/en";

interface NotApplicableDialogProps {
  processId: string;
  task: MappedActivity;
  layer: MappedLayer;
  onClose: () => void;
}

/** A layer is marked not applicable with a reason, so the decision can be reviewed later. */
export function NotApplicableDialog({ processId, task, layer, onClose }: NotApplicableDialogProps) {
  const [reason, setReason] = useState("");
  const mark = useMarkNotApplicable(processId);
  const formId = "not-applicable-form";

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reason.trim()) return;
    mark.mutate({ activity_id: task.id, layer, reason: reason.trim() }, { onSuccess: onClose });
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.mapping.notApplicableTitle(task.name, t.layers[layer])}
      closeLabel={t.common.cancel}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button type="submit" form={formId} disabled={!reason.trim() || mark.isPending}>
            {t.mapping.notApplicableSave}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={submit}>
        <Field id="not-applicable-reason" label={t.mapping.notApplicableReason} required>
          {(describedBy) => (
            <Input
              id="not-applicable-reason"
              data-autofocus
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder={t.mapping.notApplicablePlaceholder}
              aria-describedby={describedBy}
              maxLength={1000}
              required
            />
          )}
        </Field>
      </form>
      {mark.isError && <Alert tone="error" title={errorMessage(mark.error)} className="mt-4" />}
    </Dialog>
  );
}
