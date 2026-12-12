"""Bounded store for answered row lists.

Keys are the triple a caller asks with.  Stored rows are snapshots: a caller
that mutates a returned list can never disturb a later answer.
"""

from __future__ import annotations

from collections import OrderedDict


def _copy_rows(rows):
    return [dict(row) for row in rows]


class Memo:
    """A bounded store for assembled answers."""

    def __init__(self, capacity=8):
        # A capacity of zero is legal and means "hold nothing".
        self.capacity = max(0, int(capacity))
        self._items = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        if self.capacity <= 0 or key not in self._items:
            self.misses += 1
            return None
        self.hits += 1
        self._items.move_to_end(key)
        return _copy_rows(self._items[key])

    def hold(self, key, rows):
        if self.capacity <= 0:
            return
        self._items[key] = _copy_rows(rows)
        self._items.move_to_end(key)
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._items)}
