import { FolderPlus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { t } from "@/messages/en";

export function ProjectsEmptyState() {
  return (
    <section className="flex flex-col items-start gap-4 rounded-card border border-dashed border-line-strong bg-gray-25 px-8 py-12 sm:flex-row sm:items-center sm:gap-6">
      <span className="inline-flex size-12 shrink-0 items-center justify-center rounded-pill border border-line bg-white text-brand">
        <Icon icon={FolderPlus} />
      </span>
      <div className="flex-1">
        <h2 className="text-h3 text-heading">{t.projects.emptyTitle}</h2>
        <p className="mt-1 max-w-[560px] text-body text-ink-2">{t.projects.emptyBody}</p>
      </div>
      <Button to="/projects/new">{t.nav.newProject}</Button>
    </section>
  );
}
