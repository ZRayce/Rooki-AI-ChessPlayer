import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from rooki.stream_overlay import OverlayState, create_overlay_server


def _open_local(url: str, timeout: float = 2.0):
    return build_opener(ProxyHandler({})).open(url, timeout=timeout)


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
        state.update(status="Waiting", message="Hello chat!", white_clock="5:00", black_clock="4:58")
        server = create_overlay_server(state, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with _open_local(f"http://127.0.0.1:{port}/overlay?theme=cozy", timeout=2) as response:
                html = response.read().decode("utf-8")
                self.assertIn("ROOKI.exe", html)
                self.assertIn("const faces=", html)
                self.assertIn("voiceWave", html)
                self.assertIn('data-theme="cozy"', html)
            with _open_local(f"http://127.0.0.1:{port}/avatar", timeout=2) as response:
                self.assertIn("rookiSvg", response.read().decode("utf-8"))
            with _open_local(f"http://127.0.0.1:{port}/captions?theme=minimal", timeout=2) as response:
                self.assertIn("Rooki Captions", response.read().decode("utf-8"))
            with _open_local(f"http://127.0.0.1:{port}/state", timeout=2) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["status"], "Waiting")
            self.assertEqual(payload["message"], "Hello chat!")
            self.assertEqual(payload["white_clock"], "5:00")
            self.assertEqual(payload["black_clock"], "4:58")
            for name in (
                "rooki_idle.png", "rooki_happy.png", "rooki_mouth_half.png",
                "rooki_smug.png", "rooki_smug_half.png", "rooki_smug_talk.png",
                "rooki_surprised.png", "rooki_blink.png", "rooki_wink.png",
                "rooki_excited.png", "rooki_blush.png", "rooki_cry.png",
                "rooki_angry.png", "rooki_evil.png", "rooki_evil_half.png",
                "rooki_evil_talk.png", "rooki_icon.png",
            ):
                with _open_local(f"http://127.0.0.1:{port}/assets/{name}", timeout=2) as resp:
                    self.assertEqual(resp.headers.get("Content-Type"), "image/png")
                    blob = resp.read()
                    self.assertTrue(blob.startswith(b"\x89PNG\r\n\x1a\n"))
            with self.assertRaises(HTTPError) as ctx:
                _open_local(f"http://127.0.0.1:{port}/assets/../settings.py", timeout=2)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_rejects_invalid_ports(self):
        with self.assertRaises(ValueError):
            create_overlay_server(OverlayState(), port=70000)


if __name__ == "__main__":
    unittest.main()
