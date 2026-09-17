"""Small thread-safe TTL cache for expensive, deterministic analytics calls."""
from __future__ import annotations

import functools
import threading
import time
from collections import OrderedDict

_lock = threading.Lock()
_caches: list["TTLCache"] = []


class TTLCache:
    def __init__(self, maxsize: int = 256, ttl: float = 600):
        self.maxsize, self.ttl = maxsize, ttl
        self.data: OrderedDict = OrderedDict()

    def get(self, key):
        with _lock:
            hit = self.data.get(key)
            if hit is None:
                return None
            ts, value = hit
            if time.monotonic() - ts > self.ttl:
                self.data.pop(key, None)
                return None
            self.data.move_to_end(key)
            return value

    def set(self, key, value):
        with _lock:
            self.data[key] = (time.monotonic(), value)
            self.data.move_to_end(key)
            while len(self.data) > self.maxsize:
                self.data.popitem(last=False)

    def clear(self):
        with _lock:
            self.data.clear()


def _freeze(v):
    if isinstance(v, (list, tuple, set)):
        return tuple(_freeze(x) for x in v)
    if isinstance(v, dict):
        return tuple(sorted((k, _freeze(x)) for k, x in v.items()))
    return v


def ttl_cached(maxsize: int = 256, ttl: float = 600):
    def deco(fn):
        cache = TTLCache(maxsize, ttl)
        _caches.append(cache)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = (_freeze(args), _freeze(kwargs))
            value = cache.get(key)
            if value is None:
                value = fn(*args, **kwargs)
                cache.set(key, value)
            return value

        wrapper.cache = cache
        return wrapper

    return deco


def clear_all_caches() -> None:
    for c in _caches:
        c.clear()
