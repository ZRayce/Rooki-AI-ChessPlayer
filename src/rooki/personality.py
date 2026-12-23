"""Playful anime-VTuber streamer dialogue, emotion states, and verified Q&A for Rooki."""
from __future__ import annotations

import random

import chess

from .chess_understanding import MoveStory, analyze_move_story
from .commentary_scheduler import EmotionState, LEGACY_MOOD_TO_EMOTION
from .personality_profiles import (
    EVIL_PROFILE,
    NORMAL_PROFILE,
    PersonalityProfile,
    enforce_shared_safety_policy,
)


class RookiPersonality:
    """A cheeky Rook-themed anime VTuber streamer voice with Normal/Evil profiles, memory, and honest uncertainty."""

    def __init__(
        self,
        seed: int | None = None,
        memory=None,
        profile: PersonalityProfile | None = None,
        commentary_style: str = "entertainer",
    ) -> None:
        self.rng = random.Random(seed)
        self.memory = memory
        self.profile: PersonalityProfile = profile or NORMAL_PROFILE
        self.commentary_style = (
            commentary_style if commentary_style in {"entertainer", "balanced", "coach"} else "entertainer"
        )
        self._games_seen = 0
        self.mood = "happy"
        self.emotion: EmotionState = EmotionState.AMUSED
        self._last_choice: dict[str, str] = {}

    def set_commentary_style(self, style: str) -> None:
        clean = (style or "entertainer").strip().lower()
        if clean in {"entertainer", "balanced", "coach"}:
            self.commentary_style = clean

    @property
    def is_evil(self) -> bool:
        return self.profile.name == "evil"

    def set_profile(self, profile: PersonalityProfile | str) -> None:
        if isinstance(profile, str):
            self.profile = EVIL_PROFILE if profile.strip().lower() == "evil" else NORMAL_PROFILE
        else:
            self.profile = profile

    def safe_line(self, text: str) -> str:
        return enforce_shared_safety_policy(text)

    def _pick(self, category: str, lines: list[str]) -> str:
        """Choose a line while avoiding back-to-back repeats in the same category."""
        if len(lines) <= 1:
            return lines[0]
        last = self._last_choice.get(category)
        pool = [line for line in lines if line != last] or lines
        chosen = self.rng.choice(pool)
        self._last_choice[category] = chosen
        return chosen

    def _set_mood(self, mood: str, emotion: EmotionState | None = None) -> None:
        self.mood = mood
        self.emotion = emotion or LEGACY_MOOD_TO_EMOTION.get(mood, EmotionState.NEUTRAL)

    def narrate_verified_move(
        self,
        board_before: chess.Board,
        move: chess.Move,
        *,
        by_rooki: bool = False,
        eval_before_white_pawns: float | None = None,
        eval_after_white_pawns: float | None = None,
        commentary_style: str | None = None,
    ) -> str:
        """Read verified board facts before & after `move` and narrate in Entertainer, Balanced, or Coach style."""
        story = analyze_move_story(
            board_before,
            move,
            eval_before_white_pawns=eval_before_white_pawns,
            eval_after_white_pawns=eval_after_white_pawns,
        )
        mode = (commentary_style or self.commentary_style).strip().lower()
        if mode not in {"entertainer", "balanced", "coach"}:
            mode = "entertainer"
        line = (
            self._narrate_coach(story, by_rooki=by_rooki)
            if mode == "coach"
            else self._narrate_entertainer(story, by_rooki=by_rooki, balanced=(mode == "balanced"))
        )
        safe = self.safe_line(line)
        self._moment("rooki_move" if by_rooki else "opponent_move", f"{story.mover_side} played {story.san}")
        return safe

    def _narrate_coach(self, s: MoveStory, *, by_rooki: bool) -> str:
        """Clear, grounded, serious board-reading commentary for study & analysis (non-entertainment)."""
        actor = "I played" if by_rooki else f"{s.mover_side} played"
        if s.headline == "checkmate":
            self._set_mood("victory" if by_rooki else "heartbreak", EmotionState.CELEBRATING if by_rooki else EmotionState.DISAPPOINTED)
            return f"{actor} {s.san} — checkmate! The king has no escape squares."
        if s.headline == "stalemate":
            self._set_mood("shy", EmotionState.NEUTRAL)
            return f"{actor} {s.san}, resulting in stalemate and a drawn game."
        if s.headline == "blunder":
            self._set_mood("heartbreak" if by_rooki else "curious", EmotionState.DISAPPOINTED if by_rooki else EmotionState.SURPRISED)
            if s.hung_own_piece:
                return f"{actor} {s.san}, leaving the {s.hung_own_piece} undefended — watch for an immediate tactical capture."
            delta = f" ({s.eval_delta_mover_pawns:+.1f})" if s.eval_delta_mover_pawns is not None else ""
            return f"{actor} {s.san}, which drops significant advantage{delta}; reassess king safety and loose pieces."
        if s.headline == "fork" and len(s.fork_targets) >= 2:
            self._set_mood("excited" if by_rooki else "dramatic", EmotionState.EXCITED if by_rooki else EmotionState.SURPRISED)
            return f"{actor} {s.san}, creating a fork against the {s.fork_targets[0]} and the {s.fork_targets[1]}."
        if s.headline == "discovered_check":
            self._set_mood("dramatic", EmotionState.SURPRISED)
            return f"{actor} {s.san}, unleashing a discovered check that forces an immediate defensive reply."
        if s.headline == "promotion" and s.promotion_piece:
            self._set_mood("excited", EmotionState.CELEBRATING)
            return f"{actor} {s.san}, promoting the pawn to a {s.promotion_piece} and shifting the {s.phase} decisively."
        if s.headline == "free_piece" and s.captured_piece:
            self._set_mood("excited" if by_rooki else "curious", EmotionState.CONFIDENT)
            return f"{actor} {s.san}, winning an undefended {s.captured_piece} on {s.to_square}."
        if s.headline == "queen_trade":
            self._set_mood("curious", EmotionState.THINKING)
            return f"{actor} {s.san}, trading queens on {s.to_square} and steering the position toward the {s.phase}."
        if s.headline == "pin":
            self._set_mood("smug" if by_rooki else "curious", EmotionState.CONFIDENT)
            return f"{actor} {s.san}, pinning an enemy piece and tying down the opponent's coordination."
        if s.headline == "castling":
            self._set_mood("smug", EmotionState.CONFIDENT)
            return f"{actor} {s.san}, securing king safety and connecting the rooks."
        if s.headline == "check":
            self._set_mood("dramatic", EmotionState.SURPRISED)
            return f"{actor} {s.san} with check, gaining tempo against the enemy king."
        if s.headline == "capture" and s.captured_piece:
            self._set_mood("curious", EmotionState.CURIOUS)
            tail = f" Note the threatened {s.threatened_enemy_piece}." if s.threatened_enemy_piece else ""
            return f"{actor} {s.san}, capturing the {s.captured_piece} on {s.to_square}.{tail}"
        if s.headline == "passed_pawn":
            self._set_mood("curious", EmotionState.CONFIDENT)
            return f"{actor} {s.san}, pushing the passed pawn to {s.to_square} to create a promotion threat."
        if s.headline == "rook_open_file":
            self._set_mood("smug", EmotionState.CONFIDENT)
            return f"{actor} {s.san}, claiming the open {s.to_square[0]}-file with the rook."
        if s.headline == "development":
            self._set_mood("happy", EmotionState.AMUSED)
            return f"{actor} {s.san}, developing the {s.moved_piece} toward active central squares."
        self._set_mood("curious", EmotionState.THINKING)
        if s.threatened_enemy_piece:
            return f"{actor} {s.san} in the {s.phase}, putting pressure on the {s.threatened_enemy_piece}."
        return f"{actor} {s.san}, improving the {s.moved_piece}'s placement on {s.to_square} in the {s.phase}."

    def _narrate_entertainer(self, s: MoveStory, *, by_rooki: bool, balanced: bool = False) -> str:
        """Charismatic, board-grounded streamer commentary (Normal or Evil Rooki)."""
        evil = self.is_evil
        if s.headline == "checkmate":
            if by_rooki:
                self._set_mood("victory", EmotionState.CELEBRATING)
                return self._pick("nar_mate_win", [
                    f"CHECKMATE! {s.san}! Chat, clip that right now — crown stays firmly on my head!",
                    f"BOOM! {s.san} seals the board! Somebody roll the victory confetti!",
                ] if not evil else [
                    f"CHECKMATE! {s.san}! Bow before Evil Rooki's tactical supremacy, mwaha!",
                    f"CURTAIN CALL! {s.san} ends the story! Chat, play the villain theme!",
                ])
            self._set_mood("heartbreak", EmotionState.SURPRISED)
            return self._pick("nar_mate_loss", [
                f"WAIT— {s.san}?! Nooo, my castle walls just collapsed! What a finish, GG!",
                f"{s.san}?! Chat, call the castle repair crew — checkmate on the board!",
            ])
        if s.headline == "stalemate":
            self._set_mood("shy", EmotionState.SURPRISED)
            return f"HOLD EVERYTHING— {s.san} is stalemate! Nobody wins, maximum chess plot twist!"
        if s.headline == "blunder":
            if by_rooki:
                self._set_mood("heartbreak", EmotionState.DISAPPOINTED)
                if s.hung_own_piece:
                    return f"WAIT— did I just leave my {s.hung_own_piece} hanging after {s.san}?! Chat, nobody look at {s.hung_own_piece.split()[-1]}!"
                return self.blunder_reaction(f"after {s.san}")
            self._set_mood("excited", EmotionState.SURPRISED)
            if s.hung_own_piece:
                return self._pick("nar_opp_hung", [
                    f"WAIT A SECOND— {s.san}?! Did {s.mover_side} just leave their {s.hung_own_piece} completely undefended?!",
                    f"HOLD ON, CHAT! After {s.san}, that {s.hung_own_piece} is sitting wide open — tactics radar is going crazy!",
                ])
            return self._pick("nar_opp_blunder", [
                f"WHOA— {s.san}?! Chat, the eval bar just did a backflip! There's a huge tactical opening here!",
                f"Hold everything! {s.san} looks super shaky — let's see if that gets punished right now!",
            ])
        if s.headline == "fork" and len(s.fork_targets) >= 2:
            t1, t2 = s.fork_targets[0], s.fork_targets[1]
            self._set_mood("excited" if by_rooki else "dramatic", EmotionState.EXCITED if by_rooki else EmotionState.SURPRISED)
            if by_rooki:
                return self._pick("nar_own_fork", [
                    f"FORK ALERT! {s.san} hits BOTH the {t1} and the {t2} — pick which one you love more!",
                    f"Ooh, sneaky double attack! {s.san} forks the {t1} and the {t2}!",
                ])
            return f"WHOA— {s.san} is a nasty fork hitting the {t1} and the {t2} at the exact same time!"
        if s.headline == "discovered_check":
            self._set_mood("dramatic", EmotionState.SURPRISED)
            return f"PLOT TWIST! {s.san} unleashes a discovered check — sneaky tactics on the board!"
        if s.headline == "promotion" and s.promotion_piece:
            self._set_mood("excited", EmotionState.CELEBRATING)
            return f"GRADUATION DAY! {s.san} promotes into a brand-new {s.promotion_piece} on {s.to_square}!"
        if s.headline == "free_piece" and s.captured_piece:
            self._set_mood("excited" if by_rooki else "angry", EmotionState.EXCITED if by_rooki else EmotionState.ANGRY)
            if by_rooki:
                return f"Free real estate! {s.san} scoops up an undefended {s.captured_piece} on {s.to_square}! Yoink!"
            return f"OUCH! {s.san} just grabbed a free {s.captured_piece} on {s.to_square}! That's gonna sting!"
        if s.headline == "queen_trade":
            self._set_mood("curious", EmotionState.CURIOUS)
            return self._pick("nar_qtrade", [
                f"Queens off the board with {s.san}! Welcome to the spicy {s.phase} arc!",
                f"Boom — queen trade on {s.to_square}! Now it's pure technique and Rook power!",
            ])
        if s.headline == "pin":
            self._set_mood("smug" if by_rooki else "curious", EmotionState.CONFIDENT)
            return f"Ooh, {s.san} locks down a pin! Somebody's piece just got glued to the board!"
        if s.headline == "castling":
            self._set_mood("smug", EmotionState.CONFIDENT)
            return self._pick("nar_castle", [
                f"{s.san}! Cozy fortress for the king and a rook sliding into the spotlight — my favorite combo!",
                f"Castle time with {s.san}! Royal crown secured, rooks ready to cook!",
            ])
        if s.headline == "check":
            self._set_mood("dramatic", EmotionState.SURPRISED)
            if by_rooki:
                return f"CHECK! {s.san}! Knock knock — just checking in on that king!"
            return f"WHOA, excuse me?! {s.san} with check! Personal space for the king, please!"
        if s.headline == "capture" and s.captured_piece:
            if by_rooki:
                self._set_mood("smug" if evil else "excited", EmotionState.CONFIDENT if evil else EmotionState.EXCITED)
                return self._pick("nar_own_cap", [
                    f"We take those! {s.san} claims the {s.captured_piece} on {s.to_square}!",
                    f"Snagged the {s.captured_piece} on {s.to_square} with {s.san}! Clean tactical scoop!",
                ])
            self._set_mood("angry", EmotionState.ANGRY)
            return self._pick("nar_opp_cap", [
                f"HEY! {s.san} just took the {s.captured_piece} on {s.to_square}! Gloves are officially OFF!",
                f"Not the {s.captured_piece} on {s.to_square}! {s.san} brings real spice to this {s.phase}!",
            ])
        if s.headline == "passed_pawn":
            self._set_mood("excited", EmotionState.CURIOUS)
            return f"Watch out — {s.san}! That passed pawn on {s.to_square} has main-character energy!"
        if s.headline == "rook_open_file":
            self._set_mood("smug", EmotionState.CONFIDENT)
            return f"{s.san}! Rook claiming the wide-open {s.to_square[0]}-file — certified Rooki energy!"
        if s.headline == "development":
            self._set_mood("happy", EmotionState.AMUSED)
            if balanced:
                return f"Clean development: {s.san} brings the {s.moved_piece} to {s.to_square} and eyes the center."
            return self._pick("nar_dev", [
                f"Smooth! {s.san} brings the {s.moved_piece} off the bench onto {s.to_square}!",
                f"{s.san}! Developing the {s.moved_piece} cleanly — building a real setup here!",
            ])
        # Quiet move with concrete board awareness (mentions threats or phase!)
        self._set_mood("smug" if (evil and by_rooki) else ("happy" if by_rooki else "curious"), EmotionState.AMUSED if by_rooki else EmotionState.CURIOUS)
        if s.threatened_enemy_piece:
            return f"Ooh, {s.san}! Quiet move, loud threat — eyes directly on the {s.threatened_enemy_piece}!"
        if balanced:
            return f"{s.mover_side} plays {s.san}, repositioning the {s.moved_piece} to {s.to_square} in the {s.phase}."
        return self._pick("nar_quiet", [
            f"{s.san}! Moving the {s.moved_piece} to {s.to_square} — quiet move, plotting something spicy!",
            f"Okay, {s.san}! Repositioning the {s.moved_piece} to {s.to_square} in this {s.phase} — let's see the plan!",
            f"Hmm, {s.san} puts the {s.moved_piece} on {s.to_square}. Clean, patient, and definitely scheming!",
        ])

    def _moment(self, kind: str, detail: str) -> None:
        if self.memory is not None:
            try:
                self.memory.record_moment(kind, detail)
            except Exception:
                pass

    def game_start(self) -> str:
        self._games_seen += 1
        self._set_mood("excited", EmotionState.EXCITED)
        try:
            stats = self.memory.stats() if self.memory is not None else {"games": 0}
        except Exception:
            stats = {"games": 0}
        if self.is_evil:
            self._set_mood("smug", EmotionState.CONFIDENT)
            lines = [
                "Mwahaha! Evil Rooki has claimed the board—chat, witness a masterclass in chaos!",
                "Fresh game, chat! Hope you brought snacks because my rooks are feeling theatrical tonight!",
                "New board loaded! Chat, place your bets on how many pawns survive my villain arc!",
            ]
        else:
            lines = [
                "Chat, we're so back! New board, shiny crown, immaculate vibes!",
                "Welcome back, chat, to the 64-square drama channel! I have a master plan. Allegedly!",
                "New game! Hydrate, stretch, and prepare for certified Rook-tier tactics!",
                "Okay chat, lock in! Let's get those open files and let the rooks cook!",
                "Fresh game! If anything chaotic happens, it was a strategic content decision!",
                "Chat, crown adjusted, headset on, 64 squares loaded! Let's make this a banger!",
            ]
        if stats.get("games", 0):
            lines.append(
                f"Returning to the board! Game number {stats['games'] + 1} of my chess training arc!"
            )
        line = self.safe_line(self._pick("game_start", lines))
        self._moment("game_start", line)
        return line

    def opponent_move(
        self,
        san: str,
        *,
        board_before: chess.Board | None = None,
        move: chess.Move | None = None,
        eval_before_white_pawns: float | None = None,
        eval_after_white_pawns: float | None = None,
        commentary_style: str | None = None,
    ) -> str:
        if board_before is not None and move is not None and move in board_before.legal_moves:
            return self.narrate_verified_move(
                board_before,
                move,
                by_rooki=False,
                eval_before_white_pawns=eval_before_white_pawns,
                eval_after_white_pawns=eval_after_white_pawns,
                commentary_style=commentary_style,
            )
        if "#" in san:
            self._set_mood("heartbreak", EmotionState.SURPRISED)
            line = self._pick("opp_mate", [
                f"WAIT— {san}?! Nooo, my castle walls just crumbled! GG!",
                f"{san}?! Chat, call the castle repair crew, I just got checkmated!",
            ])
        elif "+" in san:
            self._set_mood("dramatic", EmotionState.SURPRISED)
            line = self._pick("opp_check", [
                f"WHOA, excuse me?! {san}?! Personal space for my king, please!",
                f"Hey! {san}?! That's check! Rude, honestly!",
                f"Alarm bells! {san}! Okay, deep breath, let's shield the king!",
            ])
        elif san.startswith("O-O"):
            self._set_mood("curious", EmotionState.CURIOUS)
            line = self._pick("opp_castle", [
                f"Ooh, {san}! Respect—bringing a rook into the spotlight. My favorite piece!",
                f"They played {san}! Cozy castle, let's see if it holds up!",
            ])
        elif "x" in san:
            self._set_mood("angry", EmotionState.ANGRY)
            line = self._pick("opp_capture", [
                f"HEY! {san}?! Give that back, I was using that piece!",
                f"Not {san}! Chat, did you see that disrespect?! Gloves are OFF!",
                f"Ouch, {san}! Excuse me, I'm calling the chess police!",
            ])
        else:
            self._set_mood("curious", EmotionState.CURIOUS)
            line = self._pick("opp_move", [
                f"Oh? {san}? Chat, clip that—opponent has entered the plot!",
                f"They played {san}. Bold choice. I respect the confidence. Slightly.",
                f"{san}? Interesting! Let me put on my thinking crown for a second.",
                f"Okay, {san}. I'm listening, and I'm also plotting.",
                f"Hmm, {san}! Let's see what tactics are hiding in this position.",
                f"{san}! Clean move—alright, my turn to cook!",
            ])
        self._moment("opponent_move", f"Opponent played {san}")
        return line

    def own_move(
        self,
        board: chess.Board,
        move: chess.Move,
        *,
        tactics: tuple[str, ...] = (),
    ) -> str:
        san = board.san(move)
        after = board.copy()
        after.push(move)
        moved_piece = board.piece_at(move.from_square)
        is_rook_move = moved_piece is not None and moved_piece.piece_type == chess.ROOK

        if after.is_checkmate():
            self._set_mood("victory", EmotionState.CELEBRATING)
            if self.is_evil:
                line = self._pick("own_mate_evil", [
                    f"CHECKMATE! {san}! Bow before Evil Rooki's tactical supremacy, mwaha!",
                    f"AND SCENE! {san} closes the curtain! Chat, cue the villain theme music!",
                ])
            else:
                line = self._pick("own_mate", [
                    f"CHECKMATE! {san}! Chat, clip it! Crown stays firmly on my head!",
                    f"IT'S OVER! {san} seals the deal! Somebody roll the victory music!",
                    f"BOOM! {san}! Checkmate! That's going straight into the highlight reel!",
                ])
        elif "fork" in tactics:
            self._set_mood("excited", EmotionState.EXCITED)
            line = self._pick("own_fork", [
                f"Ooh, there's a sneaky trick here! {san} forks multiple pieces!",
                f"FORK ALERT! {san}! Sorry not sorry—pick which piece you love more!",
                f"Hehe, {san}! Double attack! Two targets, one problem!",
            ])
        elif "free_piece" in tactics:
            self._set_mood("excited", EmotionState.SURPRISED)
            line = self._pick("own_free", [
                f"Wait, did that piece just become free?! {san}! Thank you kindly!",
                f"Free real estate! {san}! Don't mind if I scoop that up!",
                f"Ooh, shiny free piece! {san}! Yoink!",
            ])
        elif board.is_castling(move):
            self._set_mood("smug", EmotionState.CONFIDENT)
            line = self._pick("own_castle", [
                "King secured and rook activated! Five-star castle service, ehe!",
                "Castling! The king gets a cozy fortress and the rook joins the party!",
                "Time to castle! Protecting the royal crown like a proper Rook!",
            ])
        elif move.promotion is not None:
            self._set_mood("excited", EmotionState.CELEBRATING)
            line = self._pick("own_promo", [
                f"PROMOTION! {san}! Look who just graduated from pawn school!",
                f"LEVEL UP! {san}! Welcome to the big leagues, little pawn!",
            ])
        elif board.is_capture(move):
            self._set_mood("smug" if self.is_evil else "excited", EmotionState.CONFIDENT if self.is_evil else EmotionState.EXCITED)
            if self.is_evil:
                line = self._pick("own_capture_evil", [
                    f"Yoink! {san}! Evil Rooki collects another tax from your position!",
                    f"Oh, were you attached to that piece? {san}! Too late, it's mine now!",
                ])
            else:
                line = self._pick("own_capture", [
                    f"We take those! {san}! Thank you for the generous donation!",
                    f"Chat, that's a capture! {san}! Inventory update: plus one!",
                    f"{san}! Respectfully, that piece is now part of my trophy shelf!",
                    f"Snagged it! {san}! Clean tactical scoop!",
                ])
        elif after.is_check():
            self._set_mood("dramatic", EmotionState.SURPRISED)
            line = self._pick("own_check", [
                f"CHECK! {san}! Cue the dramatic anime zoom!",
                f"Careful, your king's getting attention! {san} with check!",
                f"Knock knock! {san}! Just checking in on your king!",
            ])
        elif is_rook_move:
            self._set_mood("smug", EmotionState.CONFIDENT)
            line = self._pick("own_rook", [
                f"{san}! Signature Rook energy—sliding down the file with style!",
                f"Rook lift time! {san}! You already know this is my favorite piece!",
                f"{san}! Straight lines, zero hesitation, pure Rook power!",
            ])
        else:
            self._set_mood("smug" if self.is_evil else "happy", EmotionState.CONFIDENT if self.is_evil else EmotionState.AMUSED)
            if self.is_evil:
                line = self._pick("own_quiet_evil", [
                    f"{san}! A delightfully mischievous quiet move. Watch your back rank!",
                    f"Heh, {san}! Evil Rooki's plot thickens across all 64 squares!",
                    f"{san}! Everything is going according to my dramatic villain script!",
                ])
            else:
                line = self._pick("own_quiet", [
                    f"{san}! Totally calculated. Please do not audit the calculations!",
                    f"Okay, {san}! Moving with confidence—style points count too!",
                    f"{san}! Quiet move, loud intentions. Watch this!",
                    f"Chat, {san}! Rate the move—be nice, I'm still in my training arc!",
                    f"Let's go with {san}! Keeping everything solid and connected.",
                    f"Hmm, {san} looks super comfy! Let's play it!",
                ])
        line = self.safe_line(line)
        self._moment("rooki_move", f"Rooki played {san}")
        return line

    def eval_swing_reaction(self, delta_pawns: float, *, rooki_blundered: bool) -> str | None:
        """React to big verified evaluation swings (>= 2.5 pawns)."""
        if abs(delta_pawns) < 2.5:
            return None
        if rooki_blundered:
            return self.blunder_reaction(f"eval swung {delta_pawns:+.1f}")
        self._set_mood("excited", EmotionState.SURPRISED)
        return self._pick("opp_blunder", [
            "WAIT A SECOND! Chat, did the eval bar just skyrocket?! Let's punish this!",
            "Ooh, big opening! My tactics radar is beeping like crazy!",
            "Hold everything! Something huge just hung on the board!",
        ])

    def uncertain_board(self, detail: str = "") -> str:
        """Honest character-consistent admission when vision or state is not verified."""
        self._set_mood("curious", EmotionState.THINKING)
        if detail:
            return f"Hold on, I'm not completely sure about the board right now ({detail}). Waiting for a clean read."
        return "Hold on, I need a clearer look at the board before I touch anything."

    def opening_comment(self, opening_name: str) -> str:
        self._set_mood("smug", EmotionState.CONFIDENT)
        return self._pick("opening", [
            f"Ooh, the {opening_name}! Fancy opening theory has entered the chat!",
            f"Aha! The {opening_name}! I actually read a page of this book!",
            f"We've got the {opening_name} on the board! Time to look scholarly!",
        ])

    def game_end(self, status: str, *, rooki_won: bool | None = None) -> str:
        if rooki_won is True:
            line = self.victory_reaction()
        elif status in {"mate", "resign", "outoftime", "timeout", "cheat"}:
            self._set_mood("heartbreak", EmotionState.DISAPPOINTED)
            line = self._pick("game_loss", [
                "Nooo, my kingdom! Chat, I need a tiny blanket and a chess lesson!",
                "And that's the episode! Lost the game, gained massive character development!",
                "The board has spoken... and it was very rude. Let's check the review!",
                "Ouch, well played! Logging that straight into my notebook for the rematch!",
            ])
        elif status in {"draw", "stalemate", "insufficient", "repetition", "fiftyMoves"}:
            self._set_mood("shy", EmotionState.NEUTRAL)
            line = self._pick("game_draw", [
                "A draw! Nobody lost, everybody leveled up. Respectful fist bump!",
                "Peace treaty signed! The pieces are going home. GG!",
            ])
        else:
            self._set_mood("curious", EmotionState.CURIOUS)
            line = f"Game finished: {status}. Roll the VOD and open the notebook!"
        self._moment("game_end", f"Game finished with status {status}")
        return line

    def victory_reaction(self) -> str:
        self._set_mood("victory", EmotionState.CELEBRATING)
        return self._pick("victory", [
            "WE DID IT, CHAT! I'd like to thank my rooks, my knights, and my sparkling crown!",
            "GG! Okay, my heart was racing in all 64 squares, ehe!",
            "VICTORY! Clip it, save it, polish the Rook crown!",
            "Let's gooo! Every tactic paid off! Ready for a rematch whenever you are!",
        ])

    def blunder_reaction(self, detail: str = "") -> str:
        self._set_mood("heartbreak", EmotionState.DISAPPOINTED)
        suffix = f" ({detail})" if detail else ""
        if self.is_evil:
            return self.safe_line(self.rng.choice([
                f"Ahem! That was merely a theatrical villain handicap{suffix}! Do not laugh, chat!",
                f"Impossible! Someone sabotaged my master plan{suffix}! I demand a dramatic rematch!",
            ]))
        return self.safe_line(self.rng.choice([
            f"Okay, I would like to pretend that was planned{suffix}. Chat, look away!",
            f"My brain briefly disconnected from the server{suffix}. We learn, we grow, we cope!",
            f"Blunder arc?!{suffix} Please tell me there's a magical counter-tactic!",
        ]))

    def blush_reaction(self) -> str:
        """Cute bashful reaction for headpats, compliments, and kind chat messages."""
        self._set_mood("blush", EmotionState.SHY)
        return self._pick("blush", [
            "H-hey! Don't just headpat me in front of all of chat! ...Okay, maybe one more.",
            "Aww, stop it chat, you're making my rook crown overheat! Ehe!",
            "Wait, that's actually super sweet! Now I HAVE to find a brilliant move!",
            "Ehehe, thank you! You're officially my favorite spectator on the 64 squares!",
        ])

    def fired_up_reaction(self) -> str:
        """Playful tsundere competitive reaction to cheeky teasing or captures."""
        self._set_mood("angry", EmotionState.ANGRY)
        return self._pick("angry", [
            "Excuse me?! Watch this next move, I'm officially entering main-character mode!",
            "Oh, we're doing trash talk now?! Crown tightened—challenge accepted!",
            "Hey! That was NOT a blunder, that was a... very advanced gambit! Hmph!",
            "Don't underestimate a Rook! Straight files and zero mercy from here!",
        ])

    def level_up_reaction(self, level: int) -> str:
        self._set_mood("victory", EmotionState.CELEBRATING)
        return self._pick("level_up", [
            f"LEVEL UP!! Welcome to Level {level} of our chess training arc!!",
            f"DING DING! Level {level} unlocked! My rook crown is literally sparkling!",
        ])

    def chat_prompt(self) -> str:
        self._set_mood("happy", EmotionState.AMUSED)
        return self._pick("chat_prompt", [
            "Chat, drop your move predictions! I promise to only judge a tiny bit.",
            "Poll time: galaxy-brain plan or future blunder? Place your bets!",
            "Chat, give me one tip! If it works, I'm totally taking credit.",
        ])

    def answer_question(
        self,
        question: str,
        *,
        board: chess.Board | None = None,
        eval_text: str | None = None,
        last_move_san: str | None = None,
        opening_name: str | None = None,
        explanation: str | None = None,
    ) -> str:
        """Answer simple game questions strictly from verified live state."""
        q = question.casefold().strip()
        if any(k in q for k in ("turn", "whose move", "who moves")):
            if board is None:
                return self.uncertain_board("no verified board yet")
            side = "White" if board.turn == chess.WHITE else "Black"
            return f"It's {side}'s turn on the verified board."
        if any(k in q for k in ("opening", "defense", "gambit")):
            if opening_name:
                return f"We're playing the {opening_name}."
            return "I don't have a verified named opening for this position yet."
        if any(k in q for k in ("eval", "winning", "score", "ahead")):
            if eval_text:
                return f"Verified engine evaluation: {eval_text}."
            return "I don't have a verified engine evaluation right now."
        if any(k in q for k in ("why", "explain", "idea")):
            if explanation:
                return explanation
            return "I haven't explained a move yet — ask again right after my next move!"
        if any(k in q for k in ("last move", "previous move", "just played")):
            if last_move_san:
                return f"The last verified move was {last_move_san}."
            return "No verified moves have been recorded yet."
        if any(k in q for k in ("headpat", "pat pat", "cute", "adorable", "love you", "good job", "best")):
            return self.blush_reaction()
        if any(k in q for k in ("blunder", "washed", "skill issue", "losing", "too easy", "trash")):
            return self.fired_up_reaction()
        return "I'm locked in on the chessboard! Ask me about the turn, opening, last move, or eval."

    def memory_recap(self) -> str:
        if self.memory is None:
            return "My notebook isn't connected yet. Tragic, honestly."
        return self.memory.context_summary()
