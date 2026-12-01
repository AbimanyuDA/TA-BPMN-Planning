import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { Icon } from "@/components/ui/Icon";
import { Tag } from "@/components/ui/Tag";
import { t } from "@/messages/en";
import type { ImplementerNote } from "./planNotes";

export interface NoteGroup {
  processId: string;
  name: string;
  notes: ImplementerNote[];
}

interface ImplementerNotesProps {
  notes: ImplementerNote[];
  /** On the project plan: one group per process, after the project's own notes. */
  groups?: NoteGroup[];
}

/** The notes the Markdown carries for whoever builds the change, readable here too. Folded and
 * plain: nothing in them has to be fixed before or after planning. */
export function ImplementerNotes({ notes, groups = [] }: ImplementerNotesProps) {
  const shown = groups.filter((g) => g.notes.length > 0);
  const total = notes.length + shown.reduce((n, g) => n + g.notes.length, 0);
  if (total === 0) return null;
  return (
    <details className="group rounded-card border border-line bg-white">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-4 [&::-webkit-details-marker]:hidden">
        <Icon icon={ChevronRight} size={16} className="shrink-0 text-ink-3 transition-transform group-open:rotate-90" />
        <span className="text-h4 text-heading">{t.implementerNotes.title}</span>
        <span className="text-small text-ink-3">{total}</span>
      </summary>
      <div className="border-t border-line px-5 pb-5 pt-4">
        <p className="mb-4 max-w-[680px] text-small text-ink-2">{t.implementerNotes.body}</p>
        {notes.length > 0 && <NoteList notes={notes} />}
        {shown.map((group) => (
          <section key={group.processId} aria-label={group.name} className="mt-5 first:mt-0">
            <h3 className="mb-2 text-body font-semibold">
              <Link to={`/processes/${group.processId}`} className="text-link hover:underline">
                {group.name}
              </Link>
            </h3>
            <NoteList notes={group.notes.map((n) => ({ ...n, processId: n.processId === group.processId ? null : n.processId }))} />
          </section>
        ))}
      </div>
    </details>
  );
}

function NoteList({ notes }: { notes: ImplementerNote[] }) {
  return (
    <ul className="flex flex-col gap-2">
      {notes.map((note, index) => (
        <li key={`${note.kind}-${index}`} className="flex flex-col gap-1 sm:flex-row sm:items-start sm:gap-3">
          <Tag className="shrink-0 self-start">{t.implementerNotes.kind[note.kind]}</Tag>
          <span className="text-small text-ink">
            {note.text}
            {note.processId && (
              <>
                {" "}
                <Link to={`/processes/${note.processId}`} className="font-semibold text-link hover:underline">
                  {t.implementerNotes.openProcess}
                </Link>
              </>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}
