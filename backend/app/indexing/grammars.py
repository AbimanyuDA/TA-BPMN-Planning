"""Tree-sitter grammars are fetched by tree-sitter-language-pack on first use. Fetching them up
front (at setup, and for each index run) means an offline machine reports what it lacks instead of
silently indexing code as plain text.

    uv run python -m app.indexing.grammars
"""

import logging
from collections.abc import Iterable

import tree_sitter_language_pack as tslp

from app.indexing.chunker import AST_LANGUAGES

logger = logging.getLogger(__name__)


def ensure(languages: Iterable[str]) -> list[str]:
    """Downloads the missing grammars; returns the ones that could not be fetched."""
    wanted = sorted(set(languages) & AST_LANGUAGES)
    missing = [name for name in wanted if name not in set(tslp.downloaded_languages())]
    if not missing:
        return []
    try:
        tslp.download(missing)
    except Exception as exc:  # network, checksum or cache errors all mean the same here
        logger.warning("Could not download parsers for %s: %s", ", ".join(missing), exc)
    have = set(tslp.downloaded_languages())
    return [name for name in missing if name not in have]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    failed = ensure(AST_LANGUAGES)
    print("All parsers are ready." if not failed else f"Missing: {', '.join(failed)}")
