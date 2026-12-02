import { cn } from "@/lib/cn";
import { formatRatio, MODE_LABEL } from "./stackText";

interface CompareBarsProps {
  full: number | null;
  generic: number | null;
  /** Shown above the bars; leave out inside a table cell. */
  label?: string;
  className?: string;
}

function Bar({ value, tone }: { value: number | null; tone: "full" | "generic" }) {
  const width = `${Math.max(0, Math.min(1, value ?? 0)) * 100}%`;
  return (
    <div className="grid grid-cols-[64px_minmax(0,1fr)_40px] items-center gap-2 text-small">
      <span className={tone === "full" ? "font-semibold text-heading" : "text-ink-2"}>{MODE_LABEL[tone]}</span>
      <span className="h-2.5 overflow-hidden rounded-pill bg-gray-50">
        <span className={cn("block h-full rounded-pill", tone === "full" ? "bg-brand" : "bg-line-strong")} style={{ width }} />
      </span>
      <span className={cn("text-right tabular-nums", tone === "full" ? "font-semibold text-ink" : "text-ink-2")}>{formatRatio(value)}</span>
    </div>
  );
}

/** The full method against the ablation as two bars on one 0–1 scale. */
export function CompareBars({ full, generic, label, className }: CompareBarsProps) {
  return (
    <div
      className={cn("flex flex-col gap-1.5", className)}
      role="img"
      aria-label={`${label ? `${label}: ` : ""}${MODE_LABEL.full} ${formatRatio(full)}, ${MODE_LABEL.generic} ${formatRatio(generic)}`}
    >
      {label && <span className="text-label text-ink-2">{label}</span>}
      <Bar value={full} tone="full" />
      <Bar value={generic} tone="generic" />
    </div>
  );
}
