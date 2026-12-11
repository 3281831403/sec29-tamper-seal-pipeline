"""Print every counted target beside its limit for this repository.

Usage, from the repository root::

    python tools/bench.py

The material is generated here, so a reading moves only when the implementation
moves.  One line per target: value, comparison, limit, verdict.  The last line
repeats the readings as JSON.
"""

from __future__ import annotations

import hashlib
import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tsl import Tally, cache, index, pipeline, query  # noqa: E402

CORPUS = 200
BAD = 10
QUERIES = 24
CAPACITY = 8

LARGE_CORPUS = 2000
LARGE_BAD = 100
LARGE_QUERIES = 240

ACCEPTED = CORPUS - BAD
LARGE_ACCEPTED = LARGE_CORPUS - LARGE_BAD

SCOPES = ('crate-abc', 'crate-bra', 'crate-cco', 'crate-dlt', 'crate-emb', 'crate-fln')
UNITS = ('north', 'south', 'east', 'west', 'inland', 'harbor', 'delta', 'ridge')
FLOORS = (0, 1, 2, 3)
TAKES = (1, 2, 3, 4, 6)
CAPACITIES = (0, 1, 2, 8)

CODES = ('bad_shape', 'bad_crate', 'bad_region', 'bad_seal', 'bad_age', 'bad_stamp', 'bad_claim')
SCOPE_KEY = "crates"
TOPS = "top_crates"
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

LIMITS = {'bytes': 4932, 'intake': 1008, 'large': 76726, 'peak': 1218983, 'take1': 662, 'units': 1032}

SEED = 3400

BAD_LINES = ['a/b/c', 'crate-abc/north/1/0a1b2c3d', 'CRATE-ABC/north/1/0a1b2c3d/12/intact', 'crate-abc/NORTH/1/0a1b2c3d/12/intact', 'crate-abc/north/16/0a1b2c3d/12/intact', 'crate-abc/north/1/0a1b2c3d/0/intact', 'crate-abc/north/1/0A1B2C3D/12/intact', 'crate-abc/north/1/0a1b2c3d/12/', 'crate-abc/north//0a1b2c3d/12/intact', '']

MALFORMED = ['a/b/c', '', '   ', 'crate-abc/north/1/0a1b2c3d', 'crate-abc/north/1/0a1b2c3d/12/intact/x', 'CRATE-ABC/north/1/0a1b2c3d/12/intact', '/north/1/0a1b2c3d/12/intact', 'crate-abc/NORTH/1/0a1b2c3d/12/intact', 'crate-abc/1north/1/0a1b2c3d/12/intact', 'crate-abc/north/16/0a1b2c3d/12/intact', 'crate-abc/north/-1/0a1b2c3d/12/intact', 'crate-abc/north/١٢/0a1b2c3d/12/intact', 'crate-abc/north//0a1b2c3d/12/intact', 'crate-abc/north/1/0a1b2c3d/0/intact', 'crate-abc/north/1/0a1b2c3d/2049/intact', 'crate-abc/north/1/0a1b2c3d/١٢/intact', 'crate-abc/north/1/0a1b2c3d/ 12/intact', 'crate-abc/north/1/0A1B2C3D/12/intact', 'crate-abc/north/1/0a1b2c3/12/intact', 'crate-abc/north/1/0a1b2c3d0/12/intact', 'crate-abc/north/1/0a1b2c3d/12/', 'crate-abc/north/1/0a1b2c3d/12/clean', 'crate-abc/north/1/0a1b2c3d/12/intact.', 'crate-abc/north//0a1b2c3d/12/intact']


def honest(crate, region, seal):
    seed = "tamper-seal/%s/%s/%d" % (crate, region, seal)
    return hashlib.sha3_256(seed.encode("utf-8")).hexdigest()[:8]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split("/")
        if len(parts) != 6:
            continue
        crate, region, seal_text, stamp, age_text, claim = parts
        if not SCOPE_RE.match(crate):
            continue
        if not UNIT_RE.match(region):
            continue
        if not DEC_RE.match(seal_text):
            continue
        seal = int(seal_text)
        if seal < 0 or seal > 15:
            continue
        if not DEC_RE.match(age_text):
            continue
        age = int(age_text)
        if age < 1 or age > 2048:
            continue
        if not DIGEST_RE.match(stamp):
            continue
        if claim not in ("intact", "opened"):
            continue
        healthy = "intact" if stamp == honest(crate, region, seal) else "opened"
        records.append(
            {
                "id": len(records),
                "crate": crate,
                "region": region,
                "seal": seal,
                "stamp": stamp,
                "age": age,
                "claim": claim,
                "state": healthy,
            }
        )
    return records


def rank(row):
    return (-row["opened"], -row["age"], row["region"])


def scope_of(records):
    return len({record["crate"] for record in records})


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


def top_of(records):
    counts = {}
    for record in records:
        if record["state"] != "opened":
            continue
        counts[record["crate"]] = counts.get(record["crate"], 0) + 1
    return sorted(counts, key=lambda name: (-counts[name], name))[:3]


def spec_at(crate, floor, take):
    return {"crate": crate, "min_opened": floor, "take": take}


def make_specs(seed, n, take=None):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        out.append(
            spec_at(
                rng.choice(SCOPES),
                rng.choice(FLOORS),
                take if take is not None else rng.choice(TAKES),
            )
        )
    return out


def f1(got, want):
    got_items = {tuple(row[field] for field in ROW_FIELDS) for row in got}
    want_items = {tuple(row[field] for field in ROW_FIELDS) for row in want}
    if not want_items:
        return 1.0 if not got_items else 0.0
    if not got_items:
        return 0.0
    common = len(got_items & want_items)
    if not common:
        return 0.0
    precision = common / len(got_items)
    recall = common / len(want_items)
    return 2 * precision * recall / (precision + recall)


BAD_SPECS = [
    "not a question",
    None,
    9,
    {},
    {"crate": SCOPES[0], "min_opened": 1},
    {"crate": SCOPES[0], "min_opened": 1, "take": 3, "extra": 1},
    {"crate": "", "min_opened": 1, "take": 3},
    {"min_opened": 1, "take": 3},
    {"crate": SCOPES[0].upper(), "min_opened": 1, "take": 3},
    {"crate": SCOPES[0], "min_opened": -1, "take": 3},
    {"crate": SCOPES[0], "min_opened": 3 + 1, "take": 3},
    {"crate": SCOPES[0], "min_opened": 1, "take": 0},
    {"crate": SCOPES[0], "min_opened": 1, "take": 8 + 1},
    {"crate": SCOPES[0], "min_opened": True, "take": 3},
]


def bad_lines():
    return list(BAD_LINES)


def malformed_24():
    return list(MALFORMED)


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


def batch_with_rejects(seed, total, bad):
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = (bad_lines() * (bad // len(bad_lines()) + 1))[:bad]
    return good[:half] + noisy + good[half:]


def readings():
    out = []
    lines = batch_with_rejects(SEED + 21, CORPUS, BAD)
    reference = parse_reference(lines)

    tally = Tally()
    state = pipeline.open_batch(lines, capacity=CAPACITY, tally=tally)
    out.append(("intake units", tally.units, "<=", LIMITS["intake"]))
    report = pipeline.summary(state)
    out.append(("accepted lines", report["accepted"], "==", ACCEPTED))
    out.append(("rejected lines", report["rejected"], "==", BAD))
    out.append(("summary keys", len(report), "==", len(EXPECTED_FIELDS)))
    data = index.serialize(state["index"])
    out.append(("payload bytes", len(data), "<=", LIMITS["bytes"]))
    out.append(("same payload", 1 if index.serialize(state["index"]) == data else 0, "==", 1))

    asked = pipeline.open_batch(lines, capacity=CAPACITY)
    scores = []
    for spec in make_specs(SEED + 31, QUERIES):
        scores.append(f1(pipeline.ask(asked, spec)["rows"], reference_rows(reference, spec)))
    out.append(("mean overlap", round(sum(scores) / len(scores), 4), ">=", 0.95))
    out.append(("question units", asked["tally"].units, "<=", LIMITS["units"]))

    tight = pipeline.open_batch(lines, capacity=CAPACITY)
    tight_scores = []
    for spec in make_specs(SEED + 32, QUERIES, take=1):
        tight_scores.append(f1(pipeline.ask(tight, spec)["rows"], reference_rows(reference, spec)))
    out.append(("take1 units", tight["tally"].units, "<=", LIMITS["take1"]))
    out.append(("take1 overlap", round(sum(tight_scores) / len(tight_scores), 4), ">=", 0.95))

    warm = pipeline.open_batch(lines, capacity=CAPACITY)
    warm_specs = [
        spec_at(SCOPES[position % 3], FLOORS[position % len(FLOORS)], 5)
        for position in range(max(1, CAPACITY - 1))
    ]
    before = warm["tally"].units
    first = [pipeline.ask(warm, spec)["rows"] for spec in warm_specs]
    first_cost = warm["tally"].units - before
    before = warm["tally"].units
    second = [pipeline.ask(warm, spec)["rows"] for spec in warm_specs]
    second_cost = warm["tally"].units - before
    out.append(
        ("warm ratio", round(0.0 if not first_cost else second_cost / first_cost, 3), "<=", 0.05)
    )
    wrong = sum(
        1
        for spec, rows in zip(warm_specs, second)
        if rows != reference_rows(reference, spec)
    )
    out.append(("warm mismatch", wrong + (0 if first == second else 1), "==", 0))

    large_lines = batch_with_rejects(SEED + 71, LARGE_CORPUS, LARGE_BAD)
    large_reference = parse_reference(large_lines)
    large = pipeline.open_batch(large_lines, capacity=CAPACITY)
    large_scores = []
    for spec in make_specs(SEED + 201, LARGE_QUERIES):
        large_scores.append(
            f1(pipeline.ask(large, spec)["rows"], reference_rows(large_reference, spec))
        )
    out.append(("tenfold overlap", round(sum(large_scores) / len(large_scores), 4), ">=", 0.95))
    out.append(("tenfold units", large["tally"].units, "<=", LIMITS["large"]))

    memory_lines = batch_with_rejects(SEED + 72, LARGE_CORPUS, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.open_batch(memory_lines, capacity=CAPACITY)
    for spec in make_specs(SEED + 202, 100):
        pipeline.ask(memory_state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("tenfold peak", peak, "<=", LIMITS["peak"]))

    faulty = pipeline.open_batch(bad_lines())
    out.append(("faulty refused", pipeline.summary(faulty)["rejected"], "==", BAD))

    probe = pipeline.open_batch(make_lines(SEED + 22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS[:12]:
        try:
            answer = pipeline.ask(probe, spec)
            if answer.get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("invalid accepted", leaked, "==", 0))

    one = pipeline.open_batch(make_lines(SEED + 23, CORPUS), capacity=CAPACITY)
    two = pipeline.open_batch(make_lines(SEED + 23, CORPUS), capacity=CAPACITY)
    out.append(("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0, "==", 1))

    restored = index.deserialize(data)
    mismatch = 0
    for spec in make_specs(SEED + 33, 6):
        if query.run(restored, cache.Memo(4), spec) != reference_rows(reference, spec):
            mismatch += 1
    out.append(("roundtrip mismatch", mismatch, "==", 0))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    try:
        measured = readings()
    except Exception as exc:  # pragma: no cover - a shipped build may raise
        print("measurement failed: %r" % (exc,))
        return 1
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit), "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
