import os
from pathlib import Path

import pytest

from taxonomy import settings


def test_the_checkout_is_blank_until_set(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    assert settings.checkout() == ""
    settings.SETTINGS.save({"checkout": str(tmp_path)})
    assert settings.checkout() == str(tmp_path)
    assert os.path.isfile(os.path.join(settings.SETTINGS.home(), "settings.json"))
    monkeypatch.setenv("TAXONOMY_CHECKOUT", str(tmp_path / "other"))
    assert settings.checkout() == str(tmp_path / "other")


def test_the_checkout_must_be_an_absolute_path_or_blank():
    with pytest.raises(ValueError, match="checkout: must be an absolute path"):
        settings.SETTINGS.save({"checkout": "code/taxonomies"})
    settings.SETTINGS.save({"checkout": "  "})
    assert settings.checkout() == ""
