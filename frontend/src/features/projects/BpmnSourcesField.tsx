import { FileSearch, FileUp } from "lucide-react";
import { useId, type ChangeEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import { errorMessage } from "@/lib/api/errors";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import type { BpmnChoice } from "./bpmnChoices";
import type { BpmnSources } from "./useBpmnSources";

const text = t.newProject.bpmn;

/** The new project form's list of BPMN processes: what the folder holds, and uploads. */
export function BpmnSourcesField({ sources, disabled }: { sources: BpmnSources; disabled?: boolean }) {
  const titleId = useId();
  const { folder, scan, found, uploaded } = sources;
  const total = found.length + uploaded.length;
  const nothingFound = folder !== "" && scan.files !== undefined && found.length === 0;
  const unusable = (scan.files ?? []).filter((file) => file.error);

  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={titleId} className="text-h4 text-heading">
          {text.title}
        </h2>
        {total > 0 && <span className="text-small text-ink-3">{text.selected(sources.selected.length, total)}</span>}
      </div>
      <p className="max-w-[600px] text-small text-ink-2">{text.helper}</p>

      {folder === "" && !scan.isPending && <p className="text-small text-ink-3">{text.pickFolder}</p>}
      {scan.isPending && (
        <p className="flex items-center gap-2 text-small text-ink-3" aria-live="polite">
          <Icon icon={FileSearch} size={18} className="animate-pulse" />
          {text.scanning}
        </p>
      )}
      {scan.error != null && <Alert tone="warning" title={text.scanFailed}>{errorMessage(scan.error)}</Alert>}

      {found.length > 0 && <ChoiceGroup title={text.foundGroup} choices={found} sources={sources} disabled={disabled} />}
      {unusable.length > 0 && (
        <ul className="flex flex-col gap-2">
          {unusable.map((file) => (
            <li key={file.path} className="rounded-card border border-dashed border-line p-3 text-small text-ink-3">
              <span className="break-all font-mono">{file.path}</span> · {text.unreadable}: {file.error}
            </li>
          ))}
        </ul>
      )}

      {nothingFound && (
        <div className="rounded-card border border-dashed border-line-strong bg-gray-25 p-5">
          <p className="text-body font-semibold text-ink">{text.noneTitle}</p>
          <p className="mt-1 max-w-[560px] text-small text-ink-2">{text.noneBody}</p>
          <UploadControl prominent label={text.upload} onFiles={sources.upload} disabled={disabled} className="mt-4" />
        </div>
      )}

      {uploaded.length > 0 && (
        <ChoiceGroup title={text.uploadedGroup} choices={uploaded} sources={sources} disabled={disabled} />
      )}
      {sources.uploadErrors.map((message) => (
        <p key={message} className="text-small text-error">
          {message}
        </p>
      ))}

      {!nothingFound && (
        <UploadControl
          label={total > 0 ? text.uploadMore : text.upload}
          onFiles={sources.upload}
          disabled={disabled}
          className="self-start"
        />
      )}
    </section>
  );
}

interface ChoiceGroupProps {
  title: string;
  choices: readonly BpmnChoice[];
  sources: BpmnSources;
  disabled?: boolean;
}

function ChoiceGroup({ title, choices, sources, disabled }: ChoiceGroupProps) {
  return (
    // min-w-0: a fieldset is as wide as its content by default, which pushed long paths out of the card.
    <fieldset disabled={disabled} className="flex min-w-0 flex-col gap-2">
      <legend className="mb-2 text-label text-ink-2">{title}</legend>
      <ul className="flex flex-col gap-2">
        {choices.map((choice) => (
          <ChoiceRow
            key={choice.key}
            choice={choice}
            checked={sources.isChecked(choice.key)}
            onToggle={() => sources.toggle(choice.key)}
          />
        ))}
      </ul>
    </fieldset>
  );
}

function ChoiceRow({ choice, checked, onToggle }: { choice: BpmnChoice; checked: boolean; onToggle: () => void }) {
  const id = useId();
  return (
    <li>
      <label
        htmlFor={id}
        className={cn(
          "flex cursor-pointer items-start gap-3 rounded-card border p-3 transition-colors hover:bg-gray-25",
          checked ? "border-brand-line bg-info-bg" : "border-line bg-white",
        )}
      >
        <input
          id={id}
          type="checkbox"
          checked={checked}
          onChange={onToggle}
          aria-labelledby={`${id}-name`}
          aria-describedby={`${id}-where`}
          className="mt-1 size-4 shrink-0 accent-[var(--color-brand)]"
        />
        <span className="min-w-0 flex-1">
          <span id={`${id}-name`} className="block text-body font-semibold text-ink">
            {choice.label}
          </span>
          <span id={`${id}-where`} className="block truncate font-mono text-code text-ink-3">
            {choice.where}
          </span>
        </span>
        {choice.level !== null && (
          <Tag tone="info" className="shrink-0">
            {text.level(choice.level)}
          </Tag>
        )}
      </label>
    </li>
  );
}

interface UploadControlProps {
  label: string;
  onFiles: (files: readonly File[]) => Promise<void>;
  prominent?: boolean;
  disabled?: boolean;
  className?: string;
}

function UploadControl({ label, onFiles, prominent, disabled, className }: UploadControlProps) {
  function pick(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    // Cleared so picking the same file again, after fixing it, still fires a change.
    event.target.value = "";
    if (files.length > 0) void onFiles(files);
  }

  return (
    <label
      className={cn(
        "inline-flex cursor-pointer items-center gap-2 rounded-pill font-semibold transition-colors",
        "focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-link",
        prominent
          ? "h-10 bg-button px-5 text-body text-white hover:bg-button-hover active:bg-brand-deep"
          : "text-small text-link hover:text-link-hover hover:underline",
        disabled && "pointer-events-none opacity-40",
        className,
      )}
    >
      <Icon icon={FileUp} size={18} />
      {label}
      <input type="file" accept=".bpmn,.xml" multiple disabled={disabled} onChange={pick} className="sr-only" />
    </label>
  );
}
