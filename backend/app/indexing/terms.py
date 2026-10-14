import re

_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def search_terms(text: str) -> str:
    """Words for full-text search: `SubmitPurchaseRequest` and `purchase_requests` become
    `submit purchase request` and `purchase requests`, so plain-English queries reach code."""
    words: list[str] = []
    for identifier in _IDENTIFIER.findall(text):
        parts = _CAMEL.findall(identifier)
        words.extend(p.lower() for p in parts)
        if len(parts) > 1:
            words.append(identifier.lower())
    return " ".join(words)


_LUCENE_SPECIAL = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')


def lucene_query(text: str) -> str:
    """A safe full-text query from user input: its words, escaped, OR-ed together."""
    terms = search_terms(text).split()
    return " ".join(_LUCENE_SPECIAL.sub(r"\\\1", t) for t in dict.fromkeys(terms))
