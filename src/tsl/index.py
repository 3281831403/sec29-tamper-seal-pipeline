"""A question starts at one crate, so the table keeps that crate's
regions with the aggregates a question needs.

``build`` folds admitted readings into, per crate and region, the number of
opened seals and the deepest age among them, while also keeping the region's
seal ids in arrival order.  ``serialize`` writes a compact, deterministic
payload: crate names, region names and one small tuple per reading.  The
groups and aggregates are rebuilt on load, so the bytes carry no redundant
index.
"""

from __future__ import annotations

import json

from . import STATES, Tally

_MAGIC = "TS2"


def _fold(records):
    """Derive groups, per-region aggregates and crate keys from records."""
    groups = {}
    agg = {}
    for record in records:
        unit = groups.setdefault(record["crate"], {}).setdefault(record["region"], [])
        unit.append(record["id"])
        slot = agg.setdefault(record["crate"], {}).setdefault(record["region"], [0, 0])
        if record["state"] == "opened":
            slot[0] += 1
            if record["age"] > slot[1]:
                slot[1] = record["age"]
    return groups, agg, sorted(groups)


def build(records, tally=None):
    """Group admitted readings by crate, then by region."""
    tally = Tally() if tally is None else tally
    groups, agg, keys = _fold(records)
    tally.charge(2 * len(records))
    tally.charge(sum(len(units) for units in groups.values()))
    return {
        "records": list(records),
        "groups": groups,
        "agg": agg,
        "keys": keys,
    }


def serialize(index, tally=None):
    """Write the table out as compact, deterministic bytes."""
    tally = Tally() if tally is None else tally
    names = index["keys"]
    place = {name: position for position, name in enumerate(names)}
    units = sorted({unit for units_of in index["groups"].values() for unit in units_of})
    unit_place = {name: position for position, name in enumerate(units)}
    rows = []
    for record in index["records"]:
        tally.charge(1)
        rows.append(
            [
                place[record["crate"]],
                unit_place[record["region"]],
                record["seal"],
                record["age"],
                STATES.index(record["state"]),
            ]
        )
    payload = {"m": _MAGIC, "k": names, "u": units, "r": rows}
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    names = list(payload["k"])
    units = list(payload["u"])
    records = []
    for position, packed in enumerate(payload["r"]):
        crate_slot, unit_slot, seal, age, state = packed
        records.append(
            {
                "id": position,
                # Stamps and claims are not part of the compact payload; the
                # outcome they decide is carried directly as the state.
                "crate": names[crate_slot],
                "region": units[unit_slot],
                "seal": int(seal),
                "stamp": "",
                "age": int(age),
                "claim": "",
                "state": STATES[state],
            }
        )
    groups, agg, keys = _fold(records)
    return {
        "records": records,
        "groups": groups,
        "agg": agg,
        "keys": keys,
    }
