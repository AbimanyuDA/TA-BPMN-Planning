import type { Scores } from "@/lib/api/evaluation";
import { cn } from "@/lib/cn";
import { evalText, formatPercent, formatScore } from "./text";

const text = evalText.tiles;

interface TileProps {
  label: string;
  value: number;
  hint: string;
  emphasis?: boolean;
}

function Tile({ label, value, hint, emphasis }: TileProps) {
  return (
    <div className={cn("rounded-card border p-5", emphasis ? "border-brand-line bg-info-bg" : "border-line bg-white")}>
      <p className="text-label text-ink-2">{label}</p>
      <p className={cn("mt-2 font-bold leading-none tabular-nums", emphasis ? "text-[2.5rem] text-heading" : "text-[2rem] text-ink")}>
        {formatPercent(value)}
      </p>
      <p className="mt-3 text-small text-ink-2">{hint}</p>
    </div>
  );
}

/** Recall, precision and F1, lenient first; the strict variants are in the hints. */
export function ScoreTiles({ scores }: { scores: Scores }) {
  const lenientPoints = scores.covered + scores.partial / 2;
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
      <Tile
        emphasis
        label={text.recall}
        value={scores.recall_lenient}
        hint={text.recallHint(formatScore(lenientPoints), scores.points, formatPercent(scores.recall_strict))}
      />
      <Tile label={text.precision} value={scores.precision} hint={text.precisionHint(scores.correct_steps, scores.steps)} />
      <Tile label={text.f1} value={scores.f1_lenient} hint={text.f1Hint(formatPercent(scores.f1_strict))} />
    </div>
  );
}

/** What the numbers mean and where they come from, in counts. */
export function ReadingGuide({ scores }: { scores: Scores }) {
  const r = evalText.reading;
  return (
    <details className="group rounded-card border border-line bg-gray-25">
      <summary className="cursor-pointer list-none px-5 py-3 text-body font-semibold text-heading marker:hidden">
        <span className="mr-2 inline-block transition-transform group-open:rotate-90" aria-hidden>
          ›
        </span>
        {r.title}
      </summary>
      <ul className="flex list-disc flex-col gap-1.5 border-t border-line py-4 pl-10 pr-5 text-small text-ink-2">
        <li>{r.recall}</li>
        <li>{r.precision}</li>
        <li>{r.f1}</li>
        <li>{r.counts(scores.covered, scores.partial, scores.missed, scores.false_positives)}</li>
        <li>{r.lenient}</li>
        <li>{r.units}</li>
      </ul>
    </details>
  );
}
