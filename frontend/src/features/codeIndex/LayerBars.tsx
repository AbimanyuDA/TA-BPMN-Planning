import type { Layer } from "@/lib/api/types";
import { t } from "@/messages/en";

interface LayerBarsProps {
  counts: Partial<Record<Layer, number>>;
}

/**
 * Files per layer as a horizontal bar list. One series, so one hue (the brand) and no legend; the
 * label and the count are written out, so the chart reads without colour and doubles as a table.
 */
export function LayerBars({ counts }: LayerBarsProps) {
  const rows = (Object.entries(counts) as [Layer, number][]).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...rows.map(([, n]) => n));
  const total = rows.reduce((sum, [, n]) => sum + n, 0);

  return (
    <figure>
      <figcaption className="text-label text-ink-2">{t.codeIndex.byLayer}</figcaption>
      <ul className="mt-3 flex flex-col gap-1.5">
        {rows.map(([layer, count]) => {
          const share = Math.round((count / Math.max(total, 1)) * 100);
          return (
            <li
              key={layer}
              className="group grid grid-cols-[88px_1fr_40px] items-center gap-3"
              title={`${t.layers[layer]}: ${count} ${t.codeIndex.files} (${share}%)`}
            >
              <span className="text-small text-ink-2">{t.layers[layer]}</span>
              <span className="h-3" aria-hidden="true">
                <span
                  className="block h-3 rounded-r-control bg-brand transition-opacity group-hover:opacity-80"
                  style={{ width: `${(count / max) * 100}%` }}
                />
              </span>
              <span className="text-right text-small tabular-nums text-ink">{count}</span>
            </li>
          );
        })}
      </ul>
    </figure>
  );
}
