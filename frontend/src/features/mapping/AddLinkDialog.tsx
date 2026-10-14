import { useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field } from "@/components/ui/Field";
import { Input } from "@/components/ui/Input";
import { Tag } from "@/components/ui/Tag";
import { useDebounced } from "@/hooks/useDebounced";
import { errorMessage } from "@/lib/api/errors";
import { useAddLink, useTargetSearch } from "@/lib/api/mappingQueries";
import type { MappedActivity, MappedLayer, TargetOption } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";

interface AddLinkDialogProps {
  processId: string;
  projectId: string;
  task: MappedActivity;
  layer: MappedLayer;
  onClose: () => void;
}

/** Search the current code index and link one result to the task, as a confirmed link. */
export function AddLinkDialog({ processId, projectId, task, layer, onClose }: AddLinkDialogProps) {
  const [query, setQuery] = useState("");
  const [anyLayer, setAnyLayer] = useState(false);
  const [picked, setPicked] = useState<TargetOption | null>(null);
  const [reason, setReason] = useState("");
  const debounced = useDebounced(query.trim(), 250);
  const search = useTargetSearch(projectId, debounced, anyLayer ? null : layer);
  const add = useAddLink(processId);
  const options = search.data?.items ?? [];
  const pickedKey = picked ? `${picked.target.kind}:${picked.target.ref}` : null;

  function submit() {
    if (!picked) return;
    add.mutate(
      { activity_id: task.id, layer, target: picked.target, reason: reason.trim() || undefined },
      { onSuccess: onClose },
    );
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.mapping.linkTitle(task.name, t.layers[layer])}
      closeLabel={t.common.cancel}
      className="max-w-[640px]"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button onClick={submit} disabled={!picked || add.isPending}>
            {t.mapping.linkAdd}
          </Button>
        </>
      }
    >
      <Field id="link-search" label={t.mapping.linkSearch}>
        {(describedBy) => (
          <Input
            id="link-search"
            data-autofocus
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t.mapping.linkPlaceholder}
            aria-describedby={describedBy}
            maxLength={200}
            autoComplete="off"
          />
        )}
      </Field>
      <label className="mt-3 flex items-center gap-2 text-small text-ink-2">
        <input type="checkbox" checked={anyLayer} onChange={(event) => setAnyLayer(event.target.checked)} />
        {t.mapping.otherLayers}
      </label>

      {search.isError && <Alert tone="error" title={errorMessage(search.error)} className="mt-4" />}
      {debounced && search.isSuccess && options.length === 0 && (
        <p className="mt-4 text-small text-ink-2">{t.mapping.linkNone(debounced)}</p>
      )}
      {options.length > 0 && (
        <fieldset className={cn("mt-4 max-h-72 overflow-y-auto rounded-card border border-line", search.isPlaceholderData && "opacity-60")}>
          <legend className="sr-only">{t.mapping.linkSearch}</legend>
          {options.map((option) => {
            const key = `${option.target.kind}:${option.target.ref}`;
            return (
              <label
                key={key}
                className={cn(
                  "flex cursor-pointer items-start gap-3 border-b border-line px-3 py-2.5 last:border-b-0 hover:bg-gray-25",
                  key === pickedKey && "bg-selected hover:bg-selected",
                )}
              >
                <input
                  type="radio"
                  name="link-target"
                  className="mt-1"
                  checked={key === pickedKey}
                  onChange={() => setPicked(option)}
                />
                <span className="min-w-0">
                  <span className="flex items-center gap-2">
                    <Tag>{t.mapping.targetKinds[option.target.kind]}</Tag>
                    <span className="break-all font-mono text-code text-ink">
                      {option.target.kind === "symbol" ? option.target.ref.split("::").pop() : option.target.ref}
                    </span>
                  </span>
                  <span className="mt-0.5 block break-all font-mono text-small text-ink-3">
                    {option.location.path}:{option.location.start_line}
                    {option.layer && ` · ${t.layers[option.layer as MappedLayer] ?? option.layer}`}
                  </span>
                </span>
              </label>
            );
          })}
        </fieldset>
      )}

      {picked && (
        <Field id="link-reason" label={t.mapping.linkReason} className="mt-4">
          {(describedBy) => (
            <Input
              id="link-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              aria-describedby={describedBy}
              maxLength={1000}
            />
          )}
        </Field>
      )}
      {add.isError && <Alert tone="error" title={errorMessage(add.error)} className="mt-4" />}
    </Dialog>
  );
}
