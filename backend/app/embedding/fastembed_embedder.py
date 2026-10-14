import logging
import threading
from collections.abc import Sequence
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


class FastEmbedEmbedder:
    """Runs a sentence-transformers model on ONNX Runtime: no PyTorch, loaded on first use."""

    def __init__(self, model: str = PAPER_MODEL, cache_dir: Path | None = None) -> None:
        self._model_name = model
        self._cache_dir = cache_dir
        self._model: Any = None
        self._lock = threading.Lock()

    @property
    def model_id(self) -> str:
        return self._model_name

    def embed(self, texts: Sequence[str]) -> Vectors:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        model = self._load()
        return np.asarray(list(model.embed(list(texts))), dtype=np.float32)

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    from fastembed import TextEmbedding

                    _register(self._model_name)
                    self._model = TextEmbedding(
                        self._model_name,
                        cache_dir=str(self._cache_dir) if self._cache_dir else None,
                    )
                except Exception as exc:  # fastembed raises a mix of OSError, ValueError, HF errors
                    logger.warning("Could not load embedding model %s: %s", self._model_name, exc)
                    raise EmbedderUnavailable(
                        f"The embedding model {self._model_name} could not be loaded. It is "
                        "downloaded on first use, so the first run needs internet access."
                    ) from exc
            return self._model
