"""Bounded store for answered row lists.

Keys are the triple a caller asks with.  The shelf keeps at most
``capacity`` answers in arrival order; a capacity of zero stores nothing, so
every question is answered fresh while still being reported as a miss.
Returned answers are copies, so a caller mutating one cannot poison the shelf.
"""

from __future__ import annotations

from collections import OrderedDict


class Memo:
    """A bounded store for assembled answers."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._items = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        if key in self._items:
            self.hits += 1
            return [dict(row) for row in self._items[key]]
        self.misses += 1
        return None

    def hold(self, key, rows):
        if self.capacity <= 0:
            return
        # Keep a private copy so later caller mutations cannot reach the shelf.
        self._items[key] = [dict(row) for row in rows]
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._items)}
