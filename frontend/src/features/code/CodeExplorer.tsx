import { ChevronRight, FileCode2, Folder, FolderOpen } from "lucide-react";
import { useMemo, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Tag, type TagTone } from "@/components/ui/Tag";
import { Sketch } from "@/features/plans/StepCard";
import { SERVICE_ORDER, type Service } from "@/features/plans/services";
import { errorMessage } from "@/lib/api/errors";
import { useFileText, useFileTree } from "@/lib/api/queries";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";
import { type FileStatus, type PlannedFile, type TreeNode, buildTree, countChanges, onlyChanges } from "./fileTree";

export interface FileChangeStep {
  title: string;
  description: string;
  sketch: { language: string; content: string } | null;
  /** The process whose plan has this step, on pages that combine several. */
  process?: string;
}

export interface FileChange extends PlannedFile {
  steps: FileChangeStep[];
}

type View = "today" | "after";

const STATUS_TONE: Record<Exclude<FileStatus, "same">, TagTone> = { new: "success", changed: "warning", removed: "error" };
const MARK: Record<FileStatus, string> = { new: "+", changed: "~", removed: "−", same: "" };
const MARK_CLASS: Record<FileStatus, string> = {
  new: "text-success",
  changed: "text-warning",
  removed: "text-error",
  same: "",
};

interface CodeExplorerProps {
  projectId: string;
  /** What a plan does to the code; left out to browse the code as it is. */
  changes?: FileChange[];
}

/** The project's folders and files as they are today, and, with a plan, as they would be after it:
 * new files added, changed and removed ones marked, the plan's steps next to each file. */
export function CodeExplorer({ projectId, changes }: CodeExplorerProps) {
  const tree = useFileTree(projectId);
  const simulated = Boolean(changes && changes.length > 0);
  // Plans often arrive after the first render; until the user picks, follow whether there is one.
  const [chosenView, setView] = useState<View | null>(null);
  const [service, setService] = useState<Service | "all">("all");
  const [chosenOnly, setOnlyChanged] = useState<boolean | null>(null);
  const view = chosenView ?? (simulated ? "after" : "today");
  const onlyChanged = chosenOnly ?? simulated;
  const [selected, setSelected] = useState<string | null>(null);

  const byPath = useMemo(() => new Map((changes ?? []).map((c) => [c.path, c])), [changes]);
  const root = useMemo(() => {
    const built = buildTree(tree.data?.files ?? [], view === "after" ? (changes ?? []) : [], service === "all" ? undefined : service);
    return view === "after" && onlyChanged ? (onlyChanges(built) ?? built) : built;
  }, [tree.data, changes, view, service, onlyChanged]);
  const counts = countChanges(buildTree(tree.data?.files ?? [], changes ?? []));

  if (tree.isPending) return <div className="h-80 animate-pulse rounded-card bg-gray-25" aria-busy="true" aria-label={t.common.loading} />;
  if (tree.isError) return <Alert tone="error" title={t.common.loadFailed}>{errorMessage(tree.error)}</Alert>;
  if (!tree.data.snapshot_id) return <Alert tone="info" title={t.code.noIndex} />;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        {simulated && (
          <div role="group" aria-label={t.code.viewLabel} className="flex gap-1 rounded-control border border-line p-0.5">
            {(["today", "after"] as const).map((v) => (
              <Button key={v} size="sm" variant={view === v ? "primary" : "tertiary"} aria-pressed={view === v} onClick={() => setView(v)}>
                {t.code.view[v]}
              </Button>
            ))}
          </div>
        )}
        <div role="group" aria-label={t.code.serviceLabel} className="flex flex-wrap gap-1">
          {(["all", ...SERVICE_ORDER] as const).map((s) => (
            <Button key={s} size="sm" variant={service === s ? "secondary" : "tertiary"} aria-pressed={service === s} onClick={() => setService(s)}>
              {s === "all" ? t.code.allServices : t.services.name[s]}
            </Button>
          ))}
        </div>
        {simulated && view === "after" && (
          <label className="flex items-center gap-2 text-small text-ink">
            <input type="checkbox" checked={onlyChanged} onChange={(e) => setOnlyChanged(e.target.checked)} className="size-4 accent-brand" />
            {t.code.onlyChanged}
          </label>
        )}
      </div>
      {simulated && (
        <p className="text-small text-ink-2">
          {view === "after" ? t.code.afterHint(counts.new, counts.changed, counts.removed) : t.code.todayHint}
        </p>
      )}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(260px,380px)_minmax(0,1fr)]">
        <nav aria-label={t.code.treeLabel} className="max-h-[640px] overflow-auto rounded-card border border-line bg-white py-2">
          {root.children.length === 0 ? (
            <p className="px-4 py-2 text-small text-ink-3">{t.code.empty}</p>
          ) : (
            // Remounted when the view changes, so folders open again to suit it.
            <ul key={`${view}-${String(onlyChanged)}-${service}`}>
              {root.children.map((node) => (
                <TreeItem
                  key={node.path}
                  node={node}
                  depth={0}
                  open={onlyChanged || node.children.length === 1}
                  marks={view === "after"}
                  selected={selected}
                  onSelect={setSelected}
                />
              ))}
            </ul>
          )}
        </nav>
        <FilePanel projectId={projectId} path={selected} change={view === "after" && selected ? byPath.get(selected) : undefined} />
      </div>
    </div>
  );
}

interface TreeItemProps {
  node: TreeNode;
  depth: number;
  open: boolean;
  marks: boolean;
  selected: string | null;
  onSelect: (path: string) => void;
}

function TreeItem({ node, depth, open: startOpen, marks, selected, onSelect }: TreeItemProps) {
  const [open, setOpen] = useState(startOpen);
  const indent = { paddingLeft: `${12 + depth * 16}px` };
  if (node.isFile) {
    const status = marks ? node.status : "same";
    return (
      <li>
        <button
          type="button"
          onClick={() => onSelect(node.path)}
          aria-current={selected === node.path ? "true" : undefined}
          style={indent}
          className={cn(
            "flex w-full items-center gap-2 py-1 pr-3 text-left text-small hover:bg-gray-25 focus-visible:bg-gray-25",
            selected === node.path && "bg-info-bg",
          )}
        >
          <Icon icon={FileCode2} size={14} className="shrink-0 text-ink-3" />
          <span className={cn("min-w-0 truncate font-mono text-code", status === "removed" ? "text-error line-through" : "text-ink")}>
            {node.name}
          </span>
          {status !== "same" && (
            <span className={cn("ml-auto font-mono text-code font-semibold", MARK_CLASS[status])} aria-label={t.code.status[status]}>
              {MARK[status]}
            </span>
          )}
        </button>
      </li>
    );
  }
  const counts = countChanges(node);
  const changed = counts.new + counts.changed + counts.removed;
  return (
    <li>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        style={indent}
        className="flex w-full items-center gap-1.5 py-1 pr-3 text-left text-small text-ink hover:bg-gray-25 focus-visible:bg-gray-25"
      >
        <Icon icon={ChevronRight} size={14} className={cn("shrink-0 text-ink-3 transition-transform", open && "rotate-90")} />
        <Icon icon={open ? FolderOpen : Folder} size={14} className="shrink-0 text-brand" />
        <span className="min-w-0 truncate">{node.name}</span>
        {marks && changed > 0 && <span className="ml-auto text-label text-ink-3">{changed}</span>}
      </button>
      {open && (
        <ul>
          {node.children.map((child) => (
            <TreeItem
              key={child.path}
              node={child}
              depth={depth + 1}
              open={startOpen || node.children.length === 1}
              marks={marks}
              selected={selected}
              onSelect={onSelect}
            />
          ))}
        </ul>
      )}
    </li>
  );
}

function FilePanel({ projectId, path, change }: { projectId: string; path: string | null; change?: FileChange }) {
  const isNew = change?.action === "CREATE";
  const text = useFileText(projectId, path && !isNew ? path : null);
  if (!path) {
    return <p className="rounded-card border border-dashed border-line px-5 py-8 text-small text-ink-3">{t.code.pick}</p>;
  }
  const status: FileStatus = change ? ({ CREATE: "new", MODIFY: "changed", DELETE: "removed" } as const)[change.action] : "same";
  return (
    <section aria-label={path} className="flex min-w-0 flex-col gap-4">
      <header className="flex flex-wrap items-center gap-3">
        <code className="min-w-0 break-all font-mono text-code text-heading">{path}</code>
        {status !== "same" && <Tag tone={STATUS_TONE[status]}>{t.code.status[status]}</Tag>}
      </header>
      {change && change.steps.length > 0 && (
        <section aria-label={t.code.planSteps} className="flex flex-col gap-3">
          <h3 className="text-label text-ink-2">{t.code.planSteps}</h3>
          {change.steps.map((step, index) => (
            <article key={index} className="rounded-card border border-line bg-white p-4">
              <p className="text-body font-semibold text-heading">{step.title}</p>
              {step.process && <p className="text-small text-ink-3">{step.process}</p>}
              <p className="mt-1 text-small text-ink">{step.description}</p>
              {step.sketch && (
                <div className="mt-3">
                  <Sketch language={step.sketch.language} content={step.sketch.content} />
                </div>
              )}
            </article>
          ))}
        </section>
      )}
      {isNew ? (
        <p className="text-small text-ink-2">{t.code.newFile}</p>
      ) : (
        <section aria-label={t.code.today} className="min-w-0">
          <h3 className="mb-2 text-label text-ink-2">{t.code.today}</h3>
          {text.isPending && <div className="h-40 animate-pulse rounded-card bg-gray-25" aria-busy="true" />}
          {text.isError && <Alert tone="error" title={t.common.loadFailed}>{errorMessage(text.error)}</Alert>}
          {text.data && (
            <pre className="max-h-[560px] overflow-auto rounded-card border border-line bg-white py-2 font-mono text-code text-ink">
              {text.data.lines.map(([n, line]) => (
                <div key={n} className="flex">
                  <span className="w-12 shrink-0 select-none pr-3 text-right text-ink-3">{n}</span>
                  <span className="whitespace-pre pr-4">{line}</span>
                </div>
              ))}
              {text.data.truncated && <div className="px-4 text-ink-3">{t.code.truncated}</div>}
            </pre>
          )}
        </section>
      )}
    </section>
  );
}
