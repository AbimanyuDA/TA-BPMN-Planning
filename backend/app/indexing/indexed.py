from dataclasses import dataclass

from app.core.layers import Layer
from app.indexing.chunker import ParsedFile
from app.indexing.scanner import ScannedFile


@dataclass(frozen=True)
class IndexedFile:
    """A scanned file with its layer and the symbols parsed from it."""

    file: ScannedFile
    layer: Layer
    parsed: ParsedFile
