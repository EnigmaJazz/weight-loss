#!/usr/bin/env python3
"""Make the list of packet foods from the free download of Open Food Facts.

    .venv/bin/python scripts/update_packet_list.py            # about 1.6 GB, 7 minutes
    .venv/bin/python scripts/update_packet_list.py list.csv.gz

The app uses the new list at once. Run it again each few months."""

import gzip
import sys
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import packet_list  # noqa: E402
import packets  # noqa: E402
from constants import PACKET_LIST_PATH  # noqa: E402
from models import PacketFood  # noqa: E402

URL = "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz"
COUNTRY = "en:united-kingdom"
LEAST = 50_000  # a shorter list means that the download has changed or broke


def uk_foods(source: BinaryIO) -> Iterator[tuple[str, int, PacketFood]]:
    with gzip.open(source, "rt", encoding="utf-8", errors="replace", newline="") as lines:
        header = next(lines).rstrip("\n").split("\t")
        for line in lines:
            if COUNTRY not in line:
                continue
            row = dict(zip(header, line.rstrip("\n").split("\t")))
            if COUNTRY not in row.get("countries_tags", "").split(","):
                continue
            found = packets.read_row(row)
            if found:
                scans = row.get("unique_scans_n", "")
                yield found[0], int(scans) if scans.isdigit() else 0, found[1]


def main() -> None:
    if len(sys.argv) > 1:
        source = open(sys.argv[1], "rb")
    else:
        request = urllib.request.Request(URL, headers={"User-Agent": "packet-list/1.0"})
        source = urllib.request.urlopen(request, timeout=60)
    test = f"{PACKET_LIST_PATH}.test"
    with source:
        count = packet_list.write(test, uk_foods(source))
    if count < LEAST:
        Path(test).unlink()
        sys.exit(f"Only {count} foods, so the old list stays.")
    Path(test).replace(PACKET_LIST_PATH)
    print(f"{count} foods in {PACKET_LIST_PATH}")


if __name__ == "__main__":
    main()
