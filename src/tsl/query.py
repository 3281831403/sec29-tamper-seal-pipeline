"""Question screening and row assembly.

A question names one crate, a floor on opened seals and a cap on rows.
Only opened seals count toward a region; the deepest age among those opened
seals is the region's row age.  Regions that never had an opened seal still
appear when the floor is zero.

Screening checks the exact three-key shape, the crate name, and the integer
ranges of the floor (0..3) and cap (1..8).  A refused question never reaches
the row stage and never moves a counter.
"""

from __future__ import annotations

import re

from . import Tally

_CRATE = re.compile(r"^crate-[a-z]{3}$")

_SPEC_KEYS = frozenset(("crate", "min_opened", "take"))
_MIN_FLOOR, _MAX_FLOOR = 0, 3
_MIN_TAKE, _MAX_TAKE = 1, 8


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if set(spec) != _SPEC_KEYS:
        return False, "spec_keys"
    crate = spec["crate"]
    if not isinstance(crate, str) or not _CRATE.match(crate):
        return False, "spec_scope"
    floor = spec["min_opened"]
    if not isinstance(floor, int) or isinstance(floor, bool):
        return False, "spec_floor"
    if not _MIN_FLOOR <= floor <= _MAX_FLOOR:
        return False, "spec_floor"
    take = spec["take"]
    if not isinstance(take, int) or isinstance(take, bool):
        return False, "spec_take"
    if not _MIN_TAKE <= take <= _MAX_TAKE:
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
        # Defensive copy: a caller that mutates a returned answer must not
        # corrupt what is kept on the shelf.
        return [dict(row) for row in ready]
    by_id = index["by_id"]
    rows = []
    for name, ids in index["groups"].get(crate, {}).items():
        tally.charge(1)
        opened = 0
        deepest = 0
        for rid in ids:
            tally.charge(1)
            record = by_id[rid]
            if record["state"] != "opened":
                continue
            opened += 1
            if record["age"] > deepest:
                deepest = record["age"]
        if opened < floor:
            continue
        rows.append({"region": name, "opened": opened, "age": deepest})
    rows.sort(key=lambda row: (-row["opened"], -row["age"], row["region"]))
    rows = rows[:take]
    memo.hold(key, rows)
    return [dict(row) for row in rows]
