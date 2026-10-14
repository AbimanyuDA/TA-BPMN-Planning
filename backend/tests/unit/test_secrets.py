"""The cases from the M3 review that used to reach the index unredacted."""

from pathlib import Path

import pytest

from app.indexing.scanner import scan
from app.indexing.secrets import REDACTED, is_secret_file, must_skip, redact


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        ".env.production",
        "production.env",
        "app.env",
        "terraform.tfvars",
        "terraform.tfstate",
        "keys.p8",
        "id_rsa",
        "id_rsa.bak",
        "secrets.json",
        "credentials.yml",
        "server.key",
        ".pgpass",
    ],
)
def test_secret_file_names(name: str) -> None:
    assert is_secret_file(name)


@pytest.mark.parametrize(
    "name", [".env.example", "secrets.go", "credentials.ts", "environment.ts", "keyboard.tsx"]
)
def test_ordinary_names_are_not_secret_files(name: str) -> None:
    assert not is_secret_file(name)


@pytest.mark.parametrize(
    ("text", "language", "secret"),
    [
        ("POSTGRES_PASSWORD: hunter2supersecret\n", "yaml", "hunter2supersecret"),
        ("spring.datasource.password=Sup3rS3cret\n", "properties", "Sup3rS3cret"),
        ("DB_PASS=realpassword\n", "dotenv", "realpassword"),
        ('const url = "postgres://erp:hunter2@localhost/erp";\n', "typescript", "hunter2"),
        ('{"apiKey": "AIzaSyA1234567890abcdefghijklmnopqrstuv"}', "json", "AIzaSyA1234567890"),
        (
            'token := "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop"',
            "go",
            "eyJ",
        ),
        ('client_secret = "s3cr3t-value"\n', "python", "s3cr3t-value"),
        ("aws: ASIAABCDEFGHIJKLMNOP\n", "yaml", "ASIAABCDEFGHIJKLMNOP"),
        ("NPM_TOKEN=npm_abcdefghijklmnopqrstuvwxyz0123456789\n", "dotenv", "npm_abcdef"),
    ],
)
def test_credential_values_are_redacted(text: str, language: str, secret: str) -> None:
    clean, count = redact(text, language)

    assert secret not in clean and REDACTED in clean and count >= 1
    assert clean.count("\n") == text.count("\n"), "line numbers must not move"


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("password: string;\n", "typescript"),  # a type, not a value
        ("const password = form.get('password');\n", "typescript"),
        ("password: ${DB_PASSWORD}\n", "yaml"),  # a reference, not a value
        ("token = os.getenv('TOKEN')\n", "python"),
        ('<input type="password" />\n', "tsx"),
    ],
)
def test_code_that_only_mentions_credentials_is_untouched(text: str, language: str) -> None:
    assert redact(text, language) == (text, 0)


def test_private_keys_and_kubernetes_secrets_skip_the_file() -> None:
    assert must_skip("-----BEGIN RSA PRIVATE KEY-----\nabc\n")
    assert must_skip("apiVersion: v1\nkind: Secret\ndata:\n  password: aHVudGVy\n")
    assert not must_skip("kind: Deployment\n")


def test_scan_never_keeps_the_reviewed_leaks(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    (root / "k8s").mkdir()
    (root / "src").mkdir()
    (root / "docker-compose.yml").write_text(
        "services:\n  db:\n    environment:\n      POSTGRES_PASSWORD: hunter2supersecret\n"
    )
    (root / "config" / "secrets.json").write_text(
        '{"key": "AIzaSyA1234567890abcdefghijklmnopqrstuv"}'
    )
    (root / "k8s" / "secret.yaml").write_text("kind: Secret\ndata:\n  pw: aHVudGVy\n")
    (root / "src" / "db.ts").write_text(
        'export const url = "postgres://erp:hunter2@localhost/erp";\n'
    )
    (root / "production.env").write_text("TOKEN=abc123456\n")
    (root / "data.csv").write_text("id,password\n1,hunter2\n")
    (root / "server.log").write_text("password=hunter2\n")

    report = scan(root)

    texts = "\n".join(f.read_text() for f in report.files)
    assert "hunter2" not in texts and "AIza" not in texts
    assert {f.path for f in report.files} == {"docker-compose.yml", "src/db.ts"}
    reasons = dict(report.skipped)
    assert reasons["k8s/secret.yaml"] == reasons["config/secrets.json"] == "secret"
    assert reasons["data.csv"] == "not a source or text file"


def test_sql_passwords_and_seeded_hashes_are_redacted() -> None:
    sql = (
        "CREATE USER app WITH PASSWORD 'abc123xyz';\n"
        "INSERT INTO users (email, password_hash) VALUES "
        "('a@b.c', '$2a$10$abcdefghijklmnopqrstuvABCDEFGHIJKLMNOPQRSTUVWXYZ012');\n"
    )

    clean, count = redact(sql, "sql")

    assert "abc123xyz" not in clean and "$2a$10$abc" not in clean and count == 2


def test_prompts_keep_type_annotations() -> None:
    code = "    token: Token,\n    password: string,\n    secret: SecretStr\n"

    assert redact(code, "prompt") == (code, 0)
