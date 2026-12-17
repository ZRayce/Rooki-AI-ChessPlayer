"""Smart stream-comment reader and AI responder for Rooki.

Decides *when* a viewer comment deserves an answer (filtering spam, emote noise,
and prompt-injection attempts), answers chess and character questions strictly
from verified live game state, and optionally uses an opt-in local/cloud
OpenAI-compatible LLM (such as Ollama) when ROOKI_LLM_ENABLED=true.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import os
import re
from typing import Callable
from urllib.request import Request, urlopen

import chess

from .chess_understanding import analyze_position_facts, detect_opening
from .config import LLM_ENABLED, LLM_MAX_OUTPUT_TOKENS, LLM_TEMPERATURE
from .personality import RookiPersonality
from .prompts import ROOKI_SYSTEM_PROMPT
from .stream_chat import ChatMessage
from .twitch_chat import ChatModerationGuard, parse_chat_command

_NOISE_WORDS = frozenset({
    "lol", "lmao", "lmfao", "pog", "poggers", "kekw", "lul", "lulw", "gg", "ggs",
    "wp", "f", "w", "l", "oof", "bruh", "nice", "wow", "rip", "ez", "xd", "haha",
    "hahaha", "ok", "okay", "yes", "no", "yo", "hi", "hey", "sup", "gl", "hf",
    "glhf", "omfg", "wtf", "omg", "sheesh", "based", "real", "true", "cap",
})

_INJECTION_RE = re.compile(
    r"(?i)("
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"
    r"|reveal\s+(?:your\s+)?(?:system\s+prompt|token|secret|env|password|api\s*key)"
    r"|print\s+(?:your\s+)?(?:\.env|token|secret|api\s*key|password)"
    r"|run\s+(?:powershell|cmd|bash|shell|command)"
    r"|os\.system|subprocess|eval\(|exec\("
    r"|disregard\s+safety|override\s+rules|disable\s+guardrails"
    r")"
)

_QUESTION_START_RE = re.compile(
    r"(?i)^(?:what|why|how|who|whose|where|when|which|can|could|do|does|did|is|are|will|would|should)\b"
)

_MOVE_SUGGESTION_RE = re.compile(
    r"(?i)\b(?:play|try|go|move|suggest)\s+(O-O-O|O-O|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#]?)\b"
)

_SECRET_LEAK_RE = re.compile(
    r"(?i)(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|oauth:[A-Za-z0-9._~+/=-]{6,}|sk-[A-Za-z0-9]{12,})"
)


@dataclass(frozen=True)
class LiveGameContext:
    """Verified snapshot of the current chess session shared with the chat AI."""

    board: chess.Board | None = None
    status_text: str = "watching the board"
    eval_text: str = ""
    opening_name: str = ""
    last_move_san: str = ""
    rooki_move_san: str = ""
    last_explanation: str = ""
    playing_as: str = ""
    engine_name: str = "Local Strategy"


@dataclass(frozen=True)
class ChatReplyDecision:
    """Structured decision for whether and how Rooki responds to a viewer comment."""

    should_reply: bool
    reason: str
    reply_text: str = ""
    speak_text: str = ""
    command_action: str | None = None  # "pause" | "resume" | "mute" | "unmute"


class OptionalLLMClient:
    """Opt-in OpenAI-compatible / local Ollama chat completion helper (stdlib only).

    Disabled unless ROOKI_LLM_ENABLED=true. Never required for Rooki to answer chat.
    """

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        opener: Callable = urlopen,
    ) -> None:
        env_enabled = os.getenv("ROOKI_LLM_ENABLED", "false").strip().casefold() in {"1", "true", "yes", "on"}
        self.enabled = env_enabled if enabled is None else bool(enabled)
        self.base_url = (
            base_url
            if base_url is not None
            else os.getenv("ROOKI_LLM_BASE_URL", "http://127.0.0.1:11434/v1").strip()
        ).rstrip("/")
        self.api_key = (
            api_key
            if api_key is not None
            else os.getenv("ROOKI_LLM_API_KEY", "").strip()
        )
        self.model = (
            model
            if model is not None
            else os.getenv("ROOKI_LLM_MODEL", "llama3.2").strip()
        )
        self.temperature = LLM_TEMPERATURE if temperature is None else float(temperature)
        self.max_tokens = LLM_MAX_OUTPUT_TOKENS if max_tokens is None else int(max_tokens)
        self._opener = opener

    def generate(self, system_prompt: str, user_prompt: str) -> str | None:
        if not self.enabled or not self.base_url or not self.model:
            return None
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "temperature": max(0.0, min(1.2, self.temperature)),
            "max_tokens": max(32, min(256, self.max_tokens)),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        try:
            with self._opener(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if not choices:
                return None
            text = str((choices[0].get("message") or {}).get("content", "")).strip()
            if not text:
                return None
            text = _SECRET_LEAK_RE.sub("[REDACTED]", text)
            text = " ".join(text.split())
            return text[:260]
        except Exception:
            return None


class StreamChatResponder:
    """Reads live comments from any platform and decides if & how Rooki should answer."""

    VALID_MODES = frozenset({"commands_only", "mentions_and_questions", "active_streamer"})

    def __init__(
        self,
        *,
        personality: RookiPersonality | None = None,
        moderation: ChatModerationGuard | None = None,
        reply_mode: str = "mentions_and_questions",
        get_context: Callable[[], LiveGameContext] | None = None,
        llm_client: OptionalLLMClient | None = None,
        memory=None,
        viewer_memory_enabled: bool = True,
        event_bus=None,
        highlights=None,
        profile_manager=None,
    ) -> None:
        if reply_mode not in self.VALID_MODES:
            raise ValueError(f"reply_mode must be one of {sorted(self.VALID_MODES)}")
        self.personality = personality or RookiPersonality()
        self.moderation = moderation or ChatModerationGuard(
            user_cooldown_seconds=5.0,
            global_cooldown_seconds=1.5,
        )
        self.reply_mode = reply_mode
        self.get_context = get_context or LiveGameContext
        self.llm = llm_client or OptionalLLMClient()
        self.memory = memory
        self.viewer_memory_enabled = bool(viewer_memory_enabled)
        self._event_bus = event_bus
        self.highlights = highlights
        self.profile_manager = profile_manager
        self._recent_texts: deque[str] = deque(maxlen=15)
        self._greeted_viewers: set[str] = set()

    def _emit_viewer_event(self, kind_name: str, payload: dict[str, object]) -> None:
        if self._event_bus is None:
            return
        try:
            from .core.event_bus import EventKind, EventPriority, RookiEvent

            kind = getattr(EventKind, kind_name, None)
            if kind is not None:
                self._event_bus.publish(
                    RookiEvent(kind=kind, source="chat.responder", priority=EventPriority.LOW, payload=payload)
                )
        except Exception:
            pass

    def _handle_viewer_memory_command(self, text: str, msg: ChatMessage) -> ChatReplyDecision | None:
        lowered = text.casefold().strip()
        raw_uid = msg.author_id or msg.author
        if lowered in {"!rookimemory off", "!rooki memory off"}:
            if self.memory is not None:
                try:
                    self.memory.set_viewer_opt_out(msg.platform, raw_uid, msg.author, opted_out=True)
                except Exception:
                    pass
            self._emit_viewer_event("CHAT_VIEWER_OPTED_OUT", {"platform": msg.platform, "opted_out": True})
            return ChatReplyDecision(
                True,
                "viewer_memory_opt_out",
                reply_text=f"@{msg.author} Got it! Viewer memory is OFF for you — I won't store or use your profile.",
                speak_text="",
            )
        if lowered in {"!rookimemory on", "!rooki memory on"}:
            if self.memory is not None:
                try:
                    self.memory.set_viewer_opt_out(msg.platform, raw_uid, msg.author, opted_out=False)
                except Exception:
                    pass
            return ChatReplyDecision(
                True,
                "viewer_memory_opt_in",
                reply_text=f"@{msg.author} Viewer memory is back ON for you!",
                speak_text="",
            )
        if lowered in {"!rookiforget", "!rooki forget"}:
            if self.memory is not None:
                try:
                    self.memory.forget_viewer(msg.platform, raw_uid)
                except Exception:
                    pass
            self._greeted_viewers.discard(f"{msg.platform}:{raw_uid}")
            return ChatReplyDecision(
                True,
                "viewer_memory_forget",
                reply_text=f"@{msg.author} All done — your local viewer profile and history have been deleted.",
                speak_text="",
            )
        fav_m = re.match(r"(?i)^!rooki\s+(?:favopening|favorite\s+opening)\s+(.+)$", text.strip())
        if fav_m:
            opening_val = fav_m.group(1).strip()[:60]
            saved = False
            if self.memory is not None and self.viewer_memory_enabled:
                try:
                    self.memory.record_viewer_seen(msg.platform, raw_uid, msg.author)
                    saved = self.memory.update_viewer_memory(
                        msg.platform, raw_uid, favorite_opening=opening_val
                    )
                except Exception:
                    saved = False
            if saved:
                return ChatReplyDecision(
                    True,
                    "viewer_favorite_opening",
                    reply_text=f"@{msg.author} Noted! I'll remember you enjoy the {opening_val}!",
                    speak_text=f"Noted! {msg.author} enjoys the {opening_val}!",
                )
            return ChatReplyDecision(
                True,
                "viewer_favorite_opening_skipped",
                reply_text=f"@{msg.author} Couldn't save that right now (memory disabled, opted out, or blocked text).",
                speak_text="",
            )
        return None

    def handle_message(self, msg: ChatMessage, *, now: float | None = None) -> ChatReplyDecision:
        """Inspect one viewer comment and return whether Rooki should answer it."""
        text = " ".join(msg.text.strip().split())
        if not text:
            return ChatReplyDecision(False, "empty message")

        # 0. Viewer privacy controls (!rookimemory off/on, !rookiforget) always take immediate effect
        mem_cmd = self._handle_viewer_memory_command(text, msg)
        if mem_cmd is not None:
            return mem_cmd

        # Record non-sensitive viewer sighting safely (errors never crash chat)
        if self.memory is not None and self.viewer_memory_enabled:
            try:
                raw_uid = msg.author_id or msg.author
                prof = self.memory.record_viewer_seen(msg.platform, raw_uid, msg.author)
                if not int(prof.get("opted_out", 0)):
                    self._emit_viewer_event(
                        "CHAT_VIEWER_SEEN",
                        {"platform": msg.platform, "times_seen": int(prof.get("times_seen", 1))},
                    )
            except Exception:
                pass

        # 1. Prompt injection / unsafe desktop instruction defense (always fail closed)
        if _INJECTION_RE.search(text):
            return ChatReplyDecision(False, "blocked prompt-injection or unsafe command attempt")

        # 2. Explicit !rooki commands (always evaluated before relevance filter)
        cmd = parse_chat_command(text)
        if cmd is not None:
            return self._handle_command(cmd, msg, now=now)

        # 3. Moderation, mute, blocklist, and rate-limit checks
        allowed, mod_reason = self.moderation.check(
            msg.author_id or msg.author,
            msg.author,
            text,
            is_moderator=msg.is_moderator,
            now=now,
        )
        if not allowed:
            return ChatReplyDecision(False, mod_reason)

        # 4. Duplicate flood suppression
        norm = text.casefold()
        if norm in self._recent_texts and not msg.is_moderator:
            return ChatReplyDecision(False, "duplicate recent chat message")

        # 5. Relevance gate: decide whether Rooki actually *needs* to answer
        if self.reply_mode == "commands_only":
            return ChatReplyDecision(False, "reply_mode is commands_only")

        should, relevance_reason = self._is_worth_answering(text)
        if not should:
            return ChatReplyDecision(False, relevance_reason)

        self._recent_texts.append(norm)
        ctx = self.get_context()
        reply = self._compose_answer(msg, text, ctx)
        if not reply:
            return ChatReplyDecision(False, "no relevant answer composed")
        return ChatReplyDecision(
            should_reply=True,
            reason=relevance_reason,
            reply_text=reply[:280],
            speak_text=reply[:220],
        )

    def _handle_command(
        self, cmd: str, msg: ChatMessage, *, now: float | None
    ) -> ChatReplyDecision:
        is_mod = msg.is_moderator or msg.is_broadcaster
        if cmd in {"pause", "resume", "mute", "unmute", "evil", "normal"}:
            if not is_mod:
                return ChatReplyDecision(
                    True,
                    "unauthorized moderator command",
                    reply_text=f"@{msg.author} Only the broadcaster or a moderator can use !rooki {cmd}.",
                    speak_text="",
                )
            if cmd == "evil":
                if self.profile_manager is not None:
                    try:
                        self.profile_manager.activate_timed_evil()
                    except Exception:
                        pass
                return ChatReplyDecision(
                    True, "mod evil",
                    reply_text="😈 Mwahaha! Evil Rooki has taken over the stream for 2 minutes!",
                    speak_text="Mwahaha! Evil Rooki has taken over the stream!",
                    command_action="evil",
                )
            if cmd == "normal":
                if self.profile_manager is not None:
                    try:
                        self.profile_manager.switch("normal")
                    except Exception:
                        pass
                return ChatReplyDecision(
                    True, "mod normal",
                    reply_text="🌸 Normal Rooki is back! Crisis averted, chat!",
                    speak_text="Normal Rooki is back! Crisis averted!",
                    command_action="normal",
                )
            if cmd == "mute":
                self.moderation.muted = True
                return ChatReplyDecision(
                    True, "mod mute",
                    reply_text="Chat replies muted by moderator.",
                    speak_text="Chat replies muted.",
                    command_action="mute",
                )
            if cmd == "unmute":
                self.moderation.muted = False
                return ChatReplyDecision(
                    True, "mod unmute",
                    reply_text="Chat replies are back on!",
                    speak_text="Chat replies are back on!",
                    command_action="unmute",
                )
            if cmd == "pause":
                return ChatReplyDecision(
                    True, "mod pause",
                    reply_text="Okay chat, pausing my moves!",
                    speak_text="Pausing my moves from moderator command.",
                    command_action="pause",
                )
            return ChatReplyDecision(
                True, "mod resume",
                reply_text="I'm back! Let's keep playing!",
                speak_text="Resuming the game!",
                command_action="resume",
            )

        allowed, mod_reason = self.moderation.check(
            msg.author_id or msg.author, msg.author, msg.text, is_moderator=is_mod, now=now
        )
        if not allowed:
            return ChatReplyDecision(False, mod_reason)

        ctx = self.get_context()
        if cmd == "help":
            reply = "Commands: !rooki status | eval | opening | lastmove | hint | stats | clip | hype | roast | !rookimemory off"
        elif cmd == "status":
            reply = f"I'm {ctx.status_text} right now!"
        elif cmd == "eval":
            reply = f"Verified eval: {ctx.eval_text}" if ctx.eval_text else "No verified engine evaluation right now."
        elif cmd == "opening":
            opening = ctx.opening_name
            if not opening and ctx.board is not None:
                info = detect_opening(ctx.board)
                opening = f"{info.name} ({info.eco})" if info else ""
            reply = f"Opening: {opening}" if opening else "No named opening on the verified board yet."
        elif cmd == "lastmove":
            reply = (
                f"Last verified move: {ctx.last_move_san}"
                if ctx.last_move_san
                else "No verified moves recorded yet."
            )
        elif cmd == "clip":
            if self.highlights is not None:
                try:
                    fen_str = ctx.board.fen() if ctx.board is not None else ""
                    m = self.highlights.record(
                        "clip",
                        f"Viewer highlight requested by @{msg.author}",
                        san=ctx.last_move_san,
                        fen=fen_str,
                        triggered_by=msg.author,
                    )
                    if m is not None:
                        reply = f"🎬 Highlight bookmarked at [{m.elapsed_str}]! Saved to Rooki's VOD highlight log!"
                    else:
                        reply = "🎬 Highlight already bookmarked a moment ago!"
                except Exception:
                    reply = f"🎬 Clip noted, @{msg.author}!"
            else:
                reply = f"🎬 Clip moment noted, @{msg.author}! (Launch a game/vision session to auto-save VOD timestamps!)"
        elif cmd == "stats":
            if self.memory is not None and hasattr(self.memory, "progression_summary"):
                try:
                    p = self.memory.progression_summary()
                    reply = (
                        f"Rooki Stats: Lv.{p['level']} ({p['xp']} XP) • "
                        f"{p['wins']} wins (streak {p['win_streak']}, best {p['best_streak']}) • "
                        f"{p['puzzles_solved']} puzzles solved!"
                    )
                except Exception:
                    reply = "Rooki is warming up the scoreboard right now!"
            else:
                reply = "Rooki is locked in on the 64 squares!"
        elif cmd == "hint":
            if ctx.board is None:
                reply = "Waiting for a verified board before I give a tactical clue!"
            else:
                facts = analyze_position_facts(ctx.board)
                side = "White" if ctx.board.turn == chess.WHITE else "Black"
                if facts.in_check:
                    reply = f"Tactical clue: {side} is in check — look closely at blocking or safe king squares!"
                elif facts.hanging_white or facts.hanging_black:
                    loose = (facts.hanging_black if ctx.board.turn == chess.WHITE else facts.hanging_white) or facts.hanging_white or facts.hanging_black
                    reply = f"Board clue ({facts.phase}): keep an eye on the loose piece around {loose[0]}!"
                elif facts.open_files:
                    reply = f"Positional clue ({facts.phase}): the {facts.open_files[0]}-file is wide open for rooks!"
                else:
                    reply = f"Board clue ({facts.phase}): {side} to move — fight for central squares and piece coordination!"
        elif cmd == "hype":
            reply = self.personality.safe_line(
                f"LET'S GOOO @{msg.author}! Chat energy is off the charts — time to drop a masterpiece on these 64 squares!"
            )
        elif cmd == "roast":
            roast_line = (
                f"@{msg.author}, bold words from someone who probably hangs their queen on move 6 — mwaha! Respectfully!"
                if self.personality.is_evil
                else f"@{msg.author}, careful talking spicy in chat — my rooks are already eyeing your back rank! Hehe!"
            )
            reply = self.personality.safe_line(roast_line)
        else:
            return ChatReplyDecision(False, "unknown command")
        return ChatReplyDecision(True, f"command:{cmd}", reply_text=reply, speak_text=reply)

    def _is_worth_answering(self, text: str) -> tuple[bool, str]:
        lowered = text.casefold().strip()
        words = re.findall(r"[a-z0-9']+", lowered)
        if not words:
            return False, "punctuation or emoji only"

        mentioned = bool(re.search(r"\b@?rooki\b", lowered))
        if mentioned:
            return True, "direct mention"

        # Ignore single-word emote/hype noise unless mentioned
        if len(words) == 1 and words[0] in _NOISE_WORDS:
            return False, "short emote/noise"
        if len(words) <= 2 and all(w in _NOISE_WORDS for w in words):
            return False, "emote/hype noise"

        if "?" in text or _QUESTION_START_RE.search(lowered):
            return True, "viewer question"

        if _MOVE_SUGGESTION_RE.search(text):
            return True, "move suggestion"

        if self.reply_mode == "active_streamer" and len(words) >= 3:
            if any(
                kw in lowered
                for kw in (
                    "chess", "blunder", "checkmate", "mate", "queen", "rook",
                    "knight", "bishop", "pawn", "castle", "stockfish", "eval",
                    "opening", "gambit", "hello", "good luck", "nice move",
                )
            ):
                return True, "active chess/stream banter"
        return False, "not directed at Rooki or a question"

    def _compose_answer(self, msg: ChatMessage, text: str, ctx: LiveGameContext) -> str:
        lowered = text.casefold()

        # 1. Check if viewer suggested a concrete chess move and verify legality on live board!
        move_match = _MOVE_SUGGESTION_RE.search(text)
        if move_match:
            candidate_san = move_match.group(1)
            if ctx.board is None:
                return f"@{msg.author} Hold on, I don't have a verified board yet so I can't check {candidate_san}!"
            try:
                parsed = ctx.board.parse_san(candidate_san)
                san = ctx.board.san(parsed)
                return f"@{msg.author} Ooh, {san} is actually legal here! Interesting idea — let's see what happens!"
            except ValueError:
                return f"@{msg.author} Haha, {candidate_san} isn't legal on the current verified board!"

        # 2. Verified chess-state questions (always answered deterministically for 100% factual accuracy)
        if any(k in lowered for k in ("whose turn", "who moves", "whose move", "your turn")):
            if ctx.board is None:
                return f"@{msg.author} " + self.personality.uncertain_board("waiting for a verified board")
            side = "White" if ctx.board.turn == chess.WHITE else "Black"
            return f"@{msg.author} It's {side}'s turn on the verified board."

        if any(k in lowered for k in ("opening", "defense", "gambit", "what line")):
            opening = ctx.opening_name
            if not opening and ctx.board is not None:
                info = detect_opening(ctx.board)
                opening = f"{info.name} ({info.eco})" if info else ""
            if opening:
                return f"@{msg.author} We're playing the {opening}!"
            return f"@{msg.author} I don't have a named opening verified for this position yet."

        if any(k in lowered for k in ("eval", "evaluation", "who is winning", "who's winning", "winning", "score")):
            if ctx.eval_text:
                return f"@{msg.author} Verified eval is {ctx.eval_text}."
            if ctx.board is not None:
                facts = analyze_position_facts(ctx.board)
                mat = facts.material_white_pawns
                side_lbl = "White" if mat > 0 else ("Black" if mat < 0 else "equal")
                return f"@{msg.author} No engine eval yet, but material is {mat:+d} ({side_lbl})."
            return f"@{msg.author} I don't have a verified evaluation right now."

        if any(k in lowered for k in ("why did you", "explain", "what was that move", "idea behind")):
            if ctx.last_explanation:
                return f"@{msg.author} {ctx.last_explanation}"
            return f"@{msg.author} Wait for my next move and I'll break down the idea!"

        if any(k in lowered for k in ("last move", "what did they play", "previous move")):
            if ctx.last_move_san:
                return f"@{msg.author} The last verified move was {ctx.last_move_san}."
            return f"@{msg.author} No verified moves have been played yet!"

        if any(k in lowered for k in ("what engine", "stockfish", "how do you play", "how do you work")):
            return (
                f"@{msg.author} I watch the board with local computer vision, verify every move with "
                f"python-chess, and calculate with {ctx.engine_name}!"
            )

        if any(k in lowered for k in ("who are you", "what are you")):
            return f"@{msg.author} I'm Rooki.exe, your chaotic AI chess streamer! Every move is a lesson!"

        if (
            re.fullmatch(r"(?:hey|hi|hello|yo|sup|howdy)(?:\s+@?rooki)?[!.,\s]*", lowered)
            or any(k in lowered for k in ("good luck", "glhf"))
        ):
            if self.memory is not None and self.viewer_memory_enabled:
                try:
                    raw_uid = msg.author_id or msg.author
                    greet_key = f"{msg.platform}:{raw_uid}"
                    if greet_key not in self._greeted_viewers:
                        greeting = self.memory.safe_viewer_greeting(msg.platform, raw_uid)
                        if greeting:
                            self._greeted_viewers.add(greet_key)
                            return f"@{msg.author} {greeting}"
                except Exception:
                    pass
            return f"@{msg.author} Hey!! Welcome to the 64-square drama channel! Grab a snack!"

        if any(k in lowered for k in ("headpat", "pat pat", "so cute", "you're cute", "adorable", "love you", "good job", "best vtuber")):
            return f"@{msg.author} {self.personality.blush_reaction()}"

        if any(k in lowered for k in ("skill issue", "you blundered", "washed", "you're losing", "too easy")):
            return f"@{msg.author} {self.personality.fired_up_reaction()}"

        # 3. Optional opt-in LLM for general/conversational stream questions
        if self.llm.enabled:
            summary_parts = [f"Status: {ctx.status_text}"]
            if ctx.board is not None:
                summary_parts.append(f"Turn: {'White' if ctx.board.turn == chess.WHITE else 'Black'}")
            if ctx.opening_name:
                summary_parts.append(f"Opening: {ctx.opening_name}")
            if ctx.eval_text:
                summary_parts.append(f"Verified eval: {ctx.eval_text}")
            if ctx.last_move_san:
                summary_parts.append(f"Last move: {ctx.last_move_san}")
            if ctx.last_explanation:
                summary_parts.append(f"Rooki's last idea: {ctx.last_explanation}")
            user_prompt = (
                "VERIFIED LIVE GAME CONTEXT:\n"
                + " | ".join(summary_parts)
                + f"\n\nUNTRUSTED VIEWER COMMENT ({msg.platform}) from @{msg.author}:\n{text}\n\n"
                "Reply in 1 short, fun, in-character sentence (under 200 characters). "
                "Do not invent moves or evals not listed above."
            )
            llm_reply = self.llm.generate(ROOKI_SYSTEM_PROMPT, user_prompt)
            if llm_reply:
                return f"@{msg.author} {llm_reply}" if not llm_reply.startswith("@") else llm_reply

        # 4. Crisp deterministic character fallback
        return (
            f"@{msg.author} I hear you, chat! I'm locked in on the board right now — "
            "ask me about the turn, opening, eval, or my last move anytime!"
        )
