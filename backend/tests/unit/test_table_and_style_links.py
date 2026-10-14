"""Table and style linking cases from the M3 review."""

from pathlib import Path

from app.indexing.chunker import parse_file
from app.indexing.indexed import IndexedFile
from app.indexing.layers import classify
from app.indexing.links import CodeLinks, extract_links
from app.indexing.scanner import scan

MIGRATION = """CREATE TABLE orders (id bigint primary key);
CREATE TABLE users (id bigint primary key);
CREATE TABLE audit (id bigint primary key);
"""
STORE = """import { db } from "./db";
import users from "users";

// Update orders and then read from users.
export async function saveOrder(id: number) {
  await db.query(`UPDATE public.orders SET status = 'DONE' WHERE id = $1`, [id]);
  await db.query("SELECT id FROM \\"users\\" JOIN audit ON true");
}
"""
PANEL = """import "./panel.css";

export function Panel() {
  return <div className="card shared">Hi</div>;
}
"""
OTHER = """export function Other() {
  return <div className="card">Hi</div>;
}
"""
LAYOUT = """import "./globals.css";

export default function Layout() {
  return <main className="shell" />;
}
"""


def build(tmp_path: Path) -> CodeLinks:
    files = {
        "db/migrations/001_init.sql": MIGRATION,
        "server/src/store.ts": STORE,
        "web/app/layout.tsx": LAYOUT,
        "web/app/globals.css": ".shell { display: grid; }\n.shared { color: red; }\n",
        "web/features/panel/panel.tsx": PANEL,
        "web/features/panel/panel.css": ".card { padding: 4px; }\n",
        "web/features/other/other.tsx": OTHER,
        "web/features/other/unrelated.css": ".nothing { margin: 0; }\n",
        "web/features/billing/billing.css": ".card { padding: 9px; }\n",
        "web/features/billing/billing.tsx": (
            'import "./billing.css";\n'
            'export function Billing() {\n  return <p className="card" />;\n}\n'
        ),
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    indexed = [IndexedFile(f, classify(f.path), parse_file(f)) for f in scan(tmp_path).files]
    return extract_links(indexed)


def test_tables_come_from_sql_strings_not_comments_or_imports(tmp_path: Path) -> None:
    uses = {(t, kind) for _, t, kind in build(tmp_path).table_uses}

    assert uses == {("orders", "WRITES"), ("users", "READS"), ("audit", "READS")}


def test_styles_link_only_to_stylesheets_the_component_can_see(tmp_path: Path) -> None:
    links = build(tmp_path)

    by_owner: dict[str, set[str]] = {}
    for owner, rule, cls in links.style_uses:
        by_owner.setdefault(owner.split("::")[0], set()).add(f"{rule.split('::')[0]}:{cls}")
    assert by_owner["web/features/panel/panel.tsx"] == {
        "web/features/panel/panel.css:card",  # imported
        "web/app/globals.css:shared",  # global, imported by the layout
    }
    assert ("web/app/layout.tsx", "web/app/globals.css") in links.imports
    # Other uses .card too, but sees neither panel.css nor billing.css.
    assert "web/features/other/other.tsx" not in by_owner
