import { ChevronDown, PencilRuler } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { PageHeader } from "@/components/layout/PageHeader";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { SegmentedTabs } from "@/components/ui/SegmentedTabs";
import { Select } from "@/components/ui/Select";
import { Status } from "@/components/ui/Status";
import { errorMessage } from "@/lib/api/errors";
import { useProcessMap, useProcessXml, useProcesses, useProject, useSetProcessLevel } from "@/lib/api/queries";
import type { Process } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { NotFoundPage } from "@/app/NotFoundPage";
import { BpmnCanvas } from "./BpmnCanvas";
import { LEVELS, byLevel, levelPath, parseLevel } from "./levels";
import { ProcessMapView } from "./ProcessMapView";

/** Every process on one decomposition level, side by side for review; or the map of all of them. */
export function LevelPage() {
  const { projectId = "", level: raw } = useParams();
  const isMap = raw === "map";
  const level = parseLevel(raw);
  const navigate = useNavigate();
  const project = useProject(projectId);
  const processes = useProcesses(projectId);
  const [params, setParams] = useSearchParams();
  // The map as the project is being redesigned by default; "today" is every baseline.
  const mapVersion = params.get("map") === "today" ? "baseline" : "draft";
  const map = useProcessMap(projectId, mapVersion);
  if (!isMap && level === undefined) return <NotFoundPage />;

  const groups = byLevel(processes.data ?? []);
  const shown = groups.find((g) => g.level === level)?.processes ?? [];
  const title = isMap ? t.processMap.title : level === null ? t.levels.none : t.levels.badge(level ?? 0, t.levels.name[level ?? 0] ?? "");
  const current = isMap ? "map" : level === null ? "none" : String(level);
  const tabs = [
    { value: "map", label: t.processMap.tab },
    ...LEVELS.map((l) => ({ value: String(l), label: `${t.levels.short(l)} · ${t.levels.name[l]} (${groups[l]?.processes.length ?? 0})` })),
    ...(groups[4]?.processes.length ? [{ value: "none", label: `${t.levels.none} (${groups[4].processes.length})` }] : []),
  ];

  return (
    <>
      <PageHeader
        crumbs={[
          { label: t.projects.title, to: "/" },
          { label: project.data?.name ?? "…", to: `/projects/${projectId}` },
          { label: t.levels.title },
        ]}
        title={title}
      />
      {/* Six tabs do not fit a phone; the row scrolls sideways instead of wrapping. */}
      <div className="-mx-4 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0 [&_[role=tab]]:whitespace-nowrap">
      <SegmentedTabs
        tabs={tabs}
        value={current}
        onChange={(next) => navigate(next === "map" ? `/projects/${projectId}/levels/map` : levelPath(projectId, parseLevel(next) ?? null))}
        label={t.levels.tabsLabel}
        idPrefix="level"
      />
      </div>
      <div role="tabpanel" id={`level-panel-${current}`} aria-labelledby={`level-tab-${current}`} className="mt-5">
        {isMap ? (
          <>
            <p className="mb-3 max-w-[760px] text-body text-ink-2">{t.processMap.about}</p>
            <div role="group" aria-label={t.processMap.versionLabel} className="mb-5 flex flex-wrap items-center gap-2">
              {(["draft", "baseline"] as const).map((version) => (
                <Button
                  key={version}
                  size="sm"
                  variant={mapVersion === version ? "primary" : "tertiary"}
                  aria-pressed={mapVersion === version}
                  onClick={() => setParams(version === "baseline" ? { map: "today" } : {}, { replace: true })}
                >
                  {t.processMap.version[version]}
                </Button>
              ))}
              <span className="text-small text-ink-3">{t.processMap.versionHint[mapVersion]}</span>
            </div>
            {map.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(map.error)}</Alert>}
            {map.isPending && <div className="h-40 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
            {map.data && <ProcessMapView map={map.data} />}
          </>
        ) : (
          <>
            {level !== null && level !== undefined && <p className="mb-5 max-w-[760px] text-body text-ink-2">{t.levels.about[level]}</p>}
            {processes.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(processes.error)}</Alert>}
            {processes.isPending && <div className="h-40 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
            {processes.data && shown.length === 0 && level !== null && level !== undefined && (
              <p className="rounded-card border border-dashed border-line-strong px-5 py-6 text-small text-ink-2">{t.levels.empty(level)}</p>
            )}
            <ul className="flex flex-col gap-4">
              {shown.map((process) => (
                <ProcessPanel key={process.id} process={process} projectId={projectId} />
              ))}
            </ul>
          </>
        )}
      </div>
    </>
  );
}

// Diagrams start closed: the list stays short to scan, and nothing loads until it is asked for.
function ProcessPanel({ process, projectId }: { process: Process; projectId: string }) {
  const [open, setOpen] = useState(false);
  const version = process.draft ? "draft" : "baseline";
  const xml = useProcessXml(process.id, version, open);
  const move = useSetProcessLevel(projectId);

  return (
    <li className="rounded-card border border-line bg-white">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
        <div className="min-w-0 flex-1">
          <Link to={`/processes/${process.id}`} className="block truncate text-body font-semibold text-link hover:underline">
            {process.name}
          </Link>
          {process.source_path && <span className="block truncate font-mono text-code text-ink-3">{process.source_path}</span>}
        </div>
        <Status tone={process.draft ? "warning" : "neutral"}>{process.draft ? t.levels.draftPending : t.processes.noDraft}</Status>
        <label className="flex items-center gap-2 text-small text-ink-2">
          {t.levels.levelLabel}
          <Select
            value={process.level === null ? "none" : String(process.level)}
            onChange={(event) => move.mutate({ id: process.id, level: parseLevel(event.target.value) ?? null })}
            disabled={move.isPending}
            className="w-56"
          >
            {LEVELS.map((l) => (
              <option key={l} value={l}>
                {t.levels.badge(l, t.levels.name[l] ?? "")}
              </option>
            ))}
            <option value="none">{t.levels.none}</option>
          </Select>
        </label>
        <Button size="sm" variant="tertiary" onClick={() => setOpen(!open)} aria-expanded={open}>
          <Icon icon={ChevronDown} size={16} className={cn("transition-transform", open && "rotate-180")} />
          {open ? t.levels.hideDiagram : t.levels.showDiagram}
        </Button>
        <Button size="sm" variant="secondary" icon={PencilRuler} to={`/processes/${process.id}`}>
          {t.levels.openEditor}
        </Button>
      </div>
      {move.isError && <Alert tone="error" title={t.levels.moveFailed} className="mx-5 mb-4">{errorMessage(move.error)}</Alert>}
      {open && (
        <div className="border-t border-line p-3">
          {xml.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(xml.error)}</Alert>}
          {xml.isPending && <div className="h-80 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
          {xml.data && <BpmnCanvas xml={xml.data} mode="view" label={process.name} className="h-[480px]" />}
        </div>
      )}
    </li>
  );
}
