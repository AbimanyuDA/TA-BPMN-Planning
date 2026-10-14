import { Link } from "react-router";
import { CodeText, Table, TableCell, TableHead, TableHeadCell, TableRow } from "@/components/ui/Table";
import type { Project } from "@/lib/api/types";
import { formatDate, shortenHome } from "@/lib/format";
import { t } from "@/messages/en";

const columns = t.projects.columns;

export function ProjectsTable({ projects }: { projects: Project[] }) {
  return (
    <div className="overflow-hidden rounded-card border border-line">
      <Table label={t.projects.title} className="table-fixed">
        <TableHead>
          <tr>
            <TableHeadCell className="w-[32%]">{columns.name}</TableHeadCell>
            <TableHeadCell>{columns.folder}</TableHeadCell>
            <TableHeadCell className="hidden w-36 sm:table-cell">{columns.created}</TableHeadCell>
          </tr>
        </TableHead>
        <tbody>
          {projects.map((project) => (
            <TableRow key={project.id} className="hover:bg-gray-25">
              <TableCell>
                <Link
                  to={`/projects/${project.id}`}
                  className="block truncate rounded-control font-semibold text-link hover:text-link-hover hover:underline"
                >
                  {project.name}
                </Link>
              </TableCell>
              <TableCell>
                <CodeText>{shortenHome(project.root_path)}</CodeText>
              </TableCell>
              <TableCell className="hidden text-ink-2 sm:table-cell">{formatDate(project.created_at)}</TableCell>
            </TableRow>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

export function ProjectsTableSkeleton() {
  return (
    <div className="overflow-hidden rounded-card border border-line" aria-busy="true" aria-label={t.common.loading}>
      <div className="h-10 border-b border-line bg-gray-25" />
      {[0, 1, 2].map((row) => (
        <div key={row} className="flex h-[50px] items-center gap-8 border-b border-line px-4 last:border-b-0">
          <div className="h-3 w-40 animate-pulse rounded-pill bg-gray-50" />
          <div className="h-3 flex-1 animate-pulse rounded-pill bg-gray-50" />
        </div>
      ))}
    </div>
  );
}
