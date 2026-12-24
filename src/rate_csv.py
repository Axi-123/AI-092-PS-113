"""Structural checks shared by the grade and transport rate cards."""

import csv
from collections import Counter
from pathlib import Path
from typing import Iterator, TextIO


def rate_rows(
    handle: TextIO, path: Path, required: set[str]
) -> Iterator[tuple[int, dict[str, str]]]:
    reader = csv.reader(handle)
    header = [name.strip().lower() for name in next(reader, [])]
    if not header or "" in header:
        raise ValueError(f"{path}: empty CSV or blank column name")
    repeated = sorted(name for name, count in Counter(header).items() if count > 1)
    if repeated:
        raise ValueError(f"{path}: duplicate column(s): {', '.join(repeated)}")
    missing = required.difference(header)
    if missing:
        raise ValueError(f"{path} missing required columns: {sorted(missing)}")

    for values in reader:
        if not values:
            continue
        if len(values) != len(header):
            raise ValueError(
                f"{path} line {reader.line_num}: expected {len(header)} values, got {len(values)}"
            )
        yield reader.line_num, dict(zip(header, (value.strip() for value in values)))
