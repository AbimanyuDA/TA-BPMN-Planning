from collections.abc import Sequence
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

Vectors = NDArray[np.float32]


class Embedder(Protocol):
    """Turns texts into L2-normalised vectors, so a dot product is the cosine similarity."""

    @property
    def model_id(self) -> str: ...

    def embed(self, texts: Sequence[str]) -> Vectors: ...


class EmbedderUnavailable(RuntimeError):
    """The model could not be loaded (not downloaded yet and no network, broken cache, ...)."""
