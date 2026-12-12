"""Intake for the seal inspection log.

Six fields separated by a slash: the crate, the freight region, the
seal serial, the eight hex digit stamp, how many hours the seal had
been closed, and what the inspection claims happened.

A line is taken whole or refused under the first rule it broke; a refused line
never reaches the table.  Each line costs one unit, each admitted reading two
more.
"""

from __future__ import annotations

import hashlib
import re

from . import CLAIMS, Tally

_CRATE = re.compile(r"^crate-[a-z]{3}$")
_REGION = re.compile(r"^[a-z]{3,9}$")
_DEC = re.compile(r"^[0-9]{1,4}$")
_STAMP = re.compile(r"^[0-9a-f]{8}$")


def honest(crate, region, seal):
    """The stamp a clean freight region leaves behind."""
    seed = "tamper-seal/%s/%s/%d" % (crate, region, seal)
    return hashlib.sha3_256(seed.encode("utf-8")).hexdigest()[:8]


def read(lines, tally=None):
    """Split raw lines into records; returns ``(records, refused)``."""
    tally = Tally() if tally is None else tally
    records = []
    refused = {}

    def refuse(code):
        refused[code] = refused.get(code, 0) + 1

    for line in lines:
        tally.charge(1)
        parts = line.strip().split("/")
        if len(parts) != 6:
            refuse("bad_shape")
            continue
        crate, region, seal_text, stamp, age_text, claim = parts
        if not _CRATE.match(crate):
            refuse("bad_crate")
            continue
        if not _REGION.match(region):
            refuse("bad_region")
            continue
        if not _DEC.match(seal_text):
            refuse("bad_seal")
            continue
        seal = int(seal_text)
        if seal > 15:
            refuse("bad_seal")
            continue
        if not _DEC.match(age_text):
            refuse("bad_age")
            continue
        age = int(age_text)
        if age < 1 or age > 2048:
            refuse("bad_age")
            continue
        if not _STAMP.match(stamp):
            refuse("bad_stamp")
            continue
        if claim not in CLAIMS:
            refuse("bad_claim")
            continue
        # The claim is advisory: the factory stamp decides the state.
        state = "intact" if stamp == honest(crate, region, seal) else "opened"
        tally.charge(2)
        records.append(
            {
                "id": len(records),
                "crate": crate,
                "region": region,
                "seal": seal,
                "stamp": stamp,
                "age": age,
                "claim": claim,
                "state": state,
            }
        )
    return records, refused
