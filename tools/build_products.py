"""Build `src/taxonomy/data/products.csv`: how big and heavy each kind of product is, from Amazon Berkeley Objects.

    curl -O https://amazon-berkeley-objects.s3.amazonaws.com/archives/abo-listings.tar   # 87 MB, then unpack it
    python3 -I tools/build_products.py FOLDER

One row per product type with enough products that give a size and a weight. The figures are the middle ones, because a
listing's can be wrong by a factor of 25 (inches read as centimetres, a weight in the wrong unit). They are what is
sold: a type sold by the box (forks) is measured by the box, which `fill.py` catches by asking readers how big one is.

The listings are (c) Amazon.com, CC BY 4.0: https://amazon-berkeley-objects.s3.amazonaws.com/index.html"""

import csv
import gzip
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parent.parent / "src/taxonomy/data/products.csv"
LEAST = 20
TO_SI = {"inches": 0.0254, "pounds": 0.45359237}
COLUMNS = ["product_type", "products", "height_m", "length_m", "mass_kg", "materials"]


def si(value: dict[str, Any]) -> float:
    n = value["normalized_value"]
    return float(n["value"]) * TO_SI[n["unit"]]


def main(folder: str) -> None:
    seen: set[str] = set()
    sizes: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
    materials: dict[str, Counter[str]] = defaultdict(Counter)
    for path in sorted(Path(folder).rglob("listings_*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as lines:
            for line in lines:
                item = json.loads(line)
                if item["item_id"] in seen:  # one product is listed again in each country
                    continue
                seen.add(item["item_id"])
                size, weight = item.get("item_dimensions") or {}, item.get("item_weight")
                if not weight or not {"height", "width", "length"} <= size.keys():
                    continue
                kind = item["product_type"][0]["value"].lower().replace("_", " ")
                found = (si(size["height"]), max(si(size["width"]), si(size["length"])), si(weight[0]))
                if min(found) <= 0:
                    continue
                sizes[kind].append(found)
                said = {m["value"].lower() for m in item.get("material") or [] if m["language_tag"].startswith("en")}
                materials[kind].update(said)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        for kind, rows in sorted(sizes.items()):
            if len(rows) >= LEAST:
                middle = [f"{statistics.median(r[i] for r in rows):.3g}" for i in range(3)]
                # A tenth of the products must say it: "stone" on a chair is a colour or a brand's name.
                common = [m for m, n in materials[kind].most_common(6) if n >= len(rows) / 10]
                w.writerow([kind, len(rows), *middle, "|".join(common)])


if __name__ == "__main__":
    main(sys.argv[1])
