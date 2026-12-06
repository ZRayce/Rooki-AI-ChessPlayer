import json
import threading
import unittest
from urllib.request import urlopen

from rooki.stream_overlay import OverlayState, create_overlay_server


class OverlayTests(unittest.TestCase):
    def test_state_updates_are_bounded_and_snapshotted(self):
        state = OverlayState()
        state.update(status="Playing", message="Rooki played e4", mood="excited")
        snapshot = state.snapshot()
        self.assertEqual(snapshot["status"], "Playing")
        self.assertEqual(snapshot["message"], "Rooki played e4")
        self.assertEqual(snapshot["mood"], "excited")
        state.update(mood="not-a-mood")
        self.assertEqual(state.snapshot()["mood"], "happy")
        state.update(message="x" * 500)
        self.assertEqual(len(state.snapshot()["message"]), 300)

    def test_local_server_serves_html_and_json(self):
        state = OverlayState()
        state.update(status="Waiting", message="Hello chat!")
        server = create_overlay_server(state, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with urlopen(f"http://127.0.0.1:{port}/overlay", timeout=2) as response:
                html = response.read().decode("utf-8")
                self.assertIn("ROOKI.exe", html)
                self.assertIn("const faces=", html)
            with urlopen(f"http://127.0.0.1:{port}/state", timeout=2) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["status"], "Waiting")
            self.assertEqual(payload["message"], "Hello chat!")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_rejects_invalid_ports(self):
        with self.assertRaises(ValueError):
            create_overlay_server(OverlayState(), port=70000)


if __name__ == "__main__":
    unittest.main()
