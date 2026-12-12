"""A question starts at one crate, so the table keeps that crate's
regions and, under each region, the seal ids in arrival order.

The packed form is a compact, byte-stable document: crate names and region
names are interned into sorted tables and each reading becomes a flat tuple.
The per-crate, per-region id lists are rebuilt from the tuples on reading, so
they cost no bytes on the wire.
"""

from __future__ import annotations

import json

from . import STATES, Tally

_MAGIC = "TS1"


def build(records, tally=None):
    """Group admitted readings by crate, then by region."""
    tally = Tally() if tally is None else tally
    groups = {}
    for record in records:
        tally.charge(1)
        buckets = groups.setdefault(record["crate"], {})
        ids = buckets.setdefault(record["region"], [])
        ids.append(record["id"])
    return {
        "records": list(records),
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
    }


def serialize(index, tally=None):
    """Write the table out as deterministic bytes."""
    tally = Tally() if tally is None else tally
    names = index["keys"]
    place = {name: position for position, name in enumerate(names)}
    regions = sorted({record["region"] for record in index["records"]})
    region_place = {name: position for position, name in enumerate(regions)}
    rows = []
    for record in index["records"]:
        tally.charge(1)
        rows.append(
            [
                record["id"],
                place[record["crate"]],
                region_place[record["region"]],
                record["seal"],
                record["age"],
                STATES.index(record["state"]),
            ]
        )
    payload = {"m": _MAGIC, "k": names, "u": regions, "r": rows}
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    names = list(payload["k"])
    regions = list(payload["u"])
    records = []
    groups = {}
    for packed in payload["r"]:
        rid, crate_slot, region_slot, seal, age, state_slot = packed
        crate = names[crate_slot]
        unit = regions[region_slot]
        records.append(
            {
                "id": int(rid),
                "crate": crate,
                "region": unit,
                "seal": int(seal),
                "stamp": "",
                "age": int(age),
                "claim": "",
                "state": STATES[state_slot],
            }
        )
        groups.setdefault(crate, {}).setdefault(unit, []).append(int(rid))
    return {
        "records": records,
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
    }
