import { AlertTriangle, Check, RotateCcw, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import type { LinkStatus, TraceLink } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";

interface LinkItemProps {
  link: TraceLink;
  busy: boolean;
  onStatus: (status: LinkStatus) => void;
  onRemove: () => void;
}

const FRAME: Record<LinkStatus, string> = {
  suggested: "border-info-border bg-info-bg",
  confirmed: "border-line bg-white",
  rejected: "border-line bg-gray-25 opacity-75",
};

/** One link from a task to code: what it points at, why it is there, and what to do with it. */
export function LinkItem({ link, busy, onStatus, onRemove }: LinkItemProps) {
  const where = link.location;
  return (
    <div className={cn("rounded-card border p-3", FRAME[link.status], link.stale && "border-warning-border")}>
      <div className="flex min-w-0 items-start gap-2">
        <Tag className="shrink-0">{t.mapping.targetKinds[link.target.kind]}</Tag>
        <p
          className={cn("min-w-0 break-all font-mono text-code text-ink", link.status === "rejected" && "line-through")}
          title={link.target.ref}
        >
          {displayRef(link)}
        </p>
      </div>
      <p className="mt-1.5 text-small text-ink-3">
        {where && (
          <span className="break-all font-mono">
            {where.path}:{where.start_line}
            {where.end_line > where.start_line ? `–${where.end_line}` : ""}
          </span>
        )}
        {where && " · "}
        {t.mapping.sources[link.source]}
        {link.confidence !== null && ` · ${t.mapping.confidence(link.confidence)}`}
      </p>
      {link.reason && <p className="mt-1.5 text-small text-ink-2">{link.reason}</p>}
      {link.stale && (
        <p className="mt-2 flex items-start gap-1.5 text-small text-warning">
          <Icon icon={AlertTriangle} size={16} className="mt-0.5 shrink-0" />
          {t.mapping.stale}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {link.status === "suggested" && (
          <>
            <Button size="sm" icon={Check} onClick={() => onStatus("confirmed")} disabled={busy}>
              {t.mapping.confirm}
            </Button>
            <Button size="sm" variant="secondary" icon={X} onClick={() => onStatus("rejected")} disabled={busy}>
              {t.mapping.reject}
            </Button>
          </>
        )}
        {link.status === "rejected" && (
          <Button size="sm" variant="secondary" icon={RotateCcw} onClick={() => onStatus("suggested")} disabled={busy}>
            {t.mapping.restore}
          </Button>
        )}
        {link.status !== "suggested" && (
          <Button size="sm" variant="tertiary" icon={Trash2} onClick={onRemove} disabled={busy}>
            {t.mapping.remove}
          </Button>
        )}
      </div>
    </div>
  );
}

/** Symbols read better as `name` with the file shown below; other targets are their own name. */
function displayRef(link: TraceLink): string {
  if (link.target.kind !== "symbol") return link.target.ref;
  return link.target.ref.split("::").pop() ?? link.target.ref;
}
