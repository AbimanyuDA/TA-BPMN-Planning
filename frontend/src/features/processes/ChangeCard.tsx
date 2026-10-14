import { ChevronDown, Crosshair } from "lucide-react";
import { useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import type { Change, ChecklistLayer } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";

const LAYER_ORDER: ChecklistLayer[] = ["ui", "style", "api", "usecase", "db", "state", "test"];

interface ChangeCardProps {
  change: Change;
  parts: Change[];
  onShow?: (elementId: string) => void;
}

export function ChangeCard({ change, parts, onShow }: ChangeCardProps) {
  const [open, setOpen] = useState(false);
  const bodyId = useId();
  const target = change.new_key && !change.new_key.startsWith("tau:") ? change.new_key : null;
  const checklist = [...change.checklist].sort(
    (a, b) => LAYER_ORDER.indexOf(a.layer) - LAYER_ORDER.indexOf(b.layer),
  );

  return (
    <li className={cn("rounded-card border bg-white", change.needs_human ? "border-error-border" : "border-line")}>
      <div className="flex items-start gap-2 p-3">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-controls={bodyId}
          className="flex min-w-0 flex-1 items-start gap-2 rounded-control text-left"
        >
          <Icon
            icon={ChevronDown}
            size={18}
            className={cn("mt-0.5 shrink-0 text-ink-3 transition-transform", open && "rotate-180")}
          />
          <span className="min-w-0">
            <span className="flex flex-wrap items-center gap-1.5">
              <Tag tone={change.category === "composite" ? "info" : "neutral"}>
                {t.changeTypes[change.type] ?? change.type}
              </Tag>
              {change.needs_human && <Tag tone="error">{t.changes.needsDecision}</Tag>}
            </span>
            <span className="mt-1.5 block text-small text-ink">{change.summary}</span>
          </span>
        </button>
        {target && onShow && (
          <button
            type="button"
            onClick={() => onShow(target)}
            aria-label={t.changes.showOnDiagram}
            title={t.changes.showOnDiagram}
            className="inline-flex size-8 shrink-0 items-center justify-center rounded-pill text-ink-2 hover:bg-gray-50 hover:text-link"
          >
            <Icon icon={Crosshair} size={18} />
          </button>
        )}
      </div>
      {open && (
        <div id={bodyId} className="border-t border-line px-3 pt-3 pb-4">
          {checklist.length > 0 && (
            <>
              <p className="text-label text-ink-2">{t.changes.checklist}</p>
              <ul className="mt-2 flex flex-col gap-2">
                {checklist.map((item) => (
                  <li key={item.id} className="grid grid-cols-[72px_1fr] gap-2 text-small">
                    <span className="font-semibold text-ink-2">{t.layers[item.layer]}</span>
                    <span className="text-ink">{item.text}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {parts.length > 0 && (
            <>
              <p className="mt-4 text-label text-ink-2">{t.changes.explains}</p>
              <ul className="mt-2 flex flex-col gap-1">
                {parts.map((part) => (
                  <li key={part.id} className="text-small text-ink-2">
                    {part.summary}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </li>
  );
}
