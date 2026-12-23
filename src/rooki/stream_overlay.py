"""Local OBS browser-source overlays featuring Rooki's 2D Anime Rook VTuber avatar.

Endpoints (loopback 127.0.0.1 only):
- `/` or `/overlay` : Full Rooki AI Streamer HUD (live 2D anime VTuber + captions + eval + game info)
- `/avatar`         : Transparent full-size animated 2D Anime Rook VTuber model (for OBS corner!)
- `/captions`       : Stream-ready commentary subtitle bar
- `/assets/<file>`  : Transparent RGBA VTuber expression PNG sprites (`rooki_idle.png`, etc.)
- `/state`          : Live JSON state snapshot
"""
from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from typing import Any


from .avatar_assets import ALLOWED_AVATAR_FILES as _ALLOWED_AVATAR_FILES, AVATAR_ASSETS_DIR


_VTUBER_STAGE_JS = """
const faces={happy:"🌸",excited:"✨",curious:"👀",dramatic:"⚡",smug:"😏",victory:"👑",heartbreak:"🥺",shy:"🌷",angry:"💢",wink:"😉"};
let isBlinking = false;
let isWinking = false;
let localHeadpatUntil = 0;
let latestState = { emotion: 'amused', mood: 'happy', avatar_state: 'idle', lip_mouth: 'closed', lip_rms: 0, active_effects: [], profile: 'normal', avatar_zoom: 1.0, low_effects: false, reduced_motion: false, potato_mode: false, overlay_target_fps: 60 };
const urlParams = new URLSearchParams(window.location.search);
const urlLowEffects = urlParams.get('low_effects') === '1' || urlParams.get('low_effects') === 'true';
const urlPotato = urlParams.get('potato') === '1' || urlParams.get('potato') === 'true';
const mediaReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const MAX_PARTICLES_FULL = 80;
const MAX_PARTICLES_LOW = 24;
const MAX_PARTICLES_POTATO = 12;
const particles = [];
const rings = [];
const spawnedEffects = new Set();
const spring = {
  x: 0, vx: 0,
  y: 0, vy: 0,
  rotZ: 0, vrotZ: 0,
  rotY: 0, vrotY: 0,
  rotX: 0, vrotX: 0,
  squash: 0, vsquash: 0,
  zoom: 1, vzoom: 0
};
const eqLevels = [0.12, 0.12, 0.12, 0.12];
let lastRafTs = performance.now();
let lastRenderTs = 0;
let prevRms = 0;
let lastEmotionKey = '';
let nodSide = 1;
let lastNoteSpawn = 0;
let lastAmbientSpawn = 0;
const MOUTH_SPRITES = new Set([
  '/assets/rooki_idle.png', '/assets/rooki_mouth_half.png', '/assets/rooki_happy.png', '/assets/rooki_blink.png',
  '/assets/rooki_smug.png', '/assets/rooki_smug_half.png', '/assets/rooki_smug_talk.png',
  '/assets/rooki_evil.png', '/assets/rooki_evil_half.png', '/assets/rooki_evil_talk.png'
]);

const spriteForState = (state) => {
  if (performance.now() < localHeadpatUntil) {
    return '/assets/rooki_blush.png';
  }
  const key = (state.emotion || state.mood || 'amused').toLowerCase();
  const speaking = state.avatar_state === 'speaking';
  const mouth = speaking ? (state.lip_mouth || 'closed') : 'closed';
  const isOpen = speaking && mouth !== 'closed';
  const isEvil = (state.profile || 'normal').toLowerCase() === 'evil';
  if (key === 'surprised' || key === 'dramatic') return '/assets/rooki_surprised.png';
  if (key === 'angry' || key === 'frustrated') return '/assets/rooki_angry.png';
  if (key === 'cry' || key === 'heartbreak' || key === 'disappointed') return '/assets/rooki_cry.png';
  if (key === 'excited' || key === 'victory' || key === 'celebrating') {
    if (isEvil) {
      if (mouth === 'wide_open') return '/assets/rooki_evil_talk.png';
      if (mouth === 'half_open') return '/assets/rooki_evil_half.png';
      return '/assets/rooki_evil.png';
    }
    return '/assets/rooki_excited.png';
  }
  if (key === 'wink') return isOpen ? '/assets/rooki_happy.png' : '/assets/rooki_wink.png';
  if (key === 'blush' || key === 'shy') {
    if (mouth === 'wide_open') return '/assets/rooki_happy.png';
    if (mouth === 'half_open') return '/assets/rooki_mouth_half.png';
    return '/assets/rooki_blush.png';
  }
  if (isEvil) {
    if (isBlinking && !isOpen) return '/assets/rooki_blink.png';
    if (mouth === 'wide_open') return '/assets/rooki_evil_talk.png';
    if (mouth === 'half_open') return '/assets/rooki_evil_half.png';
    return '/assets/rooki_evil.png';
  }
  if (isBlinking && !isOpen) return '/assets/rooki_blink.png';
  if (isWinking && !isOpen && key !== 'thinking' && key !== 'curious') return '/assets/rooki_wink.png';
  if (key === 'thinking' || key === 'curious' || key === 'smug' || key === 'confident') {
    if (mouth === 'wide_open') return '/assets/rooki_smug_talk.png';
    if (mouth === 'half_open') return '/assets/rooki_smug_half.png';
    return '/assets/rooki_smug.png';
  }
  if (mouth === 'wide_open') return '/assets/rooki_happy.png';
  if (mouth === 'half_open') return '/assets/rooki_mouth_half.png';
  return '/assets/rooki_idle.png';
};

function spawnRing(color, maxR) {
  if (rings.length >= 6) rings.shift();
  rings.push({ life: 0, ttl: 0.78, color: color || '#fde68a', maxR: maxR || 0.48 });
}

function spawnEffectBurst(effectName, lowEffects) {
  const cap = lowEffects ? MAX_PARTICLES_LOW : MAX_PARTICLES_FULL;
  const countMap = { golden_sparkles: 16, chess_pieces: 10, checkmate_burst: 24, rain_shake: 18, hearts: 14, star_burst: 16, accent_pulse: 8, evil_aura: 8 };
  const n = Math.min(cap - particles.length, Math.max(2, Math.round((countMap[effectName] || 10) * (lowEffects ? 0.45 : 1.0))));
  const glyphs = {
    golden_sparkles: ['✦','★','✧'],
    chess_pieces: ['♟','♞','♜','♛'],
    checkmate_burst: ['👑','✦','♜','★'],
    rain_shake: ['💧','│'],
    hearts: ['♥','💕','✿'],
    star_burst: ['★','✦','✧'],
    accent_pulse: ['⚡','!'],
    evil_aura: ['✦','♦']
  }[effectName] || ['✦'];
  const colors = {
    golden_sparkles: '#fde68a',
    chess_pieces: '#e9d5ff',
    checkmate_burst: '#fbbf24',
    rain_shake: '#93c5fd',
    hearts: '#f472b6',
    star_burst: '#fef08a',
    accent_pulse: '#facc15',
    evil_aura: '#fb7185'
  };
  if (effectName === 'checkmate_burst' || effectName === 'golden_sparkles' || effectName === 'accent_pulse' || effectName === 'evil_aura') {
    spawnRing(colors[effectName], effectName === 'checkmate_burst' ? 0.52 : 0.42);
  }
  for (let i = 0; i < n; i++) {
    const isRain = effectName === 'rain_shake';
    particles.push({
      x: isRain ? Math.random() : (0.24 + Math.random() * 0.52),
      y: isRain ? (Math.random() * 0.2) : (0.34 + Math.random() * 0.36),
      vx: isRain ? (Math.random() - 0.5) * 0.08 : (Math.random() - 0.5) * 0.62,
      vy: isRain ? (0.45 + Math.random() * 0.45) : (-0.34 - Math.random() * 0.52),
      life: 0,
      ttl: 1.0 + Math.random() * 1.15,
      size: 13 + Math.random() * 10,
      glyph: glyphs[i % glyphs.length],
      color: colors[effectName] || '#fde68a'
    });
  }
}

function triggerEmotionImpulse(key) {
  if (key === 'excited' || key === 'victory' || key === 'celebrating') {
    spring.vy -= 145;
    spring.vsquash += 2.0;
  } else if (key === 'surprised' || key === 'dramatic') {
    spring.vy -= 120;
    spring.vrotX -= 24;
    spring.vsquash += 1.6;
  } else if (key === 'angry' || key === 'frustrated') {
    spring.vx += 110 * nodSide;
    spring.vrotZ += 40 * nodSide;
    nodSide *= -1;
  } else if (key === 'blush' || key === 'shy' || key === 'wink') {
    spring.vrotZ += 28;
    spring.vy += 26;
  } else if (key === 'cry' || key === 'heartbreak' || key === 'disappointed') {
    spring.vy += 70;
    spring.vrotX += 18;
  } else if (key === 'smug' || key === 'confident') {
    spring.vrotZ -= 24;
    spring.vrotY += 20;
  }
}

function fitHiDpiCanvas(canvas) {
  const dpr = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
  const rect = canvas.getBoundingClientRect();
  if (rect.width < 4 || rect.height < 4) return null;
  const tw = Math.round(rect.width * dpr);
  const th = Math.round(rect.height * dpr);
  if (canvas.width !== tw || canvas.height !== th) {
    canvas.width = tw;
    canvas.height = th;
  }
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w: rect.width, h: rect.height };
}

function stepAnimation(ts) {
  try {
    const potato = urlPotato || !!(latestState && latestState.potato_mode);
    const targetFps = potato ? 24 : Math.max(12, Math.min(60, Number((latestState && latestState.overlay_target_fps) || 60)));
    const minFrameMs = 1000.0 / targetFps;
    if (lastRenderTs && (ts - lastRenderTs) < (minFrameMs - 1.5)) {
      requestAnimationFrame(stepAnimation);
      return;
    }
    lastRenderTs = ts;
    const rawDt = (ts - lastRafTs) / 1000.0;
    lastRafTs = ts;
    const dt = Math.max(0, Math.min(0.05, rawDt));
    const reduced = mediaReduced || !!(latestState && latestState.reduced_motion);
    const lowFx = potato || urlLowEffects || !!(latestState && latestState.low_effects);
    document.body.classList.toggle('potato', potato);

    const speaking = latestState && latestState.avatar_state === 'speaking';
    const rms = speaking ? Math.max(0, Math.min(1, Number(latestState.lip_rms || 0))) : 0;

    // Drive real audio-reactive 4-bar visualizer heights cleanly
    const waveBars = document.querySelectorAll('#voiceWave i');
    if (waveBars.length === 4) {
      const tEq = ts / 1000.0;
      waveBars.forEach((bar, i) => {
        const mod = speaking ? (0.45 + 0.55 * Math.abs(Math.sin(tEq * (7.5 + i * 2.1) + i))) : 0.12;
        const target = speaking ? Math.max(0.22, Math.min(1.0, rms * 2.3 * mod)) : 0.12;
        eqLevels[i] += (target - eqLevels[i]) * Math.min(1.0, dt * 18.0);
        bar.style.height = Math.round(3 + eqLevels[i] * 12) + 'px';
      });
    }

    if (!document.hidden && !reduced) {
      const rig = document.getElementById('rookiRig') || document.getElementById('rookiImg');
      const halo = document.getElementById('rookiHalo');
      const energy = Math.max(0, Math.min(1, Number(latestState.motion_energy || 0)));
      const look = (latestState && latestState.look_target) || 'camera';
      const profile = (latestState && latestState.profile || 'normal').toLowerCase();
      const key = (latestState && (latestState.emotion || latestState.mood) || 'amused').toLowerCase();
      const t = ts / 1000.0;

      // Crisp syllable-attack head nods + floating musical notes
      const dRms = rms - prevRms;
      prevRms = rms;
      if (speaking && dRms > 0.06) {
        spring.vy -= Math.min(92, dRms * 255);
        spring.vsquash += Math.min(1.35, dRms * 3.6);
        spring.vrotZ += nodSide * Math.min(26, dRms * 82);
        nodSide *= -1;
        if (!lowFx && (t - lastNoteSpawn) > 0.52 && particles.length < MAX_PARTICLES_FULL - 4) {
          lastNoteSpawn = t;
          particles.push({
            x: 0.72 + Math.random() * 0.14,
            y: 0.28 + Math.random() * 0.15,
            vx: 0.06 + Math.random() * 0.08,
            vy: -0.22 - Math.random() * 0.16,
            life: 0, ttl: 1.15, size: 13 + Math.random() * 5,
            glyph: profile === 'evil' ? '✦' : (nodSide > 0 ? '♪' : '♫'),
            color: profile === 'evil' ? '#fb7185' : '#e9d5ff'
          });
        }
      }

      // Unified emotion motion targets (no fighting CSS keyframes!)
      const breath = Math.sin(t * 1.68) * 2.1 + Math.sin(t * 0.71) * 0.85;
      const idleDriftX = Math.sin(t * 0.67) * 2.0 + Math.cos(t * 0.39) * 1.0;
      const idleTiltZ = Math.sin(t * 1.05) * 1.1 + Math.cos(t * 0.51) * 0.6;
      const gazeX = look === 'board' ? -5.0 : (look === 'chat' ? 5.0 : 0.0);
      const gazeRotY = look === 'board' ? -7.0 : (look === 'chat' ? 7.0 : (Math.sin(t * 0.45) * 1.7));

      let moodX = 0, moodY = 0, moodTilt = 0, moodPitchX = 0;
      if (key === 'excited' || key === 'victory' || key === 'celebrating') {
        moodY = -Math.abs(Math.sin(t * 5.2)) * 5.5;
        moodTilt = Math.sin(t * 5.2) * 2.4;
      } else if (key === 'surprised' || key === 'dramatic') {
        moodPitchX = -3.4;
        moodX = Math.sin(t * 24.0) * 1.8 * Math.max(0.25, energy);
      } else if (key === 'angry' || key === 'frustrated') {
        moodX = Math.sin(t * 26.0) * 2.4;
        moodTilt = -1.6;
      } else if (key === 'blush' || key === 'shy' || performance.now() < localHeadpatUntil) {
        moodTilt = Math.sin(t * 2.9) * 3.0;
        moodY = 1.2;
      } else if (key === 'cry' || key === 'heartbreak' || key === 'disappointed') {
        moodY = 3.2 + Math.sin(t * 1.8) * 1.8;
        moodPitchX = 4.6;
      } else if (key === 'smug' || key === 'confident') {
        moodTilt = -2.4;
      }

      const targetX = idleDriftX + gazeX + moodX;
      const targetY = breath + moodY - (rms * 8.5) - (energy * 2.2) + (isBlinking ? 1.5 : 0);
      const targetRotZ = idleTiltZ + moodTilt + (rms * Math.sin(t * 8.0) * 2.0);
      const targetRotY = gazeRotY;
      const targetRotX = moodPitchX - (rms * 2.2);
      const targetSquash = (rms * 0.04) + (Math.sin(t * 1.68) * 0.011);
      const targetZoom = Math.max(0.85, Math.min(1.25, Number((latestState && latestState.avatar_zoom) || 1.0))) + rms * 0.02;

      // Damped harmonic spring integration across all axes
      spring.vx += (105 * (targetX - spring.x) - 15 * spring.vx) * dt;
      spring.x += spring.vx * dt;
      spring.vy += (150 * (targetY - spring.y) - 16.5 * spring.vy) * dt;
      spring.y += spring.vy * dt;
      spring.vrotZ += (120 * (targetRotZ - spring.rotZ) - 14.5 * spring.vrotZ) * dt;
      spring.rotZ += spring.vrotZ * dt;
      spring.vrotY += (82 * (targetRotY - spring.rotY) - 13 * spring.vrotY) * dt;
      spring.rotY += spring.vrotY * dt;
      spring.vrotX += (92 * (targetRotX - spring.rotX) - 14 * spring.vrotX) * dt;
      spring.rotX += spring.vrotX * dt;
      spring.vsquash += (165 * (targetSquash - spring.squash) - 16 * spring.vsquash) * dt;
      spring.squash += spring.vsquash * dt;
      spring.vzoom += (92 * (targetZoom - spring.zoom) - 14 * spring.vzoom) * dt;
      spring.zoom += spring.vzoom * dt;

      const sq = Math.max(-0.07, Math.min(0.08, spring.squash));
      const sx = spring.zoom * (1.0 - sq * 0.45);
      const sy = spring.zoom * (1.0 + sq);
      if (rig) {
        rig.style.transform = `translate3d(${spring.x.toFixed(2)}px, ${spring.y.toFixed(2)}px, 0) perspective(880px) rotateX(${spring.rotX.toFixed(2)}deg) rotateY(${spring.rotY.toFixed(2)}deg) rotateZ(${spring.rotZ.toFixed(2)}deg) scale(${sx.toFixed(4)}, ${sy.toFixed(4)})`;
      }
      if (halo) {
        const hs = 1.0 + rms * 0.14 + Math.sin(t * 2.0) * 0.035;
        halo.style.transform = `scale(${hs.toFixed(3)})`;
        halo.style.opacity = speaking ? (0.68 + rms * 0.28).toFixed(2) : '0.42';
      }

      // Subtle ambient atmosphere motes (skipped in Potato mode)
      const cap = potato ? MAX_PARTICLES_POTATO : (lowFx ? MAX_PARTICLES_LOW : MAX_PARTICLES_FULL);
      const ambInterval = lowFx ? 1.8 : 0.72;
      if (!potato && (t - lastAmbientSpawn) > ambInterval && particles.length < Math.floor(cap * 0.45)) {
        lastAmbientSpawn = t;
        particles.push({
          x: 0.12 + Math.random() * 0.76,
          y: 0.72 + Math.random() * 0.24,
          vx: (Math.random() - 0.5) * 0.04,
          vy: -0.09 - Math.random() * 0.08,
          life: 0, ttl: 2.2 + Math.random() * 1.4,
          size: 7 + Math.random() * 5,
          glyph: profile === 'evil' ? '♦' : '✦',
          color: profile === 'evil' ? '#fb7185aa' : '#d8b4fe99'
        });
      }

      const canvas = document.getElementById('fxCanvas');
      if (canvas) {
        const fit = fitHiDpiCanvas(canvas);
        if (fit) {
          const { ctx, w, h } = fit;
          ctx.clearRect(0, 0, w, h);
          for (let i = rings.length - 1; i >= 0; i--) {
            const r = rings[i];
            r.life += dt;
            if (r.life >= r.ttl) { rings.splice(i, 1); continue; }
            const prog = r.life / r.ttl;
            ctx.beginPath();
            ctx.arc(w * 0.5, h * 0.52, Math.max(4, prog * r.maxR * Math.min(w, h)), 0, Math.PI * 2);
            ctx.strokeStyle = r.color;
            ctx.globalAlpha = (1.0 - prog) * 0.65;
            ctx.lineWidth = Math.max(1.5, 4.5 * (1.0 - prog));
            ctx.stroke();
          }
          while (particles.length > cap) particles.shift();
          for (let i = particles.length - 1; i >= 0; i--) {
            const p = particles[i];
            p.life += dt;
            if (p.life >= p.ttl) { particles.splice(i, 1); continue; }
            p.x += p.vx * dt;
            p.y += p.vy * dt;
            const alpha = Math.max(0, 1.0 - (p.life / p.ttl));
            ctx.globalAlpha = alpha;
            ctx.fillStyle = p.color;
            ctx.font = `700 ${Math.round(p.size)}px Segoe UI Symbol, sans-serif`;
            ctx.fillText(p.glyph, p.x * w, p.y * h);
          }
          ctx.globalAlpha = 1.0;
        }
      }
    }
  } catch (_e) {}
  requestAnimationFrame(stepAnimation);
}
requestAnimationFrame(stepAnimation);

function swapSpriteSmooth(img, prevImg, nextSrc) {
  if (!img || img.src.endsWith(nextSrc)) return;
  const isPhonemeSwap = MOUTH_SPRITES.has(nextSrc);
  if (prevImg && !isPhonemeSwap && img.src) {
    prevImg.src = img.src;
    prevImg.style.transition = 'none';
    prevImg.style.opacity = '0.85';
    img.src = nextSrc;
    requestAnimationFrame(() => {
      prevImg.style.transition = 'opacity 110ms ease-out';
      prevImg.style.opacity = '0';
    });
  } else {
    img.src = nextSrc;
  }
}

function applyVTuber(state) {
  latestState = state;
  const img = document.getElementById('rookiImg');
  const prevImg = document.getElementById('rookiImgPrev');
  const stage = document.getElementById('vtuberStage');
  const fx = document.getElementById('vtuberFx');
  const key = (state.emotion || state.mood || 'amused').toLowerCase();
  const speaking = state.avatar_state === 'speaking';
  const profile = (state.profile || 'normal').toLowerCase();
  const reduced = mediaReduced || !!state.reduced_motion;
  const lowFx = urlLowEffects || !!state.low_effects;
  document.body.classList.toggle('profile-evil', profile === 'evil');
  if (key !== lastEmotionKey) {
    if (lastEmotionKey && !reduced) triggerEmotionImpulse(key);
    lastEmotionKey = key;
  }
  if (img) {
    swapSpriteSmooth(img, prevImg, spriteForState(state));
  }
  if (stage) {
    stage.className = 'vtuber-stage mood-' + key + (speaking ? ' speaking' : '') + (profile === 'evil' ? ' profile-evil' : '');
  }
  const active = Array.isArray(state.active_effects) ? state.active_effects : [];
  const activeSet = new Set(active);
  for (const prev of Array.from(spawnedEffects)) {
    if (!activeSet.has(prev)) spawnedEffects.delete(prev);
  }
  if (!reduced) {
    for (const ef of active) {
      if (!spawnedEffects.has(ef)) {
        spawnedEffects.add(ef);
        spawnEffectBurst(ef, lowFx);
      }
    }
  }
  if (fx) {
    if (performance.now() < localHeadpatUntil) {
      fx.textContent = '💕';
      fx.style.opacity = '1';
    } else if (key === 'excited' || key === 'victory' || key === 'celebrating') {
      fx.textContent = profile === 'evil' ? '🔥 👑' : '✨ 👑 ✨';
      fx.style.opacity = '1';
    } else if (key === 'surprised' || key === 'dramatic') {
      fx.textContent = '⚡ !!';
      fx.style.opacity = '1';
    } else if (key === 'angry' || key === 'frustrated') {
      fx.textContent = '💢';
      fx.style.opacity = '1';
    } else if (key === 'blush' || key === 'shy') {
      fx.textContent = '💕 🌷';
      fx.style.opacity = '1';
    } else if (key === 'cry' || key === 'heartbreak' || key === 'disappointed') {
      fx.textContent = '💧';
      fx.style.opacity = '1';
    } else if (key === 'thinking' || key === 'curious') {
      fx.textContent = '♟ …';
      fx.style.opacity = '0.9';
    } else if (speaking) {
      fx.textContent = profile === 'evil' ? '😈' : '♪';
      fx.style.opacity = '0.85';
    } else {
      fx.style.opacity = '0';
    }
  }
}

// Click-to-headpat directly on Rooki in OBS preview / browser!
const stageEl = document.getElementById('vtuberStage');
if (stageEl) {
  stageEl.style.cursor = 'pointer';
  stageEl.addEventListener('click', () => {
    localHeadpatUntil = performance.now() + 1800;
    spring.vy -= 90;
    spring.vrotZ += 24;
    spawnEffectBurst('hearts', urlLowEffects || !!(latestState && latestState.low_effects));
    applyVTuber(latestState);
  });
}

// Preload all 16 transparent PNG sprites so swaps have ZERO flicker
[
  '/assets/rooki_idle.png','/assets/rooki_happy.png','/assets/rooki_mouth_half.png',
  '/assets/rooki_smug.png','/assets/rooki_smug_half.png','/assets/rooki_smug_talk.png',
  '/assets/rooki_surprised.png','/assets/rooki_blink.png','/assets/rooki_wink.png',
  '/assets/rooki_excited.png','/assets/rooki_blush.png','/assets/rooki_cry.png','/assets/rooki_angry.png',
  '/assets/rooki_evil.png','/assets/rooki_evil_half.png','/assets/rooki_evil_talk.png'
].forEach(u => { const i = new Image(); i.src = u; if (i.decode) i.decode().catch(() => {}); });

// Natural anime eye-blink loop with occasional double-blink (~22%) and playful wink (~10%)
(function scheduleBlink() {
  const waitMs = 2600 + Math.floor(Math.random() * 2800);
  setTimeout(() => {
    if (!document.hidden) {
      const r = Math.random();
      if (r < 0.10 && (latestState.profile || 'normal') !== 'evil') {
        isWinking = true;
        applyVTuber(latestState);
        setTimeout(() => { isWinking = false; applyVTuber(latestState); scheduleBlink(); }, 460);
      } else {
        const doDouble = r < 0.30;
        isBlinking = true;
        applyVTuber(latestState);
        setTimeout(() => {
          isBlinking = false;
          applyVTuber(latestState);
          if (doDouble) {
            setTimeout(() => {
              isBlinking = true;
              applyVTuber(latestState);
              setTimeout(() => { isBlinking = false; applyVTuber(latestState); scheduleBlink(); }, 115);
            }, 125);
          } else {
            scheduleBlink();
          }
        }, 130);
      }
    } else {
      scheduleBlink();
    }
  }, waitMs);
})();
"""

OVERLAY_HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rooki Stream Overlay</title>
<style>
:root{{color-scheme:dark;font-family:Inter,Segoe UI,Arial,sans-serif;
--bg:linear-gradient(135deg,#120d22f2,#231542f2);--border:#c084fc88;--accent:#d8b4fe;--gold:#fbbf24;
--stage:radial-gradient(circle at 50% 60%,#a855f740,#100b1e99);--halo:radial-gradient(circle,#c084fc66 0%,#7c3aed22 48%,transparent 72%);
--meta:#d6c9ef;--text:#f5f3ff}}
body[data-theme="cozy"]{{--bg:linear-gradient(135deg,#241914f2,#3a261cf2);--border:#f59e0b88;--accent:#fde68a;
--stage:radial-gradient(circle at 50% 60%,#d9770644,#1c120d88);--halo:radial-gradient(circle,#f59e0b66 0%,#d9770622 48%,transparent 72%);
--meta:#f3dec4;--text:#fff9f0}}
body[data-theme="minimal"]{{--bg:linear-gradient(135deg,#0f141ce8,#181f2be8);--border:#94a3b855;--accent:#93c5fd;
--stage:radial-gradient(circle at 50% 60%,#47556944,#0b0f1688);--halo:radial-gradient(circle,#93c5fd55 0%,#47556922 48%,transparent 72%);
--meta:#cbd5e1;--text:#f8fafc}}
body.profile-evil{{--bg:linear-gradient(135deg,#1c0a18f2,#380d24f2);--border:#fb7185aa;--accent:#fda4af;
--stage:radial-gradient(circle at 50% 60%,#e11d4848,#1a0612aa);--halo:radial-gradient(circle,#f43f5e77 0%,#9f123928 48%,transparent 72%)}}
*{{box-sizing:border-box}}body{{margin:0;background:transparent;color:var(--text)}}
.panel{{position:relative;width:min(760px,96vw);padding:14px 20px 14px 12px;border:1px solid var(--border);
border-radius:20px;background:var(--bg);overflow:hidden;
box-shadow:0 12px 38px #000a;backdrop-filter:blur(10px);display:flex;gap:14px;align-items:center;transition:background .3s,border-color .3s}}
.panel::before{{content:"";position:absolute;top:0;left:0;right:0;height:3px;
background:repeating-linear-gradient(90deg,var(--accent) 0 14px,#2b2048 14px 28px)}}
.vtuber-stage{{position:relative;flex:0 0 134px;height:134px;display:grid;place-items:center;
border-radius:18px;background:var(--stage);
overflow:hidden;border:1px solid var(--border);transition:box-shadow .25s,border-color .25s,background .3s}}
.rooki-halo{{position:absolute;width:128px;height:128px;border-radius:50%;background:var(--halo);opacity:.42;
pointer-events:none;z-index:0;transition:opacity .2s,background .3s}}
.rooki-rig{{position:relative;width:138px;height:138px;transform-origin:50% 90%;will-change:transform;z-index:2}}
.rooki-rig img{{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}}
#rookiImgPrev{{opacity:0;pointer-events:none;z-index:2}}
#rookiImg{{z-index:1}}
.vtuber-stage.speaking{{box-shadow:0 0 26px var(--border);border-color:var(--accent)}}
.vtuber-stage.mood-excited,.vtuber-stage.mood-victory,.vtuber-stage.mood-celebrating{{border-color:#fbbf24;box-shadow:0 0 24px #fbbf2455}}
.vtuber-stage.mood-angry,.vtuber-stage.mood-frustrated{{border-color:#f43f5e;box-shadow:0 0 22px #f43f5e55}}
.vtuber-stage.mood-shy,.vtuber-stage.mood-blush,.vtuber-stage.mood-wink{{border-color:#f472b6;box-shadow:0 0 22px #f472b655}}
.vtuber-stage.mood-heartbreak,.vtuber-stage.mood-disappointed,.vtuber-stage.mood-cry{{border-color:#60a5fa;box-shadow:0 0 18px #60a5fa44}}
.vtuber-stage.profile-evil{{border-color:#fb7185cc;box-shadow:0 0 28px #e11d4866}}
.fx-canvas{{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4}}
.vtuber-fx{{position:absolute;top:5px;right:7px;font-size:15px;font-weight:800;color:#fde68a;
text-shadow:0 2px 6px #000;transition:opacity .2s;pointer-events:none;z-index:5}}
.content{{flex:1;min-width:0}}
.top{{display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
.name{{font-size:19px;font-weight:800;letter-spacing:.04em;color:var(--text)}}
.wave{{display:inline-flex;align-items:flex-end;gap:2.5px;height:15px;opacity:0;transition:opacity .18s}}
.wave.on{{opacity:1}}
.wave i{{display:block;width:3.5px;border-radius:2px;background:var(--accent);height:4px;transition:height .05s linear}}
.pill{{padding:4px 9px;border-radius:999px;background:#ffffff18;font-size:11px;text-transform:uppercase;letter-spacing:.07em}}
.pill.mic{{background:#10b98133;color:#6ee7b7}}
.pill.clock{{background:#ffffff14;color:var(--accent);font-family:Consolas,monospace;font-weight:700}}
.status{{margin-left:auto}}
.message{{margin-top:8px;font-size:20px;line-height:1.32;font-weight:600;overflow-wrap:anywhere}}
.message.pop{{animation:captionPop .22s ease-out}}
.meta{{margin-top:9px;display:flex;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--meta)}}
.eval-track{{margin-top:8px;height:7px;border-radius:999px;background:#2a2042;overflow:hidden}}
.eval-fill{{height:100%;width:50%;background:linear-gradient(90deg,#f8fafc,#d8b4fe);transition:width .35s ease}}
.chat{{margin-top:6px;font-size:12px;color:#c4b5fd;display:none}}
.poll{{margin-top:6px;padding:5px 10px;border-radius:10px;background:#7c3aed33;border:1px solid #c084fc66;font-size:12px;font-weight:700;color:#fde68a;display:none}}
.pill.lvl{{background:#f59e0b2b;color:#fde68a;font-weight:700}}
@keyframes captionPop{{from{{opacity:.45;transform:translateY(3px)}}to{{opacity:1;transform:translateY(0)}}}}
@media(prefers-reduced-motion:reduce){{.wave i,.message.pop{{animation:none!important;transition:none!important}}}}
body.potato .panel{{backdrop-filter:none!important;box-shadow:none!important}}
body.potato .rooki-halo{{display:none!important}}
body.potato .rooki-rig img{{filter:none!important}}
</style></head>
<body><section class="panel" aria-live="polite">
<div class="vtuber-stage" id="vtuberStage">
  <div class="rooki-halo" id="rookiHalo"></div>
  <div class="rooki-rig" id="rookiRig">
    <img id="rookiImg" src="/assets/rooki_idle.png" alt="Rooki 2D Anime VTuber Avatar">
    <img id="rookiImgPrev" src="/assets/rooki_idle.png" alt="" aria-hidden="true">
  </div>
  <canvas class="fx-canvas" id="fxCanvas" width="160" height="160"></canvas>
  <span class="vtuber-fx" id="vtuberFx"></span>
</div>
<div class="content">
<div class="top">
  <span class="name" id="rookiName">ROOKI.exe</span>
  <span class="wave" id="voiceWave"><i></i><i></i><i></i><i></i></span>
  <span class="pill" id="emotion">AMUSED</span>
  <span class="pill lvl" id="lvl" style="display:none"></span>
  <span class="pill mic" id="mic" style="display:none">MIC ON</span>
  <span class="pill clock" id="clocks" style="display:none"></span>
  <span class="pill status" id="status">Starting</span>
</div>
<div class="message" id="message">Every move is a lesson. Every loss is a level up.</div>
<div class="eval-track" id="evalTrack" style="display:none"><div class="eval-fill" id="evalFill"></div></div>
<div class="meta">
  <span id="turn"></span>
  <span id="moves"></span>
  <span id="opening"></span>
  <span id="evalText"></span>
</div>
<div class="chat" id="chat"></div>
<div class="poll" id="poll"></div>
</div>
</section><script>
const params = new URLSearchParams(window.location.search);
const themeParam = (params.get('theme') || 'neon').toLowerCase();
if (themeParam === 'cozy' || themeParam === 'minimal') document.body.dataset.theme = themeParam;
{_VTUBER_STAGE_JS}
let lastRenderedMsg = '';
async function refresh(){{
 if(document.hidden){{setTimeout(refresh,450);return;}}
 try{{
  const response=await fetch('/state',{{cache:'no-store'}});
  if(!response.ok){{setTimeout(refresh,220);return;}}
  const state=await response.json();
  const nameEl=document.getElementById('rookiName');
  if(nameEl && state.name)nameEl.textContent=state.name;
  document.getElementById('status').textContent=state.status||'Ready';
  document.getElementById('emotion').textContent=(state.emotion||state.mood||'happy').toUpperCase();
  const nextMsg=state.message||'Every move is a lesson.';
  const msgEl=document.getElementById('message');
  if(nextMsg!==lastRenderedMsg){{
    lastRenderedMsg=nextMsg;
    msgEl.textContent=nextMsg;
    msgEl.classList.remove('pop');
    void msgEl.offsetWidth;
    msgEl.classList.add('pop');
  }}
  document.getElementById('voiceWave').className='wave'+(state.avatar_state==='speaking'?' on':'');
  document.getElementById('mic').style.display=state.voice_active?'inline-block':'none';
  const clkEl=document.getElementById('clocks');
  if(state.white_clock||state.black_clock){{
    clkEl.style.display='inline-block';
    clkEl.textContent='W '+(state.white_clock||'--')+' | B '+(state.black_clock||'--');
  }}else{{clkEl.style.display='none';}}
  document.getElementById('turn').textContent=state.turn?('Turn: '+state.turn):'';
  const mvParts=[];
  if(state.last_move)mvParts.push('Opp: '+state.last_move);
  if(state.rooki_move)mvParts.push('Rooki: '+state.rooki_move);
  document.getElementById('moves').textContent=mvParts.join(' · ');
  document.getElementById('opening').textContent=state.opening||('');
  document.getElementById('evalText').textContent=state.evaluation||'';
  const track=document.getElementById('evalTrack');
  if(typeof state.eval_white_pct==='number' && state.evaluation){{
    track.style.display='block';
    document.getElementById('evalFill').style.width=Math.max(4,Math.min(96,state.eval_white_pct))+'%';
  }}else{{track.style.display='none';}}
  const chatEl=document.getElementById('chat');
  if(state.chat_highlight){{chatEl.style.display='block';chatEl.textContent='Chat: '+state.chat_highlight;}}
  else{{chatEl.style.display='none';}}
  const pollEl=document.getElementById('poll');
  if(state.poll_text){{pollEl.style.display='block';pollEl.textContent='🗳 '+state.poll_text;}}
  else{{pollEl.style.display='none';}}
  const lvlEl=document.getElementById('lvl');
  if(state.level_badge){{lvlEl.style.display='inline-block';lvlEl.textContent=state.level_badge;}}
  else{{lvlEl.style.display='none';}}
  applyVTuber(state);
  const isPot = urlPotato || !!state.potato_mode;
  setTimeout(refresh, state.avatar_state==='speaking' ? (isPot ? 110 : 50) : (isPot ? 420 : 220));
  return;
 }}catch(_error){{}}
 setTimeout(refresh, 280);
}}
refresh();
</script></body></html>
"""

AVATAR_ONLY_HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Rooki 2D VTuber Avatar</title>
<style>
body{{margin:0;background:transparent;display:grid;place-items:end center;height:100vh;overflow:hidden}}
.vtuber-stage{{position:relative;width:min(96vw,96vh);height:min(96vw,96vh);display:grid;place-items:end center}}
.rooki-halo{{position:absolute;bottom:6%;width:78%;height:78%;border-radius:50%;
background:radial-gradient(circle,#c084fc55 0%,#7c3aed22 45%,transparent 72%);
opacity:.42;pointer-events:none;z-index:0;transition:opacity .2s,background .35s}}
.vtuber-stage.profile-evil .rooki-halo{{background:radial-gradient(circle,#f43f5e66 0%,#9f123928 45%,transparent 72%)}}
.vtuber-stage.mood-excited .rooki-halo,.vtuber-stage.mood-victory .rooki-halo,.vtuber-stage.mood-celebrating .rooki-halo{{background:radial-gradient(circle,#fbbf2466 0%,#f59e0b22 45%,transparent 72%);opacity:.75}}
.rooki-rig{{position:relative;width:100%;height:100%;transform-origin:50% 94%;will-change:transform;z-index:2}}
.rooki-rig img{{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}}
#rookiImgPrev{{opacity:0;pointer-events:none;z-index:2}}
#rookiImg{{z-index:1}}
.fx-canvas{{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4}}
.vtuber-fx{{position:absolute;top:8%;right:10%;font-size:38px;font-weight:800;color:#fde68a;
text-shadow:0 4px 12px #000;transition:opacity .2s;pointer-events:none;z-index:5}}
body.potato .rooki-halo{{display:none!important}}
body.potato .rooki-rig img{{filter:none!important}}
</style></head><body>
<div class="vtuber-stage" id="vtuberStage" data-rooki-svg="rookiSvg">
  <div class="rooki-halo" id="rookiHalo"></div>
  <div class="rooki-rig" id="rookiRig">
    <img id="rookiImg" src="/assets/rooki_idle.png" alt="Rooki 2D Anime VTuber">
    <img id="rookiImgPrev" src="/assets/rooki_idle.png" alt="" aria-hidden="true">
  </div>
  <canvas class="fx-canvas" id="fxCanvas" width="420" height="420"></canvas>
  <span class="vtuber-fx" id="vtuberFx"></span>
</div>
<script>
{_VTUBER_STAGE_JS}
async function refresh(){{
  if(document.hidden){{setTimeout(refresh,450);return;}}
  try{{const r=await fetch('/state',{{cache:'no-store'}});if(r.ok){{const s=await r.json();applyVTuber(s);const p=urlPotato||!!s.potato_mode;setTimeout(refresh,s.avatar_state==='speaking'?(p?110:50):(p?420:220));return;}}}}catch(e){{}}
  setTimeout(refresh,280);
}}
refresh();
</script></body></html>
"""

CAPTIONS_ONLY_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Rooki Captions</title>
<style>
body{margin:0;background:transparent;font-family:Inter,Segoe UI,Arial,sans-serif;color:#fff;display:flex;justify-content:center;padding:12px}
.cap{position:relative;max-width:860px;padding:12px 24px;border-radius:16px;background:#140e24eb;border:1px solid #c084fc88;
font-size:24px;font-weight:700;text-align:center;color:#f5f3ff;text-shadow:0 2px 6px #000;overflow:hidden}
.cap::after{content:"";position:absolute;bottom:0;left:0;right:0;height:3px;
background:repeating-linear-gradient(90deg,#c084fc 0 14px,#2b2048 14px 28px)}
body[data-theme="cozy"] .cap{background:#241914eb;border-color:#f59e0b88;color:#fff9f0}
body[data-theme="cozy"] .cap::after{background:repeating-linear-gradient(90deg,#fde68a 0 14px,#3a261c 14px 28px)}
body[data-theme="minimal"] .cap{background:#0f141ce6;border-color:#94a3b866;color:#f8fafc}
body[data-theme="minimal"] .cap::after{display:none}
</style></head><body><div class="cap" id="cap">ROOKI.exe ready.</div><script>
const t=(new URLSearchParams(window.location.search).get('theme')||'neon').toLowerCase();
if(t==='cozy'||t==='minimal')document.body.dataset.theme=t;
async function refresh(){try{const r=await fetch('/state',{cache:'no-store'});if(r.ok){const s=await r.json();document.getElementById('cap').textContent=s.message||'';}}catch(e){}}
refresh();setInterval(refresh,260);
</script></body></html>
"""

BOARD_ONLY_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Rooki Live Chessboard</title>
<style>
:root{--light:#f0d9b5;--dark:#b58863;--hi:#cdd26acc;--frame:#1b152a}
body[data-theme="rooki_plum"]{--light:#efe9fa;--dark:#7050a4;--hi:#f6c945cc}
body[data-theme="classic"]{--light:#eeeed2;--dark:#769656;--hi:#f6f669cc}
body[data-theme="ocean"]{--light:#dee8f2;--dark:#7292b2;--hi:#a2d6f5cc}
body[data-theme="midnight"]{--light:#e2dcf0;--dark:#7a66a6;--hi:#c3a8f5cc}
*{box-sizing:border-box}
body{margin:0;background:transparent;display:flex;align-items:center;justify-content:center;height:100vh;font-family:Inter,Segoe UI,Arial,sans-serif;overflow:hidden}
.wrap{display:flex;gap:8px;padding:10px;border-radius:16px;background:#130e24eb;border:1px solid #c084fc88;box-shadow:0 12px 32px #000a}
.eval{width:18px;height:min(84vh,84vw);border-radius:8px;background:#262936;overflow:hidden;position:relative;border:1px solid #ffffff22}
.eval-w{position:absolute;bottom:0;left:0;right:0;height:50%;background:#f8fafc;transition:height .35s ease}
.grid{display:grid;grid-template-columns:repeat(8,1fr);grid-template-rows:repeat(8,1fr);
width:min(84vh,84vw);height:min(84vh,84vw);border-radius:10px;overflow:hidden;border:2px solid #ffffff22}
.sq{display:grid;place-items:center;position:relative;user-select:none;font-size:min(7.4vh,7.4vw);line-height:1}
.sq.l{background:var(--light)}.sq.d{background:var(--dark)}.sq.hi::after{content:"";position:absolute;inset:0;background:var(--hi);pointer-events:none}
.pc{position:relative;z-index:2;filter:drop-shadow(0 2px 3px #0006)}
.pc.w{color:#ffffff;-webkit-text-stroke:1.4px #18181b;text-shadow:0 2px 4px #0006}
.pc.b{color:#18181b;-webkit-text-stroke:0.6px #f8fafc55;text-shadow:0 1px 2px #0004}
</style></head><body>
<div class="wrap">
  <div class="eval"><div class="eval-w" id="evalW"></div></div>
  <div class="grid" id="boardGrid"></div>
</div>
<script>
const th=(new URLSearchParams(window.location.search).get('theme')||'rooki_plum').toLowerCase();
if(['rooki_plum','classic','ocean','midnight'].includes(th))document.body.dataset.theme=th;
const GLYPH={K:'♔',Q:'♕',R:'♖',B:'♗',N:'♘',P:'♙',k:'♚',q:'♛',r:'♜',b:'♝',n:'♞',p:'♟'};
let lastKey='';
function renderBoard(fen, lastUci, orient, evalPct){
  const key=fen+'|'+lastUci+'|'+orient;
  document.getElementById('evalW').style.height=Math.max(4,Math.min(96,evalPct||50))+'%';
  if(key===lastKey)return;
  lastKey=key;
  const rows=(fen||'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR').split(' ')[0].split('/');
  const mat=[];
  for(let r=0;r<8;r++){
    const line=[];
    for(const ch of (rows[r]||'8')){
      if(ch>='1'&&ch<='8'){for(let k=0;k<parseInt(ch,10);k++)line.push('');}
      else line.push(ch);
    }
    mat.push(line);
  }
  const hiSet=new Set();
  if(lastUci && lastUci.length>=4){hiSet.add(lastUci.slice(0,2));hiSet.add(lastUci.slice(2,4));}
  const flip=orient==='black-bottom';
  const grid=document.getElementById('boardGrid');
  grid.innerHTML='';
  for(let r=0;r<8;r++){
    for(let c=0;c<8;c++){
      const br=flip?7-r:r, bc=flip?7-c:c;
      const sqName='abcdefgh'[bc]+(8-br);
      const isLight=(br+bc)%2===0;
      const cell=document.createElement('div');
      cell.className='sq '+(isLight?'l':'d')+(hiSet.has(sqName)?' hi':'');
      const pc=mat[br]&&mat[br][bc];
      if(pc && GLYPH[pc]){
        const sp=document.createElement('span');
        sp.className='pc '+(pc===pc.toUpperCase()?'w':'b');
        sp.textContent=GLYPH[pc];
        cell.appendChild(sp);
      }
      grid.appendChild(cell);
    }
  }
}
async function refresh(){
  try{
    const r=await fetch('/state',{cache:'no-store'});
    if(!r.ok)return;
    const s=await r.json();
    renderBoard(s.fen,s.last_move_uci,s.orientation,s.eval_white_pct);
  }catch(e){}
}
refresh();setInterval(refresh,250);
</script></body></html>
"""


class OverlayState:
    """Thread-safe state shared by the Rooki process and local OBS browser sources."""

    VALID_MOODS = {
        "happy", "excited", "curious", "dramatic", "smug",
        "victory", "heartbreak", "shy", "angry", "blush", "cry", "wink",
    }
    VALID_EMOTIONS = {
        "neutral", "thinking", "curious", "excited", "confident",
        "surprised", "frustrated", "amused", "celebrating", "disappointed",
        "shy", "angry", "wink",
    }
    VALID_AVATAR_STATES = {
        "idle", "listening", "thinking", "speaking", "excited",
        "surprised", "frustrated", "celebrating", "disappointed", "error",
    }
    VALID_MOUTH_STATES = {"closed", "half_open", "wide_open"}
    VALID_PROFILES = {"normal", "evil"}

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "name": "ROOKI.exe",
            "status": "Starting",
            "message": "Every move is a lesson. Every loss is a level up.",
            "mood": "happy",
            "emotion": "amused",
            "avatar_state": "idle",
            "lip_rms": 0.0,
            "lip_mouth": "closed",
            "motion_energy": 0.0,
            "look_target": "camera",
            "avatar_zoom": 1.0,
            "active_effects": [],
            "profile": "normal",
            "aura": "none",
            "low_effects": False,
            "reduced_motion": False,
            "potato_mode": False,
            "overlay_target_fps": 60,
            "turn": "",
            "last_move": "",
            "rooki_move": "",
            "opening": "",
            "evaluation": "",
            "eval_white_pct": 50,
            "voice_active": False,
            "chat_highlight": "",
            "poll_text": "",
            "level_badge": "",
            "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "last_move_uci": "",
            "orientation": "white-bottom",
            "white_clock": "",
            "black_clock": "",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def update(
        self,
        *,
        name: str | None = None,
        status: str | None = None,
        message: str | None = None,
        mood: str | None = None,
        emotion: str | None = None,
        avatar_state: str | None = None,
        lip_rms: float | None = None,
        lip_mouth: str | None = None,
        motion_energy: float | None = None,
        look_target: str | None = None,
        avatar_zoom: float | None = None,
        active_effects: list[str] | None = None,
        profile: str | None = None,
        aura: str | None = None,
        low_effects: bool | None = None,
        reduced_motion: bool | None = None,
        potato_mode: bool | None = None,
        overlay_target_fps: int | None = None,
        turn: str | None = None,
        last_move: str | None = None,
        rooki_move: str | None = None,
        opening: str | None = None,
        evaluation: str | None = None,
        eval_white_pct: int | None = None,
        voice_active: bool | None = None,
        chat_highlight: str | None = None,
        poll_text: str | None = None,
        level_badge: str | None = None,
        fen: str | None = None,
        last_move_uci: str | None = None,
        orientation: str | None = None,
        white_clock: str | None = None,
        black_clock: str | None = None,
    ) -> None:
        with self._lock:
            if name is not None:
                self._state["name"] = str(name)[:40]
            if status is not None:
                self._state["status"] = str(status)[:40]
            if message is not None:
                self._state["message"] = str(message)[:300]
            if mood is not None:
                self._state["mood"] = mood if mood in self.VALID_MOODS else "happy"
            if emotion is not None and emotion in self.VALID_EMOTIONS:
                self._state["emotion"] = emotion
            if avatar_state is not None and avatar_state in self.VALID_AVATAR_STATES:
                self._state["avatar_state"] = avatar_state
                if avatar_state != "speaking" and lip_mouth is None:
                    self._state["lip_mouth"] = "closed"
                    self._state["lip_rms"] = 0.0
            if lip_rms is not None:
                self._state["lip_rms"] = round(max(0.0, min(1.0, float(lip_rms))), 4)
            if lip_mouth is not None and lip_mouth in self.VALID_MOUTH_STATES:
                self._state["lip_mouth"] = lip_mouth
            if motion_energy is not None:
                self._state["motion_energy"] = round(max(0.0, min(1.0, float(motion_energy))), 4)
            if look_target is not None:
                self._state["look_target"] = str(look_target)[:24]
            if avatar_zoom is not None:
                self._state["avatar_zoom"] = round(max(0.85, min(1.25, float(avatar_zoom))), 4)
            if active_effects is not None:
                self._state["active_effects"] = [str(e)[:32] for e in active_effects[:10]]
            if profile is not None and profile in self.VALID_PROFILES:
                self._state["profile"] = profile
            if aura is not None:
                self._state["aura"] = str(aura)[:32]
            if low_effects is not None:
                self._state["low_effects"] = bool(low_effects)
            if reduced_motion is not None:
                self._state["reduced_motion"] = bool(reduced_motion)
            if potato_mode is not None:
                self._state["potato_mode"] = bool(potato_mode)
            if overlay_target_fps is not None:
                self._state["overlay_target_fps"] = max(12, min(60, int(overlay_target_fps)))
            if turn is not None:
                self._state["turn"] = str(turn)[:20]
            if last_move is not None:
                self._state["last_move"] = str(last_move)[:20]
            if rooki_move is not None:
                self._state["rooki_move"] = str(rooki_move)[:20]
            if opening is not None:
                self._state["opening"] = str(opening)[:80]
            if evaluation is not None:
                self._state["evaluation"] = str(evaluation)[:60]
            if eval_white_pct is not None:
                self._state["eval_white_pct"] = max(0, min(100, int(eval_white_pct)))
            if voice_active is not None:
                self._state["voice_active"] = bool(voice_active)
            if chat_highlight is not None:
                self._state["chat_highlight"] = str(chat_highlight)[:160]
            if poll_text is not None:
                self._state["poll_text"] = str(poll_text)[:140]
            if level_badge is not None:
                self._state["level_badge"] = str(level_badge)[:40]
            if fen is not None:
                self._state["fen"] = str(fen)[:120]
            if last_move_uci is not None:
                self._state["last_move_uci"] = str(last_move_uci)[:10]
            if orientation in {"white-bottom", "black-bottom"}:
                self._state["orientation"] = orientation
            if white_clock is not None:
                self._state["white_clock"] = str(white_clock)[:16]
            if black_clock is not None:
                self._state["black_clock"] = str(black_clock)[:16]
            self._state["updated_at"] = datetime.now(timezone.utc).isoformat()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)


def create_overlay_server(state: OverlayState, *, port: int = 8765) -> ThreadingHTTPServer:
    """Bind only to loopback; the overlay is not exposed to the public network."""
    if not 0 <= int(port) <= 65535:
        raise ValueError("Overlay port must be between 0 and 65535 (0 selects an ephemeral port).")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/state":
                body = json.dumps(state.snapshot(), ensure_ascii=False).encode("utf-8")
                content_type = "application/json; charset=utf-8"
            elif path in {"/", "/overlay"}:
                body = OVERLAY_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif path == "/avatar":
                body = AVATAR_ONLY_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif path == "/captions":
                body = CAPTIONS_ONLY_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif path == "/board":
                body = BOARD_ONLY_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif path.startswith("/assets/"):
                filename = path.removeprefix("/assets/")
                if filename not in _ALLOWED_AVATAR_FILES:
                    self.send_error(404)
                    return
                asset_path = AVATAR_ASSETS_DIR / filename
                if not asset_path.is_file():
                    self.send_error(404)
                    return
                body = asset_path.read_bytes()
                content_type = "image/png"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store" if content_type != "image/png" else "public, max-age=300")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
    server.daemon_threads = True
    return server
