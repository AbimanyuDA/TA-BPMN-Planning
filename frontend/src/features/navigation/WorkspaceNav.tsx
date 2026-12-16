import { FolderGit2 } from "lucide-react";
import { Link, NavLink } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { useProjects } from "@/lib/api/queries";
import { t } from "@/messages/en";
import { rowClass } from "./ProcessTreeNav";

/** The sidebar outside a project: the project list, each one a way in. */
export function WorkspaceNav() {
  const projects = useProjects();
  return (
    <nav aria-label={t.nav.label} className="flex flex-col gap-px">
      <NavLink to="/" end className={({ isActive }) => `${rowClass(isActive)} gap-3 text-body`}>
        <Icon icon={FolderGit2} size={18} />
        <span className="flex-1">{t.nav.projects}</span>
        {projects.data && <span className="text-small font-normal text-ink-3">{projects.data.length}</span>}
      </NavLink>
      {(projects.data ?? []).length > 0 && (
        <ul aria-label={t.nav.projects} className="mt-1 ml-[19px] flex flex-col gap-px border-l border-line pl-2">
          {(projects.data ?? []).map((project) => (
            <li key={project.id}>
              <Link to={`/projects/${project.id}`} className={rowClass(false)} title={project.name}>
                <span className="truncate">{project.name}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </nav>
  );
}
