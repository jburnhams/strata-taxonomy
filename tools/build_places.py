"""Write `src/taxonomy/places.json`, the countries and their names that requests are read with, from taxonomies'
`data/places/` (https://github.com/jburnhams/taxonomies, its `design/places.md`). That repo owns the data: fix a name
there, move `REV` here and run `python3 tools/build_places.py`. Columns are read by name, so added ones are fine."""

import csv
import io
import json
import urllib.request
from pathlib import Path

REV = "9d4b5d8fd83e1b7ca02104ad70ab99e11a48eb85"
BASE = f"https://raw.githubusercontent.com/jburnhams/taxonomies/{REV}/data/places/"
OUT = Path(__file__).parents[1] / "src" / "taxonomy" / "places.json"
TYPES = ("sovereign state", "constituent country", "dependency", "disputed")  # what can have a flag of its own
USES = ("preferred", "official", "short", "alias")  # not "people": "French" is not a country
# Everyday words for a country that are safe to read in a sentence, by ISO code. Ours, not the data's.
COMMON = {
    "US": ["usa", "us", "america", "united states"],
    "CN": ["china"],
    "GB": ["britain", "great britain", "uk"],
    "NL": ["holland"],
}


def rows(name: str) -> list[dict[str, str]]:
    with urllib.request.urlopen(BASE + name, timeout=60) as r:  # noqa: S310 - a fixed https address
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def main() -> None:
    places = {
        p["id"]: {"id": p["id"], "iso2": p["iso2"], "iso3": p["iso3"], "type": p["type"], "status": p["status"]}
        | {use: [] for use in USES}
        for p in rows("places.csv")
        if p["type"] in TYPES
    }
    for n in rows("names.csv"):
        if n["id"] in places and n["lang"] == "en" and n["use"] in USES:
            places[n["id"]][n["use"]].append(n["name"])
    for p in places.values():
        if p["iso2"] in COMMON:
            p["common"] = COMMON[p["iso2"]]
    lines = [json.dumps(places[k], ensure_ascii=False) for k in sorted(places, key=lambda q: int(q[1:]))]
    OUT.write_text(f'{{"source": "{BASE}", "places": [\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")
    print(f"{len(places)} places -> {OUT}")


if __name__ == "__main__":
    main()
