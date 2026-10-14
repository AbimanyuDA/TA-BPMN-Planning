import { FolderGit2, Plus, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { NavLink } from "react-router";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { DESKTOP_QUERY, useMediaQuery } from "@/hooks/useMediaQuery";
import { useProjects } from "@/lib/api/queries";
import { cn } from "@/lib/cn";
import { APP_NAME, APP_VERSION, LAB_NAME } from "@/lib/config";
import { t } from "@/messages/en";

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const projects = useProjects();
  const isDesktop = useMediaQuery(DESKTOP_QUERY);
  const closeButton = useRef<HTMLButtonElement>(null);
  const drawerOpen = open && !isDesktop;

  useEffect(() => {
    if (!drawerOpen) return;
    closeButton.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [drawerOpen, onClose]);

  return (
    <>
      {drawerOpen && <div className="fixed inset-0 z-40 bg-ink/40" onClick={onClose} aria-hidden="true" />}
      <aside
        // Off-canvas and closed: keep it out of the tab order and the accessibility tree.
        inert={!isDesktop && !open}
        aria-modal={drawerOpen || undefined}
        role={drawerOpen ? "dialog" : undefined}
        aria-label={drawerOpen ? t.nav.label : undefined}
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-[var(--sidebar-width)] flex-col border-r border-line bg-gray-25 transition-transform",
          "lg:sticky lg:top-[var(--app-header-height)] lg:z-auto lg:h-[calc(100dvh-var(--app-header-height))] lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex items-center justify-end px-3 pt-3 lg:hidden">
          <button
            ref={closeButton}
            type="button"
            onClick={onClose}
            aria-label={t.nav.closeMenu}
            className="inline-flex size-10 items-center justify-center rounded-pill text-ink-2 hover:bg-gray-50"
          >
            <Icon icon={X} />
          </button>
        </div>
        <div className="px-3 pt-5 lg:pt-5">
          <Button to="/projects/new" icon={Plus} className="w-full">
            {t.nav.newProject}
          </Button>
        </div>
        <nav aria-label={t.nav.label} className="mt-6 flex flex-col gap-0.5 px-3">
          <p className="px-3 pb-2 text-label text-ink-2">{t.nav.workspace}</p>
          <NavLink
            to="/"
            end
            className={({ isActive }) =>
              cn(
                "relative flex h-9 items-center gap-3 rounded-control px-3 text-body text-ink-2 hover:bg-gray-50 hover:text-ink",
                isActive &&
                  "bg-white font-bold text-heading before:absolute before:inset-y-1 before:left-0 before:w-[3px] before:rounded-pill before:bg-brand hover:bg-white",
              )
            }
          >
            <Icon icon={FolderGit2} size={20} />
            <span className="flex-1">{t.nav.projects}</span>
            {projects.data && <span className="text-small text-ink-3">{projects.data.length}</span>}
          </NavLink>
        </nav>
        <p className="mt-auto border-t border-line px-6 py-5 text-small text-ink-2">
          {APP_NAME} {APP_VERSION}
          <br />
          {LAB_NAME}
        </p>
      </aside>
    </>
  );
}
