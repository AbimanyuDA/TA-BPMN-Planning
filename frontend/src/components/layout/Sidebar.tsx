import { Plus, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { ProjectNav } from "@/features/navigation/ProjectNav";
import { useNavContext } from "@/features/navigation/useNavContext";
import { WorkspaceNav } from "@/features/navigation/WorkspaceNav";
import { DESKTOP_QUERY, useMediaQuery } from "@/hooks/useMediaQuery";
import { cn } from "@/lib/cn";
import { APP_NAME, APP_VERSION, LAB_NAME } from "@/lib/config";
import { t } from "@/messages/en";

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const context = useNavContext();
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
        {/* Inside a project, "New project" sits in the project switcher. */}
        {!context.projectId && (
          <div className="px-3 pt-5">
            <Button to="/projects/new" icon={Plus} size="sm" variant="secondary" className="w-full">
              {t.nav.newProject}
            </Button>
          </div>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto px-3 pt-5 pb-6">
          {context.projectId ? (
            <ProjectNav
              projectId={context.projectId}
              processId={context.processId}
              planId={context.planId}
              projectPlanId={context.projectPlanId}
            />
          ) : (
            <WorkspaceNav />
          )}
        </div>
        <p className="border-t border-line px-5 py-4 text-label font-normal text-ink-3">
          {APP_NAME} {APP_VERSION}
          <br />
          {LAB_NAME}
        </p>
      </aside>
    </>
  );
}
