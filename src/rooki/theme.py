"""Rooki signature UI design system, palette tokens, and animated Tk PNGTuber widget.

Colors are sampled directly from Rooki's character design:
- Royal Obsidian Plum (window backgrounds)
- Deep Velvet & Amethyst Card (headers, panels, cards)
- Rooki Lavender & Soft Lilac (brand accents, twin-tails, focus highlights)
- Crown Gold (XP, victories, key CTAs, highlights)
- Checkered Ivory & Slate (board elegance & crisp readability)
- Evil Crimson-Violet (active when Evil Rooki mode is enabled)
"""
from __future__ import annotations

import math
from pathlib import Path
import random
import time
from typing import Callable

from .avatar_assets import AVATAR_ASSETS_DIR, load_smooth_tk_image


class RookiPalette:
    """Single source of truth for Rooki's desktop & overlay brand colors."""

    BG_DARK = "#0f0b1a"        # Royal Obsidian Plum (root window)
    BG_HEADER = "#17112a"      # Deep Velvet (hero headers / top bars)
    BG_PANEL = "#161124"       # Tab / workspace background
    BG_CARD = "#201836"        # Amethyst Card
    BG_CARD_ALT = "#261d40"    # Slightly raised card / commentary box
    BG_INPUT = "#130e21"       # Recessed entry / text / listbox
    BG_STAGE = "#1a1230"       # PNGTuber showcase stage
    BG_EVIL_STAGE = "#290d1f"  # Evil Rooki stage backdrop
    BG_FOOTER = "#0b0814"      # Bottom status bar

    BORDER = "#3f2e66"         # Crisp violet border
    BORDER_SOFT = "#2f224d"    # Subtle inner divider
    BORDER_GLOW = "#a855f7"    # Active / focused border

    TEXT = "#f5f3ff"           # Checkered Ivory (primary text)
    TEXT_MUTED = "#c4b5dc"     # Soft Lilac (labels / descriptions)
    TEXT_SUBTLE = "#9281b5"    # Muted Violet (hints / captions)

    LAVENDER = "#c084fc"       # Signature Rooki hair accent
    ORCHID = "#e879f9"         # Speaking pulse glow
    VIOLET = "#7c3aed"         # Primary Rooki button
    VIOLET_HOVER = "#9333ea"

    GOLD = "#fbbf24"           # Rook crown gold
    GOLD_SOFT = "#fde68a"
    GOLD_BTN = "#b45309"
    GOLD_HOVER = "#d97706"

    EMERALD = "#15803d"        # Play / Ready / Live CTA
    EMERALD_HOVER = "#16a34a"
    EMERALD_TEXT = "#6ee7b7"

    SKY_BTN = "#1d4ed8"        # Copy / info utility CTA
    SKY_HOVER = "#2563eb"

    EVIL = "#be123c"           # Evil Rooki primary
    EVIL_HOVER = "#e11d48"
    EVIL_GLOW = "#fb7185"

    DANGER = "#9f1239"         # E-STOP / Delete
    DANGER_HOVER = "#be123c"

    SEC_BTN = "#312550"        # Secondary flat button
    SEC_HOVER = "#42326b"
    GHOST_BTN = "#251c3d"
    GHOST_HOVER = "#352856"

    # Mood border/glow colors shared across AnimatedAvatarCanvas & badges
    MOOD_GLOW: dict[str, str] = {
        "idle": "#7c3aed",
        "happy": "#c084fc",
        "amused": "#c084fc",
        "speaking": "#e879f9",
        "excited": "#fbbf24",
        "victory": "#fbbf24",
        "celebrating": "#fbbf24",
        "smug": "#a855f7",
        "confident": "#a855f7",
        "wink": "#f472b6",
        "blush": "#f472b6",
        "shy": "#f472b6",
        "surprised": "#facc15",
        "dramatic": "#facc15",
        "angry": "#f43f5e",
        "frustrated": "#f43f5e",
        "cry": "#60a5fa",
        "heartbreak": "#60a5fa",
        "disappointed": "#60a5fa",
        "evil": "#e11d48",
    }


BUTTON_VARIANTS: dict[str, tuple[str, str, str]] = {
    # variant: (bg, hover_bg, fg)
    "primary": (RookiPalette.VIOLET, RookiPalette.VIOLET_HOVER, "#ffffff"),
    "success": (RookiPalette.EMERALD, RookiPalette.EMERALD_HOVER, "#ffffff"),
    "gold": (RookiPalette.GOLD_BTN, RookiPalette.GOLD_HOVER, "#fffbeb"),
    "sky": (RookiPalette.SKY_BTN, RookiPalette.SKY_HOVER, "#ffffff"),
    "evil": (RookiPalette.EVIL, RookiPalette.EVIL_HOVER, "#ffffff"),
    "danger": (RookiPalette.DANGER, RookiPalette.DANGER_HOVER, "#ffffff"),
    "secondary": (RookiPalette.SEC_BTN, RookiPalette.SEC_HOVER, RookiPalette.TEXT),
    "ghost": (RookiPalette.GHOST_BTN, RookiPalette.GHOST_HOVER, RookiPalette.TEXT_MUTED),
    "pat": ("#be185d", "#db2777", "#ffffff"),
}


def apply_rooki_window_icon(root, tk_mod) -> object | None:
    """Attach Rooki's transparent crown avatar as the window/taskbar icon (returns PhotoImage ref)."""
    icon_path: Path = AVATAR_ASSETS_DIR / "rooki_icon.png"
    if not icon_path.is_file():
        return None
    try:
        img = load_smooth_tk_image(icon_path, 64, tk_mod)
        root.iconphoto(True, img)
        root._rooki_window_icon = img  # prevent garbage collection
        return img
    except Exception:
        return None


def apply_rooki_ttk_style(root, ttk_mod) -> None:
    """Apply cohesive Rooki Royal Plum & Lavender styling to ttk widgets and dropdown lists."""
    style = ttk_mod.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    p = RookiPalette
    style.configure("TFrame", background=p.BG_PANEL)
    style.configure("TNotebook", background=p.BG_DARK, borderwidth=0, tabmargins=(2, 4, 2, 0))
    style.configure(
        "TNotebook.Tab",
        background=p.BG_CARD,
        foreground=p.TEXT_MUTED,
        padding=(14, 8),
        font=("Segoe UI", 9, "bold"),
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", p.VIOLET), ("active", p.SEC_HOVER)],
        foreground=[("selected", "#ffffff"), ("active", p.TEXT)],
    )
    style.configure(
        "TCombobox",
        fieldbackground=p.BG_INPUT,
        background=p.SEC_BTN,
        foreground=p.TEXT,
        arrowcolor=p.LAVENDER,
        bordercolor=p.BORDER,
        lightcolor=p.BORDER,
        darkcolor=p.BORDER,
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", p.BG_INPUT), ("active", p.BG_CARD_ALT)],
        foreground=[("readonly", p.TEXT)],
        background=[("active", p.SEC_HOVER)],
        bordercolor=[("focus", p.LAVENDER)],
    )
    style.configure(
        "Vertical.TScrollbar",
        background=p.SEC_BTN,
        troughcolor=p.BG_DARK,
        bordercolor=p.BG_DARK,
        arrowcolor=p.LAVENDER,
        width=11,
    )
    style.map("Vertical.TScrollbar", background=[("active", p.VIOLET)])

    # Ensure Combobox popdown menus match the Rooki dark plum theme
    try:
        root.option_add("*TCombobox*Listbox.background", p.BG_CARD)
        root.option_add("*TCombobox*Listbox.foreground", p.TEXT)
        root.option_add("*TCombobox*Listbox.selectBackground", p.VIOLET)
        root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))
    except Exception:
        pass


def make_checkered_bar(parent, tk_mod, *, height: int = 4, evil: bool = False):
    """Draw Rooki's signature subtle chessboard hairline accent bar."""
    bar = tk_mod.Canvas(
        parent,
        height=height,
        bg=RookiPalette.BG_DARK,
        highlightthickness=0,
        bd=0,
    )

    def _redraw(event=None) -> None:
        w = max(1, bar.winfo_width() if event is None else event.width)
        bar.delete("all")
        cell = 16
        c_a = RookiPalette.EVIL_GLOW if evil else RookiPalette.LAVENDER
        c_b = "#3a1026" if evil else "#2b2048"
        c_gold = RookiPalette.GOLD
        cols = (w // cell) + 2
        for i in range(cols):
            color = c_gold if (i % 13 == 0) else (c_a if i % 2 == 0 else c_b)
            bar.create_rectangle(i * cell, 0, (i + 1) * cell, height, fill=color, outline="")

    bar.bind("<Configure>", _redraw)
    bar._rooki_redraw_check = _redraw  # type: ignore[attr-defined]
    return bar


def make_card(parent, tk_mod, *, bg: str = RookiPalette.BG_CARD, pad_x: int = 14, pad_y: int = 11, border: str = RookiPalette.BORDER):
    """Create a crisp bordered Rooki card frame."""
    return tk_mod.Frame(
        parent,
        bg=bg,
        padx=pad_x,
        pady=pad_y,
        highlightthickness=1,
        highlightbackground=border,
        highlightcolor=RookiPalette.LAVENDER,
    )


def bind_button_hover(btn, base_bg: str, hover_bg: str) -> None:
    """Add smooth cursor + hover color feedback without changing layout geometry."""
    try:
        btn.configure(cursor="hand2")
    except Exception:
        pass

    def _enter(_e) -> None:
        try:
            if str(btn.cget("state")) != "disabled":
                btn.configure(bg=hover_bg)
        except Exception:
            pass

    def _leave(_e) -> None:
        try:
            btn.configure(bg=base_bg)
        except Exception:
            pass

    btn.bind("<Enter>", _enter, add="+")
    btn.bind("<Leave>", _leave, add="+")


def make_button(
    parent,
    tk_mod,
    text: str,
    command,
    *,
    variant: str = "secondary",
    padx: int = 10,
    pady: int = 6,
    font=("Segoe UI", 9, "bold"),
    textvariable=None,
    state: str = "normal",
):
    """Create a flat, hover-responsive Rooki-themed button."""
    bg, hover_bg, fg = BUTTON_VARIANTS.get(variant, BUTTON_VARIANTS["secondary"])
    kwargs = dict(
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=fg,
        disabledforeground="#6f628c",
        relief="flat",
        bd=0,
        padx=padx,
        pady=pady,
        font=font,
        state=state,
    )
    if textvariable is not None:
        kwargs["textvariable"] = textvariable
    else:
        kwargs["text"] = text
    btn = tk_mod.Button(parent, **kwargs)
    bind_button_hover(btn, bg, hover_bg)
    return btn


class AnimatedAvatarCanvas:
    """Lightweight animated 2D PNGTuber Canvas widget for desktop Tk apps.

    Features smooth idle breathing, RMS speaking bounce, glowing mood halo ring,
    Evil Rooki crimson-violet aura, and clickable headpat heart bursts!
    """

    def __init__(
        self,
        parent,
        tk_mod,
        sprites: dict[str, object],
        *,
        size: int = 132,
        bg: str = RookiPalette.BG_STAGE,
        on_headpat: Callable[[], None] | None = None,
    ) -> None:
        self._tk = tk_mod
        self.sprites = sprites
        self.size = int(size)
        self.pad = 10
        self.bg = bg
        self._on_headpat = on_headpat

        dim = self.size + self.pad * 2
        self.canvas = tk_mod.Canvas(
            parent,
            width=dim,
            height=dim + 6,
            bg=bg,
            highlightthickness=2,
            highlightbackground=RookiPalette.VIOLET,
            bd=0,
            cursor="hand2" if on_headpat is not None else "arrow",
        )
        cx = dim // 2
        cy = dim // 2 + 2
        r = max(24, self.size // 2 - 2)
        self._cx = cx
        self._cy = cy
        self._halo_outer = self.canvas.create_oval(
            cx - r, cy - r + 4, cx + r, cy + r + 4,
            fill="#271a47", outline="", width=0,
        )
        self._halo_inner = self.canvas.create_oval(
            cx - int(r * 0.8), cy - int(r * 0.8) + 6,
            cx + int(r * 0.8), cy + int(r * 0.8) + 6,
            fill="#342161", outline="", width=0,
        )
        self._last_key = "idle" if "idle" in sprites else next(iter(sprites), "")
        first_img = sprites.get(self._last_key)
        if first_img is not None:
            self._img_id = self.canvas.create_image(cx, cy + 4, image=first_img, anchor="center")
        else:
            self._img_id = self.canvas.create_text(cx, cy, text="♟ ROOKI", fill=RookiPalette.LAVENDER)

        # Tiny pooled heart/sparkle canvas particles for click headpats (max 10)
        self._particles: list[dict] = []
        self._phase_y = 0.0
        self._phase_x = 0.0
        self._last_border = RookiPalette.VIOLET
        self._last_bg = bg

        if on_headpat is not None:
            self.canvas.bind("<Button-1>", self._handle_click)

    def _handle_click(self, _event=None) -> None:
        self.spawn_burst("♥", RookiPalette.MOOD_GLOW["blush"], count=6)
        if self._on_headpat is not None:
            try:
                self._on_headpat()
            except Exception:
                pass

    def spawn_burst(self, glyph: str = "♥", color: str = "#f472b6", count: int = 5) -> None:
        for _ in range(min(count, max(0, 10 - len(self._particles)))):
            cid = self.canvas.create_text(
                self._cx + random.uniform(-self.size * 0.34, self.size * 0.34),
                self._cy + random.uniform(-self.size * 0.15, self.size * 0.18),
                text=glyph,
                fill=color,
                font=("Segoe UI Symbol", random.randint(12, 16), "bold"),
            )
            self._particles.append({
                "id": cid,
                "vx": random.uniform(-0.8, 0.8),
                "vy": random.uniform(-2.6, -1.4),
                "life": 0,
                "max_life": random.randint(10, 18),
            })

    def update_frame(
        self,
        sprite_key: str,
        *,
        speaking: bool = False,
        rms: float = 0.0,
        mood: str = "idle",
        evil: bool = False,
        now: float | None = None,
    ) -> None:
        """Advance smooth breathing, speaking RMS bounce, aura glow, and particles."""
        t = time.monotonic() if now is None else float(now)

        # Swap sprite only when changed
        if sprite_key in self.sprites and sprite_key != self._last_key:
            self.canvas.itemconfigure(self._img_id, image=self.sprites[sprite_key])
            self._last_key = sprite_key

        # Smooth organic idle breath + audio-reactive speaking hop
        amp = max(0.0, min(1.0, float(rms))) if speaking else 0.0
        target_y = math.sin(t * 2.1) * 2.5 - (amp * 9.0) - (1.8 if speaking else 0.0)
        target_x = math.sin(t * 0.95) * 1.4
        if mood in {"angry", "surprised"}:
            target_x += math.sin(t * 28.0) * 2.6
        elif mood in {"excited", "victory", "celebrating"}:
            target_y -= abs(math.sin(t * 5.8)) * 4.2

        self._phase_y += (target_y - self._phase_y) * 0.42
        self._phase_x += (target_x - self._phase_x) * 0.42
        self.canvas.coords(self._img_id, self._cx + self._phase_x, self._cy + 4 + self._phase_y)

        # Backdrop & halo glow match mood + Evil profile
        bg_col = RookiPalette.BG_EVIL_STAGE if evil else self.bg
        if bg_col != self._last_bg:
            self._last_bg = bg_col
            self.canvas.configure(bg=bg_col)
            self.canvas.itemconfigure(self._halo_outer, fill="#3f1028" if evil else "#271a47")
            self.canvas.itemconfigure(self._halo_inner, fill="#581434" if evil else "#342161")

        border_col = (
            RookiPalette.EVIL_GLOW
            if evil
            else (
                RookiPalette.ORCHID
                if speaking
                else RookiPalette.MOOD_GLOW.get(mood, RookiPalette.VIOLET)
            )
        )
        if border_col != self._last_border:
            self._last_border = border_col
            self.canvas.configure(highlightbackground=border_col)

        # Step floating heart/sparkle particles
        alive: list[dict] = []
        for p in self._particles:
            p["life"] += 1
            if p["life"] >= p["max_life"]:
                self.canvas.delete(p["id"])
                continue
            self.canvas.move(p["id"], p["vx"], p["vy"])
            alive.append(p)
        self._particles = alive
