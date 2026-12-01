import { useLocation, useNavigate } from "react-router";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { t } from "@/messages/en";
import type { ProcessImportFailure } from "./registerProcesses";

/** Router state the new project form hands to the project page. */
export interface ProcessImportState {
  processFailures: ProcessImportFailure[];
}

/** Processes the new project form could not add, shown once on the project page. */
export function ProcessImportNotice() {
  const location = useLocation();
  const navigate = useNavigate();
  const failures = failuresIn(location.state);
  if (failures.length === 0) return null;

  // Replacing the entry drops the state, so the notice does not come back on reload.
  const dismiss = () => navigate(location.pathname, { replace: true, state: null });
  return (
    <Alert
      tone="warning"
      title={t.processImport.failedTitle(failures.length)}
      action={
        <Button size="sm" variant="secondary" onClick={dismiss}>
          {t.processImport.dismiss}
        </Button>
      }
    >
      <p>{t.processImport.failedBody}</p>
      <ul className="mt-2 flex flex-col gap-2">
        {failures.map((failure) => (
          <li key={failure.where}>
            <span className="font-semibold">{failure.label}</span>
            <span className="block break-all font-mono text-code text-ink-3">{failure.where}</span>
            <span className="block text-small">{failure.message}</span>
          </li>
        ))}
      </ul>
    </Alert>
  );
}

function failuresIn(state: unknown): ProcessImportFailure[] {
  if (typeof state !== "object" || state === null || !("processFailures" in state)) return [];
  const list = (state as { processFailures: unknown }).processFailures;
  return Array.isArray(list) ? list.filter(isFailure) : [];
}

function isFailure(value: unknown): value is ProcessImportFailure {
  if (typeof value !== "object" || value === null) return false;
  const entry = value as Record<string, unknown>;
  return typeof entry.label === "string" && typeof entry.where === "string" && typeof entry.message === "string";
}
