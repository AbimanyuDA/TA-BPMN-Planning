import type { Plan } from "@/lib/api/types";
import { t } from "@/messages/en";
import { changeMap } from "./changeMap";

/** One BPMN change per row, its steps per layer, so a reader can follow one task through the code. */
export function ChangeMapTable({ plan }: { plan: Plan }) {
  const { columns, rows } = changeMap(plan);
  if (rows.length === 0) return null;
  return (
    <section aria-labelledby="change-map-title" className="rounded-card border border-line bg-white p-5">
      <h2 id="change-map-title" className="text-h4 text-heading">
        {t.changeMap.title}
      </h2>
      <p className="mt-1 text-small text-ink-2">{t.changeMap.body}</p>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[560px] text-left text-small">
          <thead>
            <tr className="border-b border-line text-label text-ink-2">
              <th scope="col" className="py-2 pr-4 font-semibold">
                {t.changeMap.change}
              </th>
              {columns.map((column) => (
                <th key={column} scope="col" className="py-2 pr-4 font-semibold last:pr-0">
                  {t.services.name[column]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.change.id} className="border-b border-line align-top last:border-b-0">
                <th scope="row" className="py-2 pr-4 font-normal text-ink">
                  {row.name}
                  <span className="block font-mono text-code text-ink-3">{row.change.type}</span>
                </th>
                {row.steps.map((ids, index) => (
                  <td key={columns[index]} className="py-2 pr-4 last:pr-0">
                    {ids.length === 0 ? (
                      <span className="text-ink-3" aria-label={t.changeMap.none}>
                        –
                      </span>
                    ) : (
                      <span className="flex flex-wrap gap-x-2 gap-y-1">
                        {ids.map((id) => (
                          <a key={id} href={`#step-${id}`} className="font-mono text-code font-semibold text-link hover:underline">
                            {id}
                          </a>
                        ))}
                      </span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
