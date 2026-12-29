import atexit
import hashlib
import json
import math
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Union

VERSION = "1.0.1"
EVENTS = "https://api.seenlab.io/api/t/events"
MAX_QUEUE = 1000
MAX_BATCH = 50

CustomerId = Union[str, int]


def _certificates() -> ssl.SSLContext:
    """Python from python.org on a Mac comes without root certificates, and then no address can be trusted: use certifi's or the system's own."""
    context = ssl.create_default_context()
    paths = ssl.get_default_verify_paths()
    if not paths.cafile and not paths.capath and not context.get_ca_certs():
        files = ["/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt"]
        try:
            import certifi  # only when it is there already

            files.insert(0, certifi.where())
        except ImportError:
            pass
        for file in files:
            if os.path.isfile(file):
                context.load_verify_locations(cafile=file)
                break
    return context


def _person(customer_id: Any) -> str:
    """The server reads 8 to 64 letters, digits and dashes. Any other id (42, an email…) is sent as a hash, always the same one."""
    text = "" if customer_id is None else str(customer_id)
    if re.fullmatch(r"[A-Za-z0-9-]{8,64}", text):
        return text
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:40] if text else ""


class Seenlab:
    """A client for your project. Make one when your app starts and keep it.

    Every call returns at once: a background thread sends the events. Nothing here ever raises.

    key: your project key, from Seenlab: Money, Connect. Without one the client does nothing (handy in tests).
    debug: prints one line for everything that is sent, with the server's answer.
    endpoint: where events go; only useful for tests.
    """

    def __init__(self, key: Optional[str], debug: bool = False, endpoint: str = EVENTS, flush_interval: Optional[float] = None):
        self._key = (key or "").strip()
        self._debug = debug
        self._endpoint = endpoint
        self._every = flush_interval if flush_interval is not None else (1.0 if debug else 10.0)
        self._queue: List[Dict[str, Any]] = []
        self._failures = 0
        self._retry_at = 0.0
        self._tls = _certificates()
        self._off = not re.fullmatch(r"sl_[a-z0-9]{10}", self._key)
        self._fresh()
        if self._off:
            self._say('"%s" is not a project key. Copy it from Seenlab: Money, Connect. Nothing is sent.' % self._key)
        else:
            atexit.register(self.close, 3.0)

    def _fresh(self) -> None:
        self._lock = threading.Lock()  # guards the queue
        self._sending = threading.Lock()  # one sender at a time
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._pid = os.getpid()

    def signup(self, customer_id: CustomerId, country: Optional[str] = None) -> None:
        """A customer made an account. Counted once per customer."""
        self._add(customer_id, {"n": "signup"}, country)

    def paywall(self, customer_id: CustomerId, country: Optional[str] = None) -> None:
        """A customer saw your prices. Counted once per customer."""
        self._add(customer_id, {"n": "paywall"}, country)

    def trial(self, customer_id: CustomerId, country: Optional[str] = None) -> None:
        """A customer started a free trial. Counted once per customer."""
        self._add(customer_id, {"n": "trial"}, country)

    def purchase(self, customer_id: CustomerId, amount: Any, currency: str = "USD", transaction_id: Optional[str] = None, country: Optional[str] = None) -> None:
        """A customer paid. With a transaction id the same payment never counts twice."""
        try:
            value = float(amount)
        except (TypeError, ValueError):
            value = 0.0
        if not math.isfinite(value) or value <= 0:
            return self._say("purchase ignored: the amount must be more than 0")
        event: Dict[str, Any] = {"n": "purchase", "v": value, "cur": str(currency or "USD").upper()}
        if transaction_id:
            event["tx"] = str(transaction_id)
        self._add(customer_id, event, country)

    def track(self, customer_id: CustomerId, name: str, country: Optional[str] = None) -> None:
        """Anything else, under the name you give it (at most 40 characters)."""
        name = str(name or "").strip()[:40]
        if not name:
            return self._say("an event without a name is ignored")
        self._add(customer_id, {"n": name}, country)

    def flush(self) -> None:
        """Sends everything that waits and returns when it is done. Only needed where the process stops right away (AWS Lambda, scripts)."""
        try:
            self._check_fork()
            self._send()
        except Exception as e:
            self._say("error: %s" % e)

    def close(self, timeout: float = 10.0) -> None:
        """Sends what is left, for at most `timeout` seconds, and stops. Runs by itself when Python exits."""
        if self._off:
            return
        self._retry_at = 0.0
        self._until = time.time() + timeout
        self.flush()
        self._off = True
        self._wake.set()

    # ---- inside

    _until: Optional[float] = None

    def _add(self, customer_id: Any, event: Dict[str, Any], country: Optional[str]) -> None:
        if self._off:
            return
        try:
            person = _person(customer_id)
            if not person:
                return self._say("%s ignored: it needs a customer id" % event["n"])
            event["t"] = int(time.time() * 1000)
            co = country.upper() if isinstance(country, str) and re.fullmatch(r"[A-Za-z]{2}", country) else None
            self._check_fork()
            with self._lock:
                self._queue.append({"u": person, "co": co, "e": event})
                del self._queue[:-MAX_QUEUE]
                full = len(self._queue) >= 20
                if self._thread is None or not self._thread.is_alive():
                    self._thread = threading.Thread(target=self._run, name="seenlab", daemon=True)
                    self._thread.start()
            if full:
                self._wake.set()
        except Exception as e:  # for example: no more threads can be started
            self._say("error: %s" % e)

    def _check_fork(self) -> None:
        """Gunicorn and Celery fork: threads and locks do not come along, and what waits belongs to the parent."""
        if self._pid != os.getpid():
            self._queue = []
            self._fresh()

    def _run(self) -> None:
        while not self._off:
            self._wake.wait(max(self._every, self._retry_at - time.time()))
            self._wake.clear()
            try:
                self._send()
            except Exception as e:
                self._say("error: %s" % e)
            if self._retry_at > time.time():
                time.sleep(min(1.0, self._every))  # a full queue must not spin while the server is down

    def _send(self) -> None:
        with self._sending:
            while not self._off and time.time() >= self._retry_at:
                with self._lock:
                    if not self._queue:
                        return
                    # a batch belongs to one customer
                    first = self._queue[0]
                    part = [q for q in self._queue if q["u"] == first["u"] and q["co"] == first["co"]][:MAX_BATCH]
                self._answered(part, *self._post(first, part))

    def _post(self, first: Dict[str, Any], part: List[Dict[str, Any]]) -> Any:
        body = {"k": self._key, "u": first["u"], "pf": "server", "sdk": "python/" + VERSION, "e": [q["e"] for q in part]}
        if first["co"]:
            body["co"] = first["co"]
        wait = 10.0
        if self._until is not None:
            wait = max(0.1, min(wait, self._until - time.time()))
        request = urllib.request.Request(self._endpoint, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "seenlab-python/" + VERSION})
        try:
            with urllib.request.urlopen(request, timeout=wait, context=self._tls if self._endpoint.startswith("https") else None) as r:
                status, text = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, text = e.code, e.read()
        except Exception as e:
            return 0, {"error": str(e)}
        try:
            answer = json.loads(text)
        except ValueError:
            answer = {}
        return status, answer if isinstance(answer, dict) else {}

    def _answered(self, part: List[Dict[str, Any]], status: int, answer: Dict[str, Any]) -> None:
        names = ", ".join(q["e"]["n"] for q in part)
        if status == 401:
            self._off = True
            with self._lock:
                self._queue = []
            return self._say("the server does not know this project key. Copy it from Seenlab: Money, Connect. Nothing more is sent.")
        if status in (0, 408, 429) or status >= 500:
            wait = min(300, 5 * 2 ** min(self._failures, 9))
            self._failures += 1
            self._retry_at = time.time() + wait
            return self._say("%s not sent (%s), kept for the next try in %d s" % (names, status or "no connection: %s" % answer.get("error"), wait))
        self._failures = 0
        done = {id(q) for q in part}
        with self._lock:
            self._queue = [q for q in self._queue if id(q) not in done]
        if status < 300:
            self._say("sent %s → %d, counted %s of %d" % (names, status, answer.get("counted", 0), len(part)))
        else:
            self._say("the server refused %s (%d): %s" % (names, status, answer.get("error", "no reason given")))

    def _say(self, line: str) -> None:
        if self._debug:
            print("[Seenlab] " + line, file=sys.stderr, flush=True)
