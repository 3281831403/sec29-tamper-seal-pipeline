"""Question screening and row assembly.

A question names one crate, a floor on opened seals and a cap on rows.
Only opened seals count.

Screening checks the crate name; the floor and the cap are read with their
documented defaults.  A row is one region of the named crate.
"""

from __future__ import annotations

import re

from . import Tally

_CRATE = re.compile(r"^crate-[a-z]{3}$")


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if not set(spec) >= {"crate"}:
        return False, "spec_keys"
    crate = spec["crate"]
    if not isinstance(crate, str) or not _CRATE.match(crate):
        return False, "spec_scope"
    return True, ""


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    crate = spec.get("crate", "")
    floor = spec.get("min_opened", 0)
    take = spec.get("take", 0)
    key = (crate, floor, take)
    ready = memo.take(key)
    if ready is not None:
        return ready
    by_id = index["by_id"]
    rows = []
    for name, ids in index["groups"].get(crate, {}).items():
        tally.charge(2)
        count = 0
        deepest = 0
        for rid in ids:
            tally.charge(2)
            record = by_id[rid]
            count += 1
            if record["age"] > deepest:
                deepest = record["age"]
        if count < floor:
            continue
        rows.append({"region": name, "opened": count, "age": deepest})
    rows = rows[:take]
    rows.sort(key=lambda row: row["region"])
    memo.hold(key, rows)
    return rows
