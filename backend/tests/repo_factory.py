"""A copy of the fixture repository with the files an indexer must never read added on top.

The traps are created at test time: the app's own .gitignore would keep them out of git, which
would make the tests pass for the wrong reason on a fresh checkout.
"""

import shutil
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "repo"
SECRET = "postgres://erp:hunter2@localhost/erp"


def make_repo(tmp_path: Path) -> Path:
    root = tmp_path / "erp"
    shutil.copytree(FIXTURE, root)
    (root / ".env").write_text(f"DATABASE_URL={SECRET}\n")
    (root / "build").mkdir()
    (root / "build" / "out.js").write_text('console.log("built")\n')
    (root / "node_modules" / "left-pad").mkdir(parents=True)
    (root / "node_modules" / "left-pad" / "index.js").write_text("module.exports = () => 1\n")
    (root / "secrets").mkdir()
    (root / "secrets" / "key.pem").write_text(
        "-----BEGIN PRIVATE KEY-----\nMIIBVQIBADANBgkqhkiG9w0BAQEFAASC\n-----END PRIVATE KEY-----\n"
    )
    (root / "frontend" / "config.ts").write_text(
        'export const apiKey = "sk-live-1234567890abcdef1234";\n'
    )
    (root / "server.log").write_text("debug\n")
    (root / "frontend" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00")
    return root
