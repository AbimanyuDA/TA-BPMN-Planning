import { CornerDownRight, TriangleAlert } from "lucide-react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { Status } from "@/components/ui/Status";
import { Tag } from "@/components/ui/Tag";
import type { Process, ProcessMap } from "@/lib/api/types";
import { t } from "@/messages/en";
import { buildTree, type TreeNode } from "./processTree";

/** The decomposition as a branching tree, L0 at the top, each call activity a branch. */
export function ProcessMapView({ map }: { map: ProcessMap }) {
  const tree = buildTree(map);
  return (
    <div className="flex flex-col gap-8">
      {tree.roots.length === 0 ? (
        <p className="rounded-card border border-dashed border-line-strong px-5 py-6 text-small text-ink-2">{t.processMap.noRoot}</p>
      ) : (
        <ul aria-label={t.processMap.title} className="flex flex-col gap-4">
          {tree.roots.map((root) => (
            <Branch key={root.process?.id} node={root} />
          ))}
        </ul>
      )}
      {tree.unlinked.length > 0 && (
        <section aria-labelledby="unlinked-title">
          <h2 id="unlinked-title" className="text-h4 text-heading">
            {t.processMap.unlinked}
          </h2>
          <p className="mt-1 max-w-[760px] text-small text-ink-2">{t.processMap.unlinkedHint}</p>
          <ul className="mt-3 flex flex-col gap-2">
            {tree.unlinked.map((process) => (
              <li key={process.id}>
                <ProcessBox process={process} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Branch({ node }: { node: TreeNode }) {
  return (
    <li className="relative">
      {node.link && (
        <span className="mb-1 flex items-center gap-1 text-small text-ink-3">
          <Icon icon={CornerDownRight} size={14} />
          {t.processMap.via(node.link.element_name)}
        </span>
      )}
      {node.process ? (
        <ProcessBox process={node.process} note={node.cycle ? t.processMap.cycle : undefined} />
      ) : (
        <div className="flex items-start gap-2 rounded-card border border-dashed border-warning-border bg-warning-bg/40 px-4 py-3">
          <Icon icon={TriangleAlert} size={18} className="mt-0.5 shrink-0 text-warning" />
          <div>
            <p className="text-small font-semibold text-ink">{t.processMap.missing(node.link?.called_element ?? "")}</p>
            <p className="text-small text-ink-2">{t.processMap.missingHint}</p>
          </div>
        </div>
      )}
      {node.children.length > 0 && (
        // The left rule and the short ticks are the branches of the tree.
        <ul className="mt-3 ml-5 flex flex-col gap-3 border-l-2 border-line-strong pl-6 [&>li]:before:absolute [&>li]:before:top-3 [&>li]:before:-left-6 [&>li]:before:w-5 [&>li]:before:border-t-2 [&>li]:before:border-line-strong [&>li]:before:content-['']">
          {node.children.map((child, index) => (
            <Branch key={`${child.link?.element_id}-${index}`} node={child} />
          ))}
        </ul>
      )}
    </li>
  );
}

function ProcessBox({ process, note }: { process: Process; note?: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-card border border-line bg-white px-4 py-3">
      {process.level !== null && <Tag tone="info">{t.levels.badge(process.level, t.levels.name[process.level] ?? "")}</Tag>}
      <Link to={`/processes/${process.id}`} className="min-w-0 text-body font-semibold text-link hover:underline">
        {process.name}
      </Link>
      {note && <span className="text-small text-ink-3">({note})</span>}
      <span className="ml-auto">
        <Status tone={process.draft ? "warning" : "neutral"}>{process.draft ? t.processMap.edited : t.processes.noDraft}</Status>
      </span>
      {process.source_path && <span className="w-full truncate font-mono text-code text-ink-3">{process.source_path}</span>}
    </div>
  );
}
