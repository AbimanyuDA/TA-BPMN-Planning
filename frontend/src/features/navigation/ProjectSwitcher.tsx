import { ArrowLeft, Check, ChevronsUpDown, Plus } from "lucide-react";
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { useProjects } from "@/lib/api/queries";
import type { Project } from "@/lib/api/types";
import { cn } from "@/lib/cn";
import { shortenHome } from "@/lib/format";
import { t } from "@/messages/en";

const folderOf = (project: Project | undefined) => (project?.root_path ? shortenHome(project.root_path) : "");

/** The open project at the top of the sidebar; it opens a panel with every project to move to,
 * the project list and "New project". Links, not a form control: picking one navigates. */
export function ProjectSwitcher({ projectId }: { projectId: string }) {
  const projects = useProjects();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const { pathname } = useLocation();
  const [shownPath, setShownPath] = useState(pathname);
  const items = projects.data ?? [];
  const current = items.find((p) => p.id === projectId);

  // Moving to another page closes the panel.
  if (pathname !== shownPath) {
    setShownPath(pathname);
    setOpen(false);
  }

  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLAnchorElement>("a[aria-current]")?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open]);

  function close() {
    setOpen(false);
    button.current?.focus();
  }

  function onPanelKey(event: KeyboardEvent) {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const links = [...(panel.current?.querySelectorAll<HTMLAnchorElement>("a") ?? [])];
    const at = links.indexOf(document.activeElement as HTMLAnchorElement);
    const next = event.key === "ArrowDown" ? (at + 1) % links.length : (at - 1 + links.length) % links.length;
    links[next]?.focus();
  }

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" && !open) {
            event.preventDefault();
            setOpen(true);
          }
        }}
        aria-expanded={open}
        aria-controls={panelId}
        className={cn(
          "flex w-full items-center gap-3 rounded-card border bg-white px-3 py-2 text-left transition-colors",
          open ? "border-link" : "border-line hover:border-line-strong",
        )}
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate text-small font-semibold text-heading">{current?.name ?? t.common.loading}</span>
          <span className="block truncate font-mono text-label font-normal text-ink-3">{folderOf(current)}</span>
        </span>
        <Icon icon={ChevronsUpDown} size={16} className="shrink-0 text-ink-3" />
      </button>

      {open && (
        <div
          ref={panel}
          id={panelId}
          onKeyDown={onPanelKey}
          className="absolute inset-x-0 top-full z-30 mt-1.5 overflow-hidden rounded-card border border-line bg-white shadow-overlay"
        >
          <p className="px-3 pt-3 pb-1 text-label text-ink-2">{t.nav.switchProject}</p>
          <ul className="max-h-72 overflow-y-auto px-1.5 pb-1.5">
            {items.map((project) => {
              const here = project.id === projectId;
              return (
                <li key={project.id}>
                  <Link
                    to={`/projects/${project.id}`}
                    aria-current={here ? "page" : undefined}
                    onClick={() => setOpen(false)}
                    className={cn(
                      "flex items-start gap-2 rounded-control px-2 py-2 outline-offset-[-2px] hover:bg-gray-25 focus-visible:bg-gray-25",
                      here && "bg-selected hover:bg-selected",
                    )}
                  >
                    <span className="min-w-0 flex-1">
                      <span className={cn("block truncate text-small", here ? "font-semibold text-heading" : "text-ink")}>{project.name}</span>
                      <span className="block truncate font-mono text-label font-normal text-ink-3">{folderOf(project)}</span>
                    </span>
                    {here && <Icon icon={Check} size={16} className="mt-0.5 shrink-0 text-brand" />}
                  </Link>
                </li>
              );
            })}
          </ul>
          <div className="flex flex-col border-t border-line p-1.5">
            <Link to="/" onClick={() => setOpen(false)} className="flex items-center gap-2 rounded-control px-2 py-2 text-small text-ink-2 hover:bg-gray-25 hover:text-ink focus-visible:bg-gray-25">
              <Icon icon={ArrowLeft} size={16} />
              {t.nav.allProjects}
            </Link>
            <Link
              to="/projects/new"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2 rounded-control px-2 py-2 text-small text-ink-2 hover:bg-gray-25 hover:text-ink focus-visible:bg-gray-25"
            >
              <Icon icon={Plus} size={16} />
              {t.nav.newProject}
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
