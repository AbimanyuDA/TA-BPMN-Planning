"""Keeps credentials out of the index and out of anything sent to a language model.

Three levels:
- files whose name says they hold secrets are never opened;
- files holding a private key or a Kubernetes Secret are skipped after reading;
- in every other file, credential values (tokens with a known format, passwords and keys assigned
  in code or config, passwords inside connection URLs) are replaced by a marker. The replacement
  stays on its line, so line numbers in the index still match the file.
"""

import re

REDACTED = "<redacted>"

ENV_TEMPLATES = frozenset({".env.example", ".env.sample", ".env.template", ".env.dist"})

_SECRET_NAME = re.compile(
    r"""(?ix)^(
        \.env(\..*)? | .+\.env
      | id_(rsa|dsa|ecdsa|ed25519)(\..*)?
      | (credentials?|secrets?)\.(json|ya?ml|toml|ini|env|txt|properties|xml|conf)
      | .+\.(pem|key|p12|pfx|jks|keystore|crt|cer|der|p8|ppk|kdbx|gpg|asc
            |tfvars|tfstate|tfstate\.backup)
      | \.npmrc | \.netrc | \.pypirc | \.htpasswd | \.pgpass | kubeconfig
    )$"""
)

_SKIP_CONTENT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|^kind:\s*Secret\s*$",
    re.MULTILINE,
)

# Tokens recognisable by their shape, wherever they appear.
_TOKENS = re.compile(
    r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|\bsk-[A-Za-z0-9_-]{20,}"
    r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{36}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{40,}"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
    r"|\bAIza[0-9A-Za-z_-]{35}"
    r"|\bglpat-[A-Za-z0-9_-]{20,}"
    r"|\bnpm_[A-Za-z0-9]{36}"
    r"|\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
)

# scheme://user:password@host -> the password part.
_URL_PASSWORD = re.compile(
    r"(\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@'\"`]{1,200}:)([^\s@/'\"`]{1,200})(@)"
)

_KEY = (
    r"[A-Za-z0-9_.-]{0,40}(?:pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|apikey|access[_-]?key"
    r"|private[_-]?key|client[_-]?secret|auth[_-]?key|credentials?)[A-Za-z0-9_.-]{0,40}"
)
# key = "value" / key: 'value' in any language.
_QUOTED_ASSIGNMENT = re.compile(
    rf"(?i)(\b{_KEY}[\"']?[ \t]*[:=][ \t]*)([\"'])(?!{REDACTED})([^\"'\s]{{6,300}})(\2)"
)
# key = value / key: value without quotes, only in config-style files.
_BARE_ASSIGNMENT = re.compile(
    rf"(?im)^([ \t]*-?[ \t]*{_KEY}[ \t]*[:=][ \t]*)(?![$<{{%])([^\s\"'#;]{{6,300}})[ \t]*$"
)
# SQL: CREATE USER ... PASSWORD 'x', and password hashes seeded with INSERT.
_SQL_PASSWORD = re.compile(r"(?i)(\bPASSWORD\s+)(')([^']{4,300})(')")
_PASSWORD_HASH = re.compile(
    r"\$(?:2[aby]|argon2(?:id|i|d)|scrypt|pbkdf2[-_a-z0-9]*)\$[^\s'\"]{10,300}"
)
CONFIG_LANGUAGES = frozenset({"yaml", "toml", "text", "dotenv", "properties", "ini"})


def is_secret_file(name: str) -> bool:
    return name not in ENV_TEMPLATES and bool(_SECRET_NAME.match(name))


def must_skip(text: str) -> bool:
    return bool(_SKIP_CONTENT.search(text))


def redact(text: str, language: str = "text") -> tuple[str, int]:
    """The text with credential values replaced, and how many were replaced."""
    count = 0

    def mark(match: re.Match[str], value_group: int) -> str:
        nonlocal count
        count += 1
        groups = list(match.groups())
        groups[value_group - 1] = REDACTED
        return "".join(g or "" for g in groups)

    text, n = _TOKENS.subn(REDACTED, text)
    count += n
    text, n = _PASSWORD_HASH.subn(REDACTED, text)
    count += n
    text = _SQL_PASSWORD.sub(lambda m: mark(m, 3), text)
    text = _URL_PASSWORD.sub(lambda m: mark(m, 2), text)
    text = _QUOTED_ASSIGNMENT.sub(lambda m: mark(m, 3), text)
    if language in CONFIG_LANGUAGES:
        text = _BARE_ASSIGNMENT.sub(lambda m: mark(m, 2), text)
    return text, count
