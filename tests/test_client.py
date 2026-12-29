import json
import os
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from seenlab import Seenlab  # noqa: E402

KEY = "sl_abcdefghij"


class Stub(HTTPServer):
    def __init__(self):
        self.bodies, self.status = [], 200
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/api/t/events" % self.server_port
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(b'{"ok":true,"counted":1}')

    def log_message(self, *_):
        pass


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.stub = Stub()
        self.addCleanup(self.stub.server_close)
        self.addCleanup(self.stub.shutdown)
        self.client = Seenlab(KEY, endpoint=self.stub.url)

    def test_one_batch_per_customer_in_the_servers_words(self):
        self.client.signup("customer-0001", country="de")
        self.client.purchase("customer-0002", 49, "eur", "inv_1")
        self.client.track("customer-0002", "report made")
        self.client.flush()
        a, b = self.stub.bodies
        self.assertEqual({**a, "e": [e["n"] for e in a["e"]]}, {"k": KEY, "u": "customer-0001", "pf": "server", "co": "DE", "sdk": "python/1.0.1", "e": ["signup"]})
        self.assertEqual(b["u"], "customer-0002")
        self.assertAlmostEqual(b["e"][0].pop("t") / 1000, time.time(), delta=5)
        self.assertEqual(b["e"][0], {"n": "purchase", "v": 49.0, "cur": "EUR", "tx": "inv_1"})
        self.assertEqual(b["e"][1]["n"], "report made")

    def test_ids_the_server_cannot_read_are_hashed(self):
        self.client.signup(42)
        self.client.signup("someone@example.com")
        self.client.signup(None)
        self.client.flush()
        self.assertEqual(self.stub.bodies[0]["u"], "73475cb40a568e8da8a045ced110137e159f890a")
        self.assertRegex(self.stub.bodies[1]["u"], "^[0-9a-f]{40}$")
        self.assertEqual(len(self.stub.bodies), 2)

    def test_kept_while_the_server_is_down(self):
        self.stub.status = 503
        self.client.signup("customer-0001")
        self.client.flush()
        self.client.flush()
        self.assertEqual(len(self.stub.bodies), 1, "waits before the next try")
        self.stub.status = 200
        self.client.close()
        self.assertEqual(len(self.stub.bodies), 2)
        self.assertEqual(self.stub.bodies[0]["e"], self.stub.bodies[1]["e"])

    def test_unknown_key_stops(self):
        self.stub.status = 401
        for _ in range(2):
            self.client.signup("customer-0001")
            self.client.flush()
        self.assertEqual(len(self.stub.bodies), 1)

    def test_the_thread_sends_by_itself(self):
        client = Seenlab(KEY, endpoint=self.stub.url, flush_interval=0.05)
        client.signup("customer-0001")
        end = time.time() + 5
        while not self.stub.bodies and time.time() < end:
            time.sleep(0.01)
        self.assertEqual(len(self.stub.bodies), 1)

    def test_many_events_go_in_several_requests(self):
        for i in range(120):
            self.client.track("customer-0001", "e%d" % i)
        self.client.flush()
        self.assertEqual(sorted(e["n"] for b in self.stub.bodies for e in b["e"]), sorted("e%d" % i for i in range(120)))
        self.assertTrue(all(len(b["e"]) <= 50 for b in self.stub.bodies))

    def test_never_raises(self):
        for client in (Seenlab(None), Seenlab("nope"), Seenlab(KEY, endpoint="http://127.0.0.1:1/")):
            client.signup("customer-0001")
            client.purchase("customer-0001", "x")
            client.purchase("customer-0001", float("nan"))
            client.track("customer-0001", None)
            client.flush()
            client.close()

    def test_sends_what_is_left_when_python_exits(self):
        code = "from seenlab import Seenlab; Seenlab(%r, endpoint=%r).signup('customer-0001')" % (KEY, self.stub.url)
        begin = time.time()
        subprocess.run([sys.executable, "-c", code], check=True, env={**os.environ, "PYTHONPATH": sys.path[0]})
        self.assertEqual(len(self.stub.bodies), 1)
        self.assertLess(time.time() - begin, 5)

    @unittest.skipUnless(hasattr(os, "fork"), "needs fork")
    def test_works_after_a_fork(self):
        self.client.signup("customer-0001")
        pid = os.fork()
        if pid == 0:
            self.client.signup("customer-0002")
            self.client.flush()
            os._exit(0)
        os.waitpid(pid, 0)
        self.client.flush()
        self.assertEqual(sorted(b["u"] for b in self.stub.bodies), ["customer-0001", "customer-0002"])


if __name__ == "__main__":
    unittest.main()
