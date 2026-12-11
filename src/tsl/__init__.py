"""Seal inspections from the freight chain, one line per seal reading.

Stages exchange plain dicts; these shapes are the frozen contract:

    Record = {"id": int, "crate": str, "region": str, "seal": int,
              "stamp": str, "age": int, "claim": str, "state": str}
    Row    = {"region": str, "opened": int, "age": int}
    Spec   = {"crate": str, "min_opened": int, "take": int}

A stamp is honest when it is the first eight hex digits of the SHA3-256
of ``tamper-seal/<crate>/<region>/<seal>`` in UTF-8; every other stamp
means the seal was lifted.  The inspection claim is advisory and never
decides a reading.

Every stage charges abstract work units for what it touches; a caller may hand
in a :class:`Tally`, otherwise the stage keeps a throw-away counter.
"""

from __future__ import annotations

__all__ = ["Tally", "STATES", "CLAIMS", "__version__"]

__version__ = "1"

STATES = ("intact", "opened")
CLAIMS = ("intact", "opened")


class Tally:
    """Counts abstract work units charged by the stages that touch a crate."""

    __slots__ = ("units",)

    def __init__(self):
        self.units = 0

    def charge(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.units += amount

    def reset(self):
        self.units = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Tally(units=%d)" % self.units
