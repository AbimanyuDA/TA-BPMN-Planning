import { useState, type FormEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import type { PlanBlocker } from "@/lib/api/types";
import { t } from "@/messages/en";

interface GatewayNotesDialogProps {
  blockers: PlanBlocker[];
  pending: boolean;
  error: string | null;
  onSubmit: (notes: Record<string, string>) => void;
  onClose: () => void;
}

/** Asks how unclear gateways should behave; the notes go to the planner as constraints. */
export function GatewayNotesDialog({ blockers, pending, error, onSubmit, onClose }: GatewayNotesDialogProps) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const complete = blockers.every((b) => notes[b.id]?.trim());
  const formId = "gateway-notes";

  function submit(event: FormEvent) {
    event.preventDefault();
    if (complete) onSubmit(Object.fromEntries(Object.entries(notes).map(([k, v]) => [k, v.trim()])));
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.plans.notesTitle}
      closeLabel={t.common.cancel}
      className="max-w-[600px]"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button type="submit" form={formId} disabled={!complete || pending}>
            {t.plans.notesSubmit}
          </Button>
        </>
      }
    >
      <p className="text-body text-ink-2">{t.plans.notesBody}</p>
      <form id={formId} onSubmit={submit} className="mt-4 flex flex-col gap-4">
        {blockers.map((blocker, index) => (
          <Field key={blocker.id} id={`note-${blocker.id}`} label={t.plans.notesLabel(blocker.id)} helperText={blocker.message} required>
            {(describedBy) => (
              <textarea
                id={`note-${blocker.id}`}
                data-autofocus={index === 0 ? true : undefined}
                rows={3}
                maxLength={2000}
                required
                aria-describedby={describedBy}
                value={notes[blocker.id] ?? ""}
                onChange={(event) => setNotes((current) => ({ ...current, [blocker.id]: event.target.value }))}
                className="w-full rounded-control border border-line-strong bg-white px-3 py-2 text-body text-ink focus-visible:border-link"
              />
            )}
          </Field>
        ))}
      </form>
      {error && <Alert tone="error" title={error} className="mt-4" />}
    </Dialog>
  );
}
