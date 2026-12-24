"""User settings: one JSON file, `~/.taxonomy/settings.json` (the folder moves with the TAXONOMY_HOME environment variable).

  checkout   the folder of a checkout of the taxonomies repository, which `taxonomy import` reads and `taxonomy export`
             writes when no folder is given. Blank until it is set. TAXONOMY_CHECKOUT overrides the file.

The file handling, precedence, validation and the `GET`/`PUT /api/settings` routes are
[strata_python.settings](https://github.com/jburnhams/strata-python); this module only declares the app's settings."""

from strata_python.settings import Setting, Settings, absolute_path


def _folder_or_blank(value: str) -> str:
    return absolute_path(value) if value.strip() else ""


SETTINGS = Settings("taxonomy", [Setting("checkout", default="", normalise=_folder_or_blank)])


def checkout() -> str:
    """The configured checkout folder, or '' when none is set."""
    return SETTINGS.get("checkout")
