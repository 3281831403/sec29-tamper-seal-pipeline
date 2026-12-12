"""Question screening and row assembly.

A question names one crate, a floor on opened seals and a cap on rows.
Only opened seals count.

Screening checks the question's exact shape, the crate name and the
documented ranges for the floor and the cap.  A row is one region of the
named crate, ranked by opened count, then depth, then name.
"""

from __future__ import annotations

import re

from . import Tally

_CRATE = re.compile(r"^crate-[a-z]{3}$")

_MAX_FLOOR = 3
_MAX_TAKE = 8
_KEYS = frozenset(("crate", "min_opened", "take"))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if set(spec) != _KEYS:
        return False, "spec_keys"
    crate = spec["crate"]
    if not isinstance(crate, str) or not _CRATE.match(crate):
        return False, "spec_scope"
    if not _is_int(spec["min_opened"]) or not 0 <= spec["min_opened"] <= _MAX_FLOOR:
        return False, "spec_floor"
    if not _is_int(spec["take"]) or not 1 <= spec["take"] <= _MAX_TAKE:
        return False, "spec_take"
    return True, ""


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    crate = spec["crate"]
    floor = spec["min_opened"]
    take = spec["take"]
    key = (crate, floor, take)
    ready = memo.take(key)
    if ready is not None:
        return ready
    rows = []
    for name, slot in index["agg"].get(crate, {}).items():
        tally.charge(1)
        opened, age = slot
        if opened < floor:
            continue
        rows.append({"region": name, "opened": opened, "age": age})
    rows.sort(key=lambda row: (-row["opened"], -row["age"], row["region"]))
    rows = rows[:take]
    tally.charge(len(rows))
    memo.hold(key, rows)
    return rows
