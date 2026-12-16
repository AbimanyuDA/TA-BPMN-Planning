import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { cn } from "@/lib/cn";
import { t } from "@/messages/en";

export interface BackLink {
  /** The parent page, named as the reader knows it: "Permintaan cuti", not "Back". */
  label: string;
  to: string;
}

interface PageHeaderProps {
  back?: BackLink;
  /** A short line above the title saying where the page sits, such as level and project. */
  context?: ReactNode;
  title: string;
  description?: string;
  actions?: ReactNode;
}

/** The top of an app page: a way back to its parent, where it sits, its title and actions. The full
 * position in the project is the sidebar's job, so there is no breadcrumb. */
export function PageHeader({ back, context, title, description, actions }: PageHeaderProps) {
  return (
    <header className="mb-8">
      {back && (
        <Link
          to={back.to}
          aria-label={`${t.nav.backTo} ${back.label}`}
          className="group -ml-1 inline-flex max-w-full items-center gap-1.5 rounded-control px-1 py-0.5 text-small font-semibold text-link hover:text-link-hover"
        >
          <Icon icon={ArrowLeft} size={16} className="shrink-0 transition-transform group-hover:-translate-x-0.5" />
          <span className="truncate">{back.label}</span>
        </Link>
      )}
      <div className={cn("flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between", back && "mt-3")}>
        <div className="min-w-0">
          {context && <p className="mb-1 text-small text-ink-3">{context}</p>}
          <h1 className="truncate text-h2 text-heading">{title}</h1>
          {description && <p className="mt-2 max-w-[640px] text-body text-ink-2">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-3 sm:shrink-0">{actions}</div>}
      </div>
    </header>
  );
}
