"""TMS adapter. One shared request budget and stable keys for retried writes."""
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import quote
import httpx

BASE_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
request_key = ContextVar("tms_request_key", default=None)


@contextmanager
def using_key(key):
    token = request_key.set(key)
    try:
        yield
    finally:
        request_key.reset(token)


class TmsError(Exception):
    pass


class Tms:
    def __init__(self):
        self.times = {}
        self.lock = threading.Lock()

    @property
    def configured(self):
        return bool(request_key.get() or os.getenv("TMS_API_KEY"))

    def budget(self):
        key = request_key.get() or os.getenv("TMS_API_KEY")
        while True:
            with self.lock:
                times = self.times.setdefault(key, deque())
                t = time.monotonic()
                while times and t - times[0] >= 60:
                    times.popleft()
                if len(times) < 29:
                    times.append(t)
                    return
                delay = max(0.05, 60 - (t - times[0]))
            time.sleep(delay)

    def request(self, method, path, payload=None, key=None):
        if not self.configured:
            raise TmsError("TMS is not configured")
        headers = {"Authorization": "Bearer " + (request_key.get() or os.environ["TMS_API_KEY"])}
        if key:
            headers["Idempotency-Key"] = key
        for attempt in range(4):
            self.budget()
            try:
                r = httpx.request(method, BASE_URL + path, headers=headers, json=payload, timeout=25)
            except httpx.RequestError:
                if attempt == 3:
                    raise TmsError("TMS connection failed") from None
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == 3:
                    raise TmsError(f"TMS temporarily unavailable ({r.status_code})")
                try:
                    delay = float(r.headers.get("Retry-After", 2 ** attempt))
                except ValueError:
                    delay = 2 ** attempt
                time.sleep(max(0, delay))
                continue
            if r.is_error:
                raise TmsError(f"TMS rejected the request ({r.status_code})")
            return r.json() if r.content else {}
        raise TmsError("TMS request failed")

    def shipment(self, awb):
        return self.request("GET", "/v1/shipments/" + quote(awb, safe=""))

    def write(self, awb, kind, payload, key):
        return self.request("POST", f"/v1/shipments/{quote(awb, safe='')}/{kind}", payload, key)

    def pincode(self, pin):
        return self.request("GET", "/v1/pincodes/" + quote(pin, safe=""))

    def page(self, page):
        return self.request("GET", f"/v1/ndr?status=open&page={page}&per_page=50")

    def for_awb(self, awb):
        return self.request("GET", "/v1/ndr?awb=" + quote(awb, safe=""))


tms = Tms()
