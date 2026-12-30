"""Import of TradingView's "List of trades" CSV export. Standard library only.

TradingView renames columns between releases and appends the currency to money columns, so columns are
matched by meaning. A file without the required columns is rejected with the missing names.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

MAX_ROWS = 50_000


class UnsupportedCsv(ValueError):
    pass


@dataclass(frozen=True)
class ImportedTrade:
    number: int
    direction: str
    entry_time: datetime
    exit_time: datetime
    entry_price: Decimal
    exit_price: Decimal
    quantity: Decimal
    net_profit: Decimal


@dataclass(frozen=True)
class ImportedBacktest:
    trades: list[ImportedTrade]
    currency: str | None
    open_trades_skipped: int


_COLUMNS = {
    "number": r"^trade (#|number|no\.?)$",
    "type": r"^type$",
    "time": r"^date(/| and )time$",
    "price": r"^price( [a-z]{3,5})?$",
    "quantity": r"^(contracts|quantity|qty|(position )?size \(qty\))$",
    "profit": r"^(net )?(profit|p&l|pnl)( [a-z]{3,5})?$",
}
_TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d")


def _number(text: str, row: int) -> Decimal:
    cleaned = text.replace(",", "").replace("\u2212", "-").replace("\u00a0", "").strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise UnsupportedCsv(f"Row {row}: {text!r} is not a number") from None
    if not value.is_finite():
        raise UnsupportedCsv(f"Row {row}: {text!r} is not a number")
    return value


def _time(text: str, row: int) -> datetime:
    for pattern in _TIME_FORMATS:
        try:
            return datetime.strptime(text.strip(), pattern)
        except ValueError:
            continue
    raise UnsupportedCsv(f"Row {row}: {text!r} is not a supported date")


def parse_trades_csv(content: str) -> ImportedBacktest:
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    headers = [header for header in (reader.fieldnames or []) if header]
    columns: dict[str, str] = {}
    for key, pattern in _COLUMNS.items():
        header = next((h for h in headers if re.match(pattern, h.strip().lower())), None)
        if header:
            columns[key] = header
    missing = sorted(set(_COLUMNS) - set(columns))
    if missing:
        raise UnsupportedCsv(
            "This is not a supported TradingView 'List of trades' export. Missing columns: "
            + ", ".join(missing)
        )
    currency = re.search(r"\b([A-Z]{3,5})$", columns["profit"].strip())

    halves: dict[int, dict[str, dict]] = {}
    for row, record in enumerate(reader, start=2):
        if row > MAX_ROWS:
            raise UnsupportedCsv(f"The file has more than {MAX_ROWS} rows")
        if not any((value or "").strip() for value in record.values() if isinstance(value, str)):
            continue
        kind = (record[columns["type"]] or "").strip().lower()
        match = re.match(r"^(entry|exit) (long|short)$", kind)
        if not match:
            raise UnsupportedCsv(f"Row {row}: unknown trade type {kind!r}")
        number = int(_number(record[columns["number"]] or "", row))
        leg = halves.setdefault(number, {})
        if match[1] in leg:
            raise UnsupportedCsv(f"Row {row}: trade {number} has two {match[1]} rows")
        leg[match[1]] = {"record": record, "direction": match[2].upper(), "row": row}

    trades, skipped = [], 0
    for number, legs in sorted(halves.items()):
        exit_price = (legs.get("exit", {}).get("record", {}) or {}).get(columns["price"], "")
        if "entry" not in legs or "exit" not in legs or not (exit_price or "").strip():
            skipped += 1  # A position still open when the report was exported.
            continue
        entry, closing = legs["entry"], legs["exit"]

        def read(leg: dict, key: str) -> Decimal:
            return _number(leg["record"][columns[key]] or "", leg["row"])

        trades.append(
            ImportedTrade(
                number=number,
                direction=entry["direction"],
                entry_time=_time(entry["record"][columns["time"]] or "", entry["row"]),
                exit_time=_time(closing["record"][columns["time"]] or "", closing["row"]),
                entry_price=read(entry, "price"),
                exit_price=read(closing, "price"),
                quantity=read(entry, "quantity"),
                net_profit=read(closing, "profit"),
            )
        )
    if not trades:
        raise UnsupportedCsv("The file contains no closed trades")
    return ImportedBacktest(trades, currency[1] if currency else None, skipped)
