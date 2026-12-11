"""Public checks for the seal inspection log.

The material is generated deterministically, so a failure is reproducible.
These checks pin what a batch says about itself, what a row looks like, how the
floor trims a row list, that a broken line never reaches the table, and that the
summary keeps its eleven columns.
"""

from __future__ import annotations

import hashlib
import json
import random
import re

from tsl import pipeline

CORPUS = 200
BAD = 10
SEED = 3400

SCOPES = ('crate-abc', 'crate-bra', 'crate-cco', 'crate-dlt', 'crate-emb', 'crate-fln')
UNITS = ('north', 'south', 'east', 'west', 'inland', 'harbor', 'delta', 'ridge')
FLOORS = (0, 1, 2, 3)

ROW_FIELDS = ("region", "opened", "age")

EXPECTED_FIELDS = {
    "accepted",
    "rejected",
    "reject_reasons",
    "records",
    "crates",
    "requests",
    "served",
    "memo_hits",
    "memo_misses",
    "top_crates",
    "version",
}

SCOPE_RE = re.compile("^crate-[a-z]{3}$")
UNIT_RE = re.compile("^[a-z]{3,9}$")
DEC_RE = re.compile("^[0-9]{1,4}$")
DIGEST_RE = re.compile("^[0-9a-f]{8}$")


def honest(crate, region, seal):
    seed = "tamper-seal/%s/%s/%d" % (crate, region, seal)
    return hashlib.sha3_256(seed.encode("utf-8")).hexdigest()[:8]


def make_lines(seed, n):
    rng = random.Random(seed)
    out = []
    for position in range(n):
        crate = SCOPES[position] if position < len(SCOPES) else rng.choice(SCOPES)
        region = rng.choice(UNITS)
        seal = rng.randint(0, 15)
        stamp = honest(crate, region, seal)
        if rng.random() >= 0.55:
            stamp = "".join(rng.choice("0123456789abcdef") for _ in range(8))
        age = rng.randint(1, 2048)
        clean = stamp == honest(crate, region, seal)
        if rng.random() < 0.72:
            claim = "intact" if clean else "opened"
        else:
            claim = "opened" if clean else "intact"
        out.append("/".join([crate, region, str(seal), stamp, str(age), claim]))
    return out


BAD_LINES = ['a/b/c', 'crate-abc/north/1/0a1b2c3d', 'CRATE-ABC/north/1/0a1b2c3d/12/intact', 'crate-abc/NORTH/1/0a1b2c3d/12/intact', 'crate-abc/north/16/0a1b2c3d/12/intact', 'crate-abc/north/1/0a1b2c3d/0/intact', 'crate-abc/north/1/0A1B2C3D/12/intact', 'crate-abc/north/1/0a1b2c3d/12/', 'crate-abc/north//0a1b2c3d/12/intact', '']


def bad_lines():
    return list(BAD_LINES)


def parse_reference(lines):
    records = []
    for line in lines:
        parts = line.strip().split("/")
        if len(parts) != 6:
            continue
        crate, region, seal_text, stamp, age_text, claim = parts
        if not SCOPE_RE.match(crate) or not UNIT_RE.match(region):
            continue
        if not DEC_RE.match(seal_text) or not DEC_RE.match(age_text):
            continue
        seal, age = int(seal_text), int(age_text)
        if seal > 15 or not 1 <= age <= 2048:
            continue
        if not DIGEST_RE.match(stamp):
            continue
        if claim not in ("intact", "opened"):
            continue
        records.append(
            {
                "id": len(records),
                "crate": crate,
                "region": region,
                "seal": seal,
                "age": age,
                "claim": claim,
                "state": "intact" if stamp == honest(crate, region, seal) else "opened",
            }
        )
    return records


def rank(row):
    return (-row["opened"], -row["age"], row["region"])


def reference_rows(records, spec):
    slots = {}
    for record in records:
        if record["crate"] != spec["crate"]:
            continue
        slot = slots.setdefault(record["region"], {"opened": 0, "age": 0})
        if record["state"] != "opened":
            continue
        slot["opened"] += 1
        if record["age"] > slot["age"]:
            slot["age"] = record["age"]
    rows = [
        {"region": name, "opened": slot["opened"], "age": slot["age"]}
        for name, slot in slots.items()
        if slot["opened"] >= spec["min_opened"]
    ]
    rows.sort(key=rank)
    return rows[: spec["take"]]


def spec_at(crate, floor, take):
    return {"crate": crate, "min_opened": floor, "take": take}


def test_counts_and_reasons():
    lines = make_lines(SEED + 11, CORPUS - BAD) + bad_lines()
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == CORPUS - BAD
    assert report["rejected"] == BAD
    assert report["records"] == CORPUS - BAD
    assert sum(report["reject_reasons"].values()) == BAD


def test_row_shape_and_ranking():
    lines = make_lines(SEED + 12, CORPUS)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    spec = spec_at(SCOPES[0], 1, 5)
    answer = pipeline.ask(state, spec)
    assert answer["ok"] is True
    rows = answer["rows"]
    assert isinstance(rows, list)
    assert rows
    assert len(rows) <= 5
    for row in rows:
        assert set(row) == set(ROW_FIELDS)
        assert isinstance(row["opened"], int) and not isinstance(row["opened"], bool)
        assert isinstance(row["age"], int)
        assert row["opened"] >= 1
        assert row["age"] >= 1
    assert [tuple(row[field] for field in ROW_FIELDS) for row in rows] == [
        tuple(row[field] for field in ROW_FIELDS) for row in reference_rows(reference, spec)
    ]
    order = [rank(row) for row in rows]
    assert order == sorted(order)


def test_floor_trims_rows():
    lines = make_lines(SEED + 13, CORPUS)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    for floor in FLOORS:
        spec = spec_at(SCOPES[1], floor, min(12, 8))
        got = pipeline.ask(state, spec)["rows"]
        assert got == reference_rows(reference, spec), floor
        assert all(row["opened"] >= floor for row in got), floor


def test_broken_lines_never_reach_table():
    good = make_lines(SEED + 14, 32)
    lines = good[:16] + bad_lines() + good[16:]
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == 32
    assert report["rejected"] == BAD
    assert report["records"] == 32
    assert len(state["index"]["records"]) == 32


def test_summary_columns_and_text():
    lines = make_lines(SEED + 15, 64)
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["accepted"] == 64
    assert isinstance(report["top_crates"], list)
    assert len(report["top_crates"]) <= 3
    assert json.loads(pipeline.text(state)) == report
