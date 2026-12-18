"""Local service timings. Retain no requests, grant data or identifiers."""
from collections import defaultdict, deque
from contextlib import contextmanager
from threading import Lock
import math
import time


class Metrics:
    def __init__(self):
        self.lock = Lock()
        self.data = defaultdict(lambda: deque(maxlen=120))

    @contextmanager
    def measure(self, name):
        start = time.perf_counter()
        failed = True
        try:
            yield
            failed = False
        finally:
            with self.lock:
                self.data[name].append(((time.perf_counter()-start)*1000, failed))

    def view(self):
        with self.lock:
            recent = {name:list(values) for name,values in self.data.items()}
        result = {}
        for name, values in recent.items():
            ms = sorted(round(value, 1) for value,_ in values)
            result[name] = dict(count=len(ms), errors=sum(bad for _,bad in values),
                                last=round(values[-1][0],1), p95=ms[math.ceil(.95*len(ms))-1])
        return result
