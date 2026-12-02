import { cn } from "@/lib/cn";
import { tauText } from "./tauText";

/** The three parts of the method, with the one the page shows picked out. */
export function TauStages({ current, className }: { current: 0 | 1 | 2; className?: string }) {
  return (
    <ol className={cn("grid gap-1.5 text-small", className)} aria-label="Method">
      {tauText.stages.map((stage, index) => (
        <li key={stage} className={cn("flex items-center gap-2", index === current ? "font-semibold text-tau" : "text-ink-3")} aria-current={index === current ? "step" : undefined}>
          <span
            className={cn(
              "inline-flex size-5 shrink-0 items-center justify-center rounded-pill border text-[11px] tabular-nums",
              index === current ? "border-tau bg-tau text-white" : "border-line-strong bg-white",
            )}
            aria-hidden
          >
            {index + 1}
          </span>
          {stage}
        </li>
      ))}
    </ol>
  );
}
