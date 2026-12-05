"""Pace Hub API calls without changing sampling policy, credentials or client transport."""

import threading
import time
from contextlib import contextmanager

from huggingface_hub import get_session


class Pacer:
    def __init__(self, per_minute=80, *, clock=time.monotonic, sleep=time.sleep):
        if not 1 <= per_minute <= 80:
            raise ValueError("Anonymous preview API pacing must be 1..80 requests/minute")
        self.interval, self.clock, self.sleep = 60 / per_minute, clock, sleep
        self.next_slot = 0
        self.lock = threading.Lock()

    def __call__(self, request):
        with self.lock:
            now = self.clock()
            wait = max(0, self.next_slot - now)
            self.next_slot = max(now, self.next_slot) + self.interval
        if wait:
            self.sleep(wait)


@contextmanager
def paced_requests():
    client = get_session()
    pacer = Pacer()
    hooks = client.event_hooks["request"]
    hooks.append(pacer)
    try:
        yield
    finally:
        if pacer in hooks:
            hooks.remove(pacer)
