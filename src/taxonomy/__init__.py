"""taxonomy: vocabularies, terms and word lists in a database, exported to the taxonomies repository."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("strata-taxonomy")  # pyproject.toml is the one place the version lives
except PackageNotFoundError:
    __version__ = "0+unknown"  # running from a source tree that was never installed
