import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { errorMessage } from "@/lib/api/errors";
import {
  useClearNotApplicable,
  useDeleteLink,
  useMarkNotApplicable,
  useUpdateLink,
} from "@/lib/api/mappingQueries";
import type { MappedActivity, MappedLayer } from "@/lib/api/types";
import { t } from "@/messages/en";
import { AddLinkDialog } from "./AddLinkDialog";
import { LayerRow } from "./LayerRow";
import { NotApplicableDialog } from "./NotApplicableDialog";

interface TaskPanelProps {
  processId: string;
  projectId: string;
  task: MappedActivity;
  canSuggest: boolean;
  onSuggest: () => void;
}

type Open = { kind: "link" | "na"; layer: MappedLayer } | null;

/** The selected task: its seven layers, each with its links and decisions. */
export function TaskPanel({ processId, projectId, task, canSuggest, onSuggest }: TaskPanelProps) {
  const [open, setOpen] = useState<Open>(null);
  const update = useUpdateLink(processId);
  const remove = useDeleteLink(processId);
  const mark = useMarkNotApplicable(processId);
  const clear = useClearNotApplicable(processId);
  const busyLink = update.isPending ? (update.variables?.id ?? null) : remove.isPending ? (remove.variables ?? null) : null;
  const busyLayer = mark.isPending ? mark.variables?.layer : clear.isPending ? clear.variables?.layer : null;
  const failed = [update, remove, mark, clear].find((m) => m.isError);

  return (
    <section aria-labelledby="task-heading" className="flex min-h-0 flex-col">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <h2 id="task-heading" className="text-h3 text-heading">
            {task.name}
          </h2>
          <p className="mt-1 text-small text-ink-3">
            <span className="font-mono">{task.id}</span>
            {" · "}
            {task.type}
            {task.lane && ` · ${t.mapping.lane(task.lane)}`}
          </p>
        </div>
        <Button size="sm" variant="secondary" icon={Sparkles} onClick={onSuggest} disabled={!canSuggest}>
          {t.mapping.suggestOne}
        </Button>
      </header>

      {failed?.error && <Alert tone="error" title={errorMessage(failed.error)} className="mx-5 mt-4" />}

      <div className="min-h-0 flex-1 overflow-y-auto px-5">
        {task.layers.map((layer) => (
          <LayerRow
            key={layer.layer}
            mapping={layer}
            busyLink={busyLink}
            busyExemption={busyLayer === layer.layer}
            onLinkStatus={(id, status) => update.mutate({ id, data: { status } })}
            onLinkRemove={(id) => remove.mutate(id)}
            onAddLink={() => setOpen({ kind: "link", layer: layer.layer })}
            onNotApplicable={() => setOpen({ kind: "na", layer: layer.layer })}
            onConfirmExemption={(reason) => mark.mutate({ activity_id: task.id, layer: layer.layer, reason })}
            onClearExemption={() => clear.mutate({ activityId: task.id, layer: layer.layer })}
          />
        ))}
      </div>

      {open?.kind === "link" && (
        <AddLinkDialog
          processId={processId}
          projectId={projectId}
          task={task}
          layer={open.layer}
          onClose={() => setOpen(null)}
        />
      )}
      {open?.kind === "na" && (
        <NotApplicableDialog processId={processId} task={task} layer={open.layer} onClose={() => setOpen(null)} />
      )}
    </section>
  );
}
