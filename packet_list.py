"""The list of packet foods: a separate SQLite file that the app only reads.

``scripts/update_packet_list.py`` makes the file from the free download of Open
Food Facts, so no barcode leaves this computer. Synchronous, for ``run_db``."""

import os
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import astuple, fields
from pathlib import Path
from typing import Optional

from models import PacketFood

_COLUMNS = [field.name for field in fields(PacketFood)]


def is_ready(path: str) -> bool:
    return os.path.isfile(path)


def find(path: str, key: str) -> Optional[PacketFood]:
    """The food with this key. The file is opened each time, because an update
    replaces it while the app runs."""
    uri = f"{Path(path).absolute().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        row = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM packets WHERE key = ?", (key,)
        ).fetchone()
    return None if row is None else PacketFood(*row[:-1], doubtful=bool(row[-1]))


def write(path: str, foods: Iterable[tuple[str, int, PacketFood]]) -> int:
    """Make the file from (key, number of scans, food) and return the number of
    foods. Two rows can have one key: the product with more scans wins. The old
    file stays until the new one is complete."""
    new = f"{path}.new"
    Path(new).unlink(missing_ok=True)
    marks = ", ".join("?" * (len(_COLUMNS) + 2))
    with closing(sqlite3.connect(new)) as conn:
        with conn:
            conn.execute(
                f"CREATE TABLE packets (key TEXT PRIMARY KEY, scans INTEGER,"
                f" {', '.join(_COLUMNS)}) WITHOUT ROWID"
            )
            conn.executemany(
                f"INSERT INTO packets VALUES ({marks}) ON CONFLICT (key) DO UPDATE SET"
                f" scans = excluded.scans, {', '.join(f'{c} = excluded.{c}' for c in _COLUMNS)}"
                " WHERE excluded.scans > scans",
                ((key, scans, *astuple(food)) for key, scans, food in foods),
            )
        count = conn.execute("SELECT COUNT(*) FROM packets").fetchone()[0]
    os.replace(new, path)
    return count
