import threading
import time
from collections import deque


class EventLog:
    def __init__(self, limit=3000):
        self._items = deque(maxlen=limit)
        self._counter = 0
        self._lock = threading.Lock()

    def push(self, kind, message):
        with self._lock:
            self._counter += 1
            self._items.append(
                {"n": self._counter, "time": time.strftime("%H:%M:%S"), "kind": kind, "message": message}
            )
            return self._counter

    def since(self, last):
        with self._lock:
            items = [item for item in self._items if item["n"] > last]
            return items, self._counter

    def clear(self):
        with self._lock:
            self._items.clear()
