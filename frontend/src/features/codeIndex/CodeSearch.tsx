import { Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Tag } from "@/components/ui/Tag";
import { cn } from "@/lib/cn";
import { errorMessage } from "@/lib/api/errors";
import { useCodeSearch, useIndexStatus } from "@/lib/api/queries";
import { LAYERS, type Layer, type SearchHit } from "@/lib/api/types";
import { t } from "@/messages/en";

const SNIPPET_LINES = 12;

export function CodeSearch({ projectId }: { projectId: string }) {
  const snapshotId = useIndexStatus(projectId).data?.snapshot?.id ?? null;
  const indexed = snapshotId !== null;
  const [draft, setDraft] = useState("");
  const [layer, setLayer] = useState<Layer | "">("");
  const [submitted, setSubmitted] = useState({ query: "", layer: null as Layer | null });
  const search = useCodeSearch(projectId, snapshotId, submitted.query, submitted.layer);
  const hintId = "code-search-needs-index";
  const resultCount = search.data && submitted.query ? search.data.hits.length : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted({ query: draft.trim(), layer: layer || null });
  }

  return (
    <Card title={t.codeSearch.title} className="max-w-[880px]">
      <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <label className="flex min-w-0 flex-1 flex-col gap-1.5">
          <span className="text-small font-semibold text-ink">{t.codeSearch.label}</span>
          <Input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={t.codeSearch.placeholder}
            disabled={!indexed}
            aria-describedby={indexed ? undefined : hintId}
            maxLength={500}
          />
        </label>
        <label className="flex flex-col gap-1.5 sm:w-44">
          <span className="text-small font-semibold text-ink">{t.codeSearch.layer}</span>
          <Select
            value={layer}
            onChange={(event) => setLayer(event.target.value as Layer | "")}
            disabled={!indexed}
            aria-describedby={indexed ? undefined : hintId}
          >
            <option value="">{t.codeSearch.allLayers}</option>
            {LAYERS.map((value) => (
              <option key={value} value={value}>
                {t.layers[value]}
              </option>
            ))}
          </Select>
        </label>
        <Button type="submit" icon={Search} disabled={!indexed || !draft.trim()}>
          {t.codeSearch.submit}
        </Button>
      </form>

      {!indexed && (
        <p id={hintId} className="mt-4 text-small text-ink-3">
          {t.codeSearch.needsIndex}
        </p>
      )}
      <p aria-live="polite" className="sr-only">
        {resultCount === null || search.isFetching ? "" : t.codeSearch.found(resultCount)}
      </p>
      {search.isError && <Alert tone="error" title={errorMessage(search.error)} className="mt-4" />}
      {search.data?.warnings.map((warning) => (
        <Alert key={warning} tone="warning" title={warning} className="mt-4" />
      ))}
      {search.data && submitted.query && search.data.hits.length === 0 && (
        <p className="mt-4 text-small text-ink-2">{t.codeSearch.none(submitted.query)}</p>
      )}
      {search.data && search.data.hits.length > 0 && (
        <ol
          aria-label="Search results"
          aria-busy={search.isFetching}
          className={cn("mt-5 flex flex-col gap-3 transition-opacity", search.isPlaceholderData && "opacity-50")}
        >
          {search.data.hits.map((hit) => (
            <Result key={hit.chunk_id} hit={hit} />
          ))}
        </ol>
      )}
    </Card>
  );
}

function Result({ hit }: { hit: SearchHit }) {
  const lines = hit.snippet.split("\n");
  const sources = [
    hit.fulltext_rank && t.codeSearch.textRank(hit.fulltext_rank),
    hit.vector_rank && t.codeSearch.meaningRank(hit.vector_rank),
  ].filter(Boolean);
  return (
    <li className="overflow-hidden rounded-card border border-line">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-gray-25 px-4 py-2">
        <span className="min-w-0 truncate font-mono text-code text-link" title={hit.path}>
          {hit.path}
        </span>
        <span className="text-small font-semibold text-ink">{hit.symbol}</span>
        <Tag>{t.layers[hit.layer] ?? hit.layer}</Tag>
        <span className="ml-auto text-small text-ink-3">
          {t.codeSearch.lines(hit.start_line, hit.end_line)} · {sources.join(" · ")}
        </span>
      </div>
      <pre className="max-h-64 overflow-auto bg-white px-4 py-3 font-mono text-code text-ink">
        <code>{lines.slice(0, SNIPPET_LINES).join("\n")}{lines.length > SNIPPET_LINES ? "\n…" : ""}</code>
      </pre>
    </li>
  );
}
