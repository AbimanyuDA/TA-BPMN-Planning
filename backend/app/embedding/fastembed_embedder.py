import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from app.embedding.base import EmbedderUnavailable, Vectors

logger = logging.getLogger(__name__)

# The GSS paper (Sungkono et al. 2023, Table 5) reports its best activity matching with this model.
PAPER_MODEL = "sentence-transformers/paraphrase-MiniLM-L6-v2"
_registered: set[str] = set()
_register_lock = threading.Lock()


def _register(model: str) -> None:
    """fastembed doesn't ship this model, but its Hugging Face repo has an official ONNX export."""
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    with _register_lock:
        if model in _registered:
            return
        known = {m["model"] for m in TextEmbedding.list_supported_models()}
        if model not in known:
            TextEmbedding.add_custom_model(
                model=model,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=model),
                dim=384,
                model_file="onnx/model.onnx",
            )
        _registered.add(model)


def _create_model(model: str, cache_dir: Path | None) -> Any:
    from fastembed import TextEmbedding

    _register(model)
    return TextEmbedding(model, cache_dir=str(cache_dir) if cache_dir else None)


class FastEmbedEmbedder:
    """Runs a sentence-transformers model on ONNX Runtime: no PyTorch, loaded on first use.

    Vectors are cached per text, so the unchanged baseline names are not re-embedded on every
    live diff. A failed load is remembered for a minute instead of retried on every request.
    """

    FAILURE_COOLDOWN_S = 60.0
    CACHE_SIZE = 4096
    BATCH_SIZE = 32

    def __init__(
        self,
        model: str = PAPER_MODEL,
        cache_dir: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._model_name = model
        self._cache_dir = cache_dir
        self._clock = clock
        self._model: Any = None
        self._failure: tuple[float, EmbedderUnavailable] | None = None
        self._vectors: OrderedDict[str, np.ndarray] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def model_id(self) -> str:
        return self._model_name

    def embed(self, texts: Sequence[str]) -> Vectors:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        # One lock for loading, the cache and inference: simple, and diffs are serialised per
        # process anyway.
        with self._lock:
            missing = [t for t in dict.fromkeys(texts) if t not in self._vectors]
            if missing:
                model = self._load()
                # An explicit small batch: fastembed's default of 256 pads every text in the batch
                # to the longest one, which made a full index of long code chunks crawl.
                vectors = model.embed(missing, batch_size=self.BATCH_SIZE)
                for text, vector in zip(missing, vectors, strict=True):
                    self._vectors[text] = np.asarray(vector, dtype=np.float32)
            for text in texts:
                self._vectors.move_to_end(text)
            rows = [self._vectors[t] for t in texts]
            while len(self._vectors) > self.CACHE_SIZE:
                self._vectors.popitem(last=False)
        return np.stack(rows)

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        if self._failure and self._clock() - self._failure[0] < self.FAILURE_COOLDOWN_S:
            raise self._failure[1]
        try:
            self._model = _create_model(self._model_name, self._cache_dir)
        except Exception as exc:  # fastembed raises a mix of OSError, ValueError, HF errors
            logger.warning("Could not load embedding model %s: %s", self._model_name, exc)
            failure = EmbedderUnavailable(
                f"The embedding model {self._model_name} could not be loaded. It is "
                "downloaded on first use, so the first run needs internet access."
            )
            self._failure = (self._clock(), failure)
            raise failure from exc
        self._failure = None
        return self._model
