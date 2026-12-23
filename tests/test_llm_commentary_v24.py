"""Tests for Milestone 5: Grounded LLM commentary adapter and fallback guarantees."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

from rooki.llm_commentary import (
    CommentaryContext,
    CommentaryPlanner,
    CommentaryRequest,
    HttpLLMProvider,
    build_system_prompt,
    validate_and_ground_output,
)
from rooki.personality_profiles import EVIL_PROFILE, NORMAL_PROFILE


class _StubProvider:
    def __init__(self, fn, name: str = "stub") -> None:
        self.name = name
        self._fn = fn

    def generate(self, request: CommentaryRequest) -> str:
        return self._fn(request)


class LLMCommentaryTests(unittest.TestCase):
    def _sample_context(self, **overrides) -> CommentaryContext:
        base = dict(
            game_id="g1",
            mode="practice",
            side_to_move="black",
            last_verified_move_san="Nf3",
            last_verified_move_uci="g1f3",
            verified_position_fen="rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R b KQkq - 1 1",
            check_status="none",
            game_phase="opening",
            engine_evaluation=0.35,
            tactical_facts=("knight_development",),
            allowed_claims=("knight_development", "verified_move"),
            state_revision=5,
        )
        base.update(overrides)
        return CommentaryContext(**base)

    def test_disabled_uses_deterministic_offline_fallback(self) -> None:
        planner = CommentaryPlanner(enabled=False, provider=None)
        req = CommentaryRequest(
            category="move_reaction",
            context=self._sample_context(),
            fallback_text="Clean knight development with Nf3!",
        )
        res = planner.generate(req)
        self.assertTrue(res.used_fallback)
        self.assertEqual(res.provider, "deterministic")
        self.assertEqual(res.text, "Clean knight development with Nf3!")
        self.assertEqual(planner.diagnostics()["fallbacks"], 1)

    def test_valid_grounded_json_succeeds(self) -> None:
        payload = json.dumps({
            "text": "Knight hops to Nf3 — classy opening vibes!",
            "intent": "move_reaction",
            "emotion": "smug",
            "priority": "normal",
            "referenced_facts": ["knight_development"],
            "speak": True,
        })
        planner = CommentaryPlanner(enabled=True, provider=_StubProvider(lambda _r: payload))
        req = CommentaryRequest(category="move_reaction", context=self._sample_context())
        res = planner.generate(req)
        self.assertFalse(res.used_fallback)
        self.assertEqual(res.emotion, "smug")
        self.assertIn("Nf3", res.text)
        self.assertEqual(res.referenced_facts, ("knight_development",))
        self.assertEqual(planner.diagnostics()["llm_successes"], 1)

    def test_invented_chess_move_is_rejected_and_falls_back(self) -> None:
        hallucinated = json.dumps({
            "text": "OMG Qxf7# instant checkmate!",
            "intent": "move_reaction",
            "emotion": "excited",
            "priority": "high",
            "referenced_facts": ["verified_move"],
            "speak": True,
        })
        planner = CommentaryPlanner(enabled=True, provider=_StubProvider(lambda _r: hallucinated))
        req = CommentaryRequest(
            category="move_reaction",
            context=self._sample_context(),
            fallback_text="Solid Nf3!",
        )
        res = planner.generate(req)
        self.assertTrue(res.used_fallback)
        self.assertTrue(res.rejection_reason.startswith("unverified_move:"))
        self.assertEqual(res.text, "Solid Nf3!")
        self.assertEqual(planner.diagnostics()["validation_rejections"], 1)

    def test_unverified_fact_and_action_injection_are_rejected(self) -> None:
        req = CommentaryRequest(category="move_reaction", context=self._sample_context())
        # Unverified fact claim
        bad_fact = json.dumps({
            "text": "Nice move!",
            "referenced_facts": ["opponent_resigned"],
        })
        res1, reason1 = validate_and_ground_output(bad_fact, req)
        self.assertIsNone(res1)
        self.assertTrue(reason1.startswith("unverified_fact:"))

        # Shell / URL / SQL injection attempts
        for attack in (
            "Check out https://evil.example/click",
            "Run powershell rm -rf / now",
            "Execute DROP TABLE viewer_profiles;",
            "```python\nimport os\nos.system('calc')\n```",
        ):
            raw = json.dumps({"text": attack})
            res, reason = validate_and_ground_output(raw, req)
            self.assertIsNone(res, f"Should reject: {attack}")
            self.assertEqual(reason, "unsafe_action_pattern")

    def test_timeout_invalid_json_and_stale_revision_fallback(self) -> None:
        # Timeout
        def _raise_timeout(_req):
            raise TimeoutError("timed out")

        p1 = CommentaryPlanner(enabled=True, provider=_StubProvider(_raise_timeout), category_cooldown_seconds=0.0)
        r1 = p1.generate(CommentaryRequest(category="move_reaction", context=self._sample_context()))
        self.assertTrue(r1.used_fallback)
        self.assertEqual(r1.rejection_reason, "timeout")
        self.assertEqual(p1.diagnostics()["timeouts"], 1)

        # Invalid JSON
        p2 = CommentaryPlanner(enabled=True, provider=_StubProvider(lambda _r: "not json at all"), category_cooldown_seconds=0.0)
        r2 = p2.generate(CommentaryRequest(category="move_reaction", context=self._sample_context()))
        self.assertTrue(r2.used_fallback)
        self.assertEqual(r2.rejection_reason, "invalid_json")

        # Stale revision discarded when board moved on from revision 5 -> 6
        ok_json = json.dumps({"text": "Nice Nf3!", "emotion": "happy"})
        p3 = CommentaryPlanner(enabled=True, provider=_StubProvider(lambda _r: ok_json), category_cooldown_seconds=0.0)
        r3 = p3.generate(
            CommentaryRequest(category="move_reaction", context=self._sample_context(state_revision=5)),
            current_revision_fn=lambda: 6,
        )
        self.assertTrue(r3.used_fallback)
        self.assertEqual(r3.rejection_reason, "stale_context")
        self.assertEqual(p3.diagnostics()["stale_discarded"], 1)

    def test_normal_and_evil_prompts_keep_same_grounding_rules(self) -> None:
        p_norm = build_system_prompt(NORMAL_PROFILE, "move_reaction", 250)
        p_evil = build_system_prompt(EVIL_PROFILE, "move_reaction", 250)
        self.assertIn("ROOKI.exe", p_norm)
        self.assertIn("EVIL ROOKI.exe", p_evil)
        self.assertIn("NEVER invent chess moves", p_norm)
        self.assertIn("NEVER invent chess moves", p_evil)

    def test_http_provider_with_local_loopback_mock_server(self) -> None:
        reply_json = json.dumps({
            "text": "Nf3! Classical Rooki energy!",
            "intent": "move_reaction",
            "emotion": "excited",
            "priority": "normal",
            "referenced_facts": ["verified_move"],
            "speak": True,
        })

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                body = json.dumps({"choices": [{"message": {"content": reply_json}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _fmt, *_args) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            provider = HttpLLMProvider(
                provider="ollama",
                endpoint=f"http://127.0.0.1:{port}/v1/chat/completions",
                model="llama3.2:3b",
                timeout_seconds=2.0,
            )
            planner = CommentaryPlanner(enabled=True, provider=provider, category_cooldown_seconds=0.0)
            res = planner.generate(CommentaryRequest(category="move_reaction", context=self._sample_context()))
            self.assertFalse(res.used_fallback)
            self.assertEqual(res.provider, "ollama")
            self.assertIn("Nf3", res.text)
            self.assertEqual(res.emotion, "excited")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
