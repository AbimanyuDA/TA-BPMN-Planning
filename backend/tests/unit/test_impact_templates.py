from typing import get_args

import pytest

from app.diff.changes import ChangeType, Layer
from app.rules.impact_templates import TEMPLATES

FILLER = ("comprehensive", "robust", "seamless", "leverage", "delve", "ensure that", "utilize")


@pytest.mark.parametrize("change_type", get_args(ChangeType))
def test_every_change_type_has_a_fallback_checklist(change_type: str) -> None:
    assert TEMPLATES.get(change_type), f"no template for {change_type}"


def test_items_use_known_layers_and_plain_wording() -> None:
    layers = set(get_args(Layer))
    for key, items in TEMPLATES.items():
        for layer, item_id, text in items:
            assert layer in layers, key
            assert item_id and item_id == item_id.lower(), key
            assert text[0].isupper() and not text.endswith("."), (key, text)
            assert not any(word in text.lower() for word in FILLER), (key, text)
