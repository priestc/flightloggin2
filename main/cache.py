"""
Django's file cache, with its clean-up throttled.

FileBasedCache checks whether it is over MAX_ENTRIES on every set() by listing
every file in the cache folder. With tens of thousands of entries that listing
takes about a quarter of a second, so each write cost far more than the work it
saved. Here the check runs at most once every CULL_EVERY seconds per process;
between checks the folder can overshoot MAX_ENTRIES by however many entries
were written in that time, which is harmless.
"""
import threading
import time

from django.core.cache.backends.filebased import FileBasedCache

CULL_EVERY = 60.0

# Django makes a cache object per thread, so keep the time per process.
_lock = threading.Lock()
_last_cull = {}


class ThrottledCullFileCache(FileBasedCache):
    def _cull(self):
        now = time.monotonic()
        with _lock:
            last = _last_cull.get(self._dir)
            if last is not None and now - last < CULL_EVERY:
                return
            _last_cull[self._dir] = now
        super()._cull()
