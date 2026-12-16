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
const faces={happy:"🌸",excited:"✨",curious:"👀",dramatic:"⚡",smug:"😏",victory:"👑",heartbreak:"🥺",shy:"🌷",angry:"💢"};
let isBlinking = false;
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
let lastRafTs = performance.now();
let lastRenderTs = 0;
let prevRms = 0;
let lastEmotionKey = '';
let nodSide = 1;
let lastNoteSpawn = 0;
let lastAmbientSpawn = 0;
const MOUTH_SPRITES = new Set(['/assets/rooki_idle.png', '/assets/rooki_mouth_half.png', '/assets/rooki_happy.png', '/assets/rooki_blink.png']);

const spriteForState = (state) => {
  const key = (state.emotion || state.mood || 'amused').toLowerCase();
  const speaking = state.avatar_state === 'speaking';
  const mouth = speaking ? (state.lip_mouth || 'closed') : 'closed';
  const isOpen = speaking && mouth !== 'closed';
  if (key === 'surprised' || key === 'dramatic') {
    return '/assets/rooki_surprised.png';
  }
  if (key === 'angry' || key === 'frustrated') {
    return '/assets/rooki_angry.png';
  }
  if (key === 'cry' || key === 'heartbreak' || key === 'disappointed') {
    return '/assets/rooki_cry.png';
  }
  if (key === 'excited' || key === 'victory' || key === 'celebrating') {
    return '/assets/rooki_excited.png';
  }
  if (key === 'blush' || key === 'shy') {
    if (mouth === 'wide_open') return '/assets/rooki_happy.png';
    if (mouth === 'half_open') return '/assets/rooki_mouth_half.png';
    return '/assets/rooki_blush.png';
  }
  if (isBlinking && !isOpen) {
    return '/assets/rooki_blink.png';
  }
  if (key === 'thinking' || key === 'curious' || key === 'smug' || key === 'confident') {
    if (mouth === 'wide_open') return '/assets/rooki_happy.png';
    if (mouth === 'half_open') return '/assets/rooki_mouth_half.png';
    return '/assets/rooki_smug.png';
  }
  if (mouth === 'wide_open') return '/assets/rooki_happy.png';
  if (mouth === 'half_open') return '/assets/rooki_mouth_half.png';
  return '/assets/rooki_idle.png';
};

function spawnRing(color, maxR) {
  if (rings.length >= 6) rings.shift();
  rings.push({ life: 0, ttl: 0.72, color: color || '#fde68a', maxR: maxR || 0.48 });
}

function spawnEffectBurst(effectName, lowEffects) {
  const cap = lowEffects ? MAX_PARTICLES_LOW : MAX_PARTICLES_FULL;
  const countMap = { golden_sparkles: 16, chess_pieces: 10, checkmate_burst: 24, rain_shake: 18, hearts: 12, star_burst: 16, accent_pulse: 8, evil_aura: 6 };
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
    evil_aura: '#f43f5e'
  };
  if (effectName === 'checkmate_burst' || effectName === 'golden_sparkles' || effectName === 'accent_pulse') {
    spawnRing(colors[effectName], effectName === 'checkmate_burst' ? 0.52 : 0.42);
  }
  for (let i = 0; i < n; i++) {
    const isRain = effectName === 'rain_shake';
    particles.push({
      x: isRain ? Math.random() : (0.25 + Math.random() * 0.5),
      y: isRain ? (Math.random() * 0.2) : (0.35 + Math.random() * 0.35),
      vx: isRain ? (Math.random() - 0.5) * 0.08 : (Math.random() - 0.5) * 0.65,
      vy: isRain ? (0.45 + Math.random() * 0.45) : (-0.35 - Math.random() * 0.55),
      life: 0,
      ttl: 1.0 + Math.random() * 1.1,
      size: 13 + Math.random() * 10,
      glyph: glyphs[i % glyphs.length],
      color: colors[effectName] || '#fde68a'
    });
  }
}

function triggerEmotionImpulse(key) {
  if (key === 'excited' || key === 'victory' || key === 'celebrating') {
    spring.vy -= 140;
    spring.vsquash += 1.9;
  } else if (key === 'surprised' || key === 'dramatic') {
    spring.vy -= 115;
    spring.vrotX -= 22;
    spring.vsquash += 1.6;
  } else if (key === 'angry' || key === 'frustrated') {
    spring.vx += 95 * nodSide;
    spring.vrotZ += 36 * nodSide;
    nodSide *= -1;
  } else if (key === 'blush' || key === 'shy') {
    spring.vrotZ += 26;
    spring.vy += 32;
  } else if (key === 'cry' || key === 'heartbreak' || key === 'disappointed') {
    spring.vy += 65;
    spring.vrotX += 16;
  } else if (key === 'smug' || key === 'confident') {
    spring.vrotZ -= 24;
    spring.vrotY += 18;
  }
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
    // Clamp extreme dt after tab suspension / OBS browser stall
    const dt = Math.max(0, Math.min(0.05, rawDt));
    const reduced = mediaReduced || !!(latestState && latestState.reduced_motion);
    const lowFx = potato || urlLowEffects || !!(latestState && latestState.low_effects);
    document.body.classList.toggle('potato', potato);
    if (!document.hidden && !reduced) {
      const rig = document.getElementById('rookiRig') || document.getElementById('rookiImg');
      const speaking = latestState && latestState.avatar_state === 'speaking';
      const rms = speaking ? Math.max(0, Math.min(1, Number(latestState.lip_rms || 0))) : 0;
      const energy = Math.max(0, Math.min(1, Number(latestState.motion_energy || 0)));
      const look = (latestState && latestState.look_target) || 'camera';
      const profile = (latestState && latestState.profile || 'normal').toLowerCase();
      const key = (latestState && (latestState.emotion || latestState.mood) || 'amused').toLowerCase();
      const t = ts / 1000.0;

      // Detect syllable vocal attack -> crisp natural head-nod & squash-stretch accent!
      const dRms = rms - prevRms;
      prevRms = rms;
      if (speaking && dRms > 0.065) {
        spring.vy -= Math.min(95, dRms * 260);
        spring.vsquash += Math.min(1.4, dRms * 3.8);
        spring.vrotZ += nodSide * Math.min(28, dRms * 85);
        nodSide *= -1;
        if (!lowFx && (t - lastNoteSpawn) > 0.55 && particles.length < MAX_PARTICLES_FULL - 4) {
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

      // Organic incommensurate multi-sine micro-life (never repeats mechanically!)
      const breath = Math.sin(t * 1.72) * 2.1 + Math.sin(t * 0.73) * 0.85;
      const idleDriftX = Math.sin(t * 0.69) * 2.2 + Math.cos(t * 0.41) * 1.1;
      const idleTiltZ = Math.sin(t * 1.07) * 1.15 + Math.cos(t * 0.53) * 0.65;
      const gazeX = look === 'board' ? -5.0 : (look === 'chat' ? 5.0 : 0.0);
      const gazeRotY = look === 'board' ? -7.0 : (look === 'chat' ? 7.0 : (Math.sin(t * 0.48) * 1.8));
      const moodTilt = (key === 'smug' || key === 'confident') ? -2.4 : ((key === 'blush' || key === 'shy') ? Math.sin(t * 2.8) * 2.6 : 0);
      const moodPitchX = (key === 'cry' || key === 'heartbreak') ? 4.5 : ((key === 'surprised' || key === 'excited') ? -2.8 : 0);

      const targetX = idleDriftX + gazeX;
      const targetY = breath - (rms * 8.5) - (energy * 2.5) + (isBlinking ? 1.6 : 0);
      const targetRotZ = idleTiltZ + moodTilt + (rms * Math.sin(t * 8.2) * 2.2);
      const targetRotY = gazeRotY;
      const targetRotX = moodPitchX - (rms * 2.4);
      const targetSquash = (rms * 0.042) + (Math.sin(t * 1.72) * 0.011);
      const targetZoom = Math.max(0.85, Math.min(1.25, Number((latestState && latestState.avatar_zoom) || 1.0))) + rms * 0.02;

      // Damped harmonic spring integration across all axes
      spring.vx += (95 * (targetX - spring.x) - 14 * spring.vx) * dt;
      spring.x += spring.vx * dt;
      spring.vy += (145 * (targetY - spring.y) - 16 * spring.vy) * dt;
      spring.y += spring.vy * dt;
      spring.vrotZ += (115 * (targetRotZ - spring.rotZ) - 14 * spring.vrotZ) * dt;
      spring.rotZ += spring.vrotZ * dt;
      spring.vrotY += (80 * (targetRotY - spring.rotY) - 13 * spring.vrotY) * dt;
      spring.rotY += spring.vrotY * dt;
      spring.vrotX += (90 * (targetRotX - spring.rotX) - 14 * spring.vrotX) * dt;
      spring.rotX += spring.vrotX * dt;
      spring.vsquash += (160 * (targetSquash - spring.squash) - 15 * spring.vsquash) * dt;
      spring.squash += spring.vsquash * dt;
      spring.vzoom += (90 * (targetZoom - spring.zoom) - 14 * spring.vzoom) * dt;
      spring.zoom += spring.vzoom * dt;

      const sq = Math.max(-0.07, Math.min(0.08, spring.squash));
      const sx = spring.zoom * (1.0 - sq * 0.45);
      const sy = spring.zoom * (1.0 + sq);
      if (rig) {
        rig.style.transform = `translate3d(${spring.x.toFixed(2)}px, ${spring.y.toFixed(2)}px, 0) perspective(880px) rotateX(${spring.rotX.toFixed(2)}deg) rotateY(${spring.rotY.toFixed(2)}deg) rotateZ(${spring.rotZ.toFixed(2)}deg) scale(${sx.toFixed(4)}, ${sy.toFixed(4)})`;
      }

      // Subtle ambient atmosphere motes (skipped completely in Potato mode to save CPU/GPU!)
      const cap = potato ? MAX_PARTICLES_POTATO : (lowFx ? MAX_PARTICLES_LOW : MAX_PARTICLES_FULL);
      const ambInterval = lowFx ? 1.8 : 0.75;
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
        const ctx = canvas.getContext('2d');
        const w = canvas.width, h = canvas.height;
        ctx.clearRect(0, 0, w, h);
        // Expanding celebration / check rings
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
    prevImg.style.opacity = '0.82';
    img.src = nextSrc;
    requestAnimationFrame(() => {
      prevImg.style.transition = 'opacity 95ms ease-out';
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
    if (key === 'excited' || key === 'victory' || key === 'celebrating') {
      fx.textContent = '✨ 👑 ✨';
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
// Preload all 10 transparent PNG sprites (9 expressions + half-open lip-sync frame)
['/assets/rooki_idle.png','/assets/rooki_happy.png','/assets/rooki_mouth_half.png','/assets/rooki_smug.png','/assets/rooki_surprised.png','/assets/rooki_blink.png','/assets/rooki_excited.png','/assets/rooki_blush.png','/assets/rooki_cry.png','/assets/rooki_angry.png'].forEach(u => { const i = new Image(); i.src = u; });
// Natural anime eye-blink loop with occasional human double-blink (~24% chance)
(function scheduleBlink() {
  const waitMs = 2600 + Math.floor(Math.random() * 2800);
  setTimeout(() => {
    if (!document.hidden) {
      const doDouble = Math.random() < 0.24;
      isBlinking = true;
      applyVTuber(latestState);
      setTimeout(() => {
        isBlinking = false;
        applyVTuber(latestState);
        if (doDouble) {
          setTimeout(() => {
            isBlinking = true;
            applyVTuber(latestState);
            setTimeout(() => {
              isBlinking = false;
              applyVTuber(latestState);
              scheduleBlink();
            }, 115);
          }, 125);
        } else {
          scheduleBlink();
        }
      }, 130);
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
--bg:linear-gradient(135deg,#140f24f2,#251540f2);--border:#c084fc88;--accent:#d8b4fe;
--stage:radial-gradient(circle at 50% 60%,#a855f744,#120d2288);--meta:#d6c9ef;--text:#ffffff}}
body[data-theme="cozy"]{{--bg:linear-gradient(135deg,#241914f2,#3a261cf2);--border:#f59e0b88;--accent:#fde68a;
--stage:radial-gradient(circle at 50% 60%,#d9770644,#1c120d88);--meta:#f3dec4;--text:#fff9f0}}
body[data-theme="minimal"]{{--bg:linear-gradient(135deg,#0f141ce8,#181f2be8);--border:#94a3b855;--accent:#93c5fd;
--stage:radial-gradient(circle at 50% 60%,#47556944,#0b0f1688);--meta:#cbd5e1;--text:#f8fafc}}
*{{box-sizing:border-box}}body{{margin:0;background:transparent;color:var(--text)}}
.panel{{width:min(760px,96vw);padding:14px 20px 14px 12px;border:1px solid var(--border);
border-radius:20px;background:var(--bg);
box-shadow:0 12px 38px #000a;backdrop-filter:blur(10px);display:flex;gap:14px;align-items:center}}
.vtuber-stage{{position:relative;flex:0 0 134px;height:134px;display:grid;place-items:center;
border-radius:18px;background:var(--stage);
overflow:hidden;border:1px solid var(--border);transition:box-shadow .2s,border-color .2s}}
.rooki-rig{{position:relative;width:138px;height:138px;transform-origin:50% 90%;will-change:transform}}
.rooki-rig img{{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;filter:drop-shadow(0 6px 14px #0008)}}
#rookiImgPrev{{opacity:0;pointer-events:none;z-index:2}}
#rookiImg{{z-index:1}}
.vtuber-stage.speaking{{box-shadow:0 0 26px var(--border);border-color:var(--accent)}}
.vtuber-stage.speaking img{{animation:talkBounce .26s ease-in-out infinite alternate}}
.vtuber-stage.mood-excited img,.vtuber-stage.mood-victory img,.vtuber-stage.mood-celebrating img{{animation:happyPop .45s ease-in-out infinite alternate}}
.vtuber-stage.mood-surprised img,.vtuber-stage.mood-dramatic img{{animation:shockShake .18s linear infinite}}
.vtuber-stage.mood-angry img,.vtuber-stage.mood-frustrated img{{animation:shockShake .14s linear infinite;filter:drop-shadow(0 0 12px #f43f5eaa)}}
.vtuber-stage.mood-shy img,.vtuber-stage.mood-blush img{{animation:shySway 1.5s ease-in-out infinite;filter:drop-shadow(0 0 12px #f472b6aa)}}
.vtuber-stage.mood-heartbreak img,.vtuber-stage.mood-disappointed img,.vtuber-stage.mood-cry img{{animation:sigh 1.6s ease-in-out infinite;filter:drop-shadow(0 0 10px #60a5fa88)}}
.vtuber-stage.profile-evil{{background:radial-gradient(circle at 50% 60%,#dc262666,#2e0622cc);border-color:#f43f5eaa;box-shadow:0 0 24px #e11d4866}}
.vtuber-stage.profile-evil img{{filter:drop-shadow(0 0 14px #f43f5ebb) saturate(1.12) contrast(1.06)}}
.fx-canvas{{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4}}
.vtuber-fx{{position:absolute;top:5px;right:7px;font-size:15px;font-weight:800;color:#fde68a;
text-shadow:0 2px 6px #000;transition:opacity .2s;pointer-events:none;z-index:5}}
.content{{flex:1;min-width:0}}
.top{{display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
.name{{font-size:19px;font-weight:800;letter-spacing:.04em;color:var(--text)}}
.wave{{display:inline-flex;align-items:flex-end;gap:2px;height:14px;opacity:0;transition:opacity .18s}}
.wave.on{{opacity:1}}
.wave i{{display:block;width:3px;border-radius:2px;background:var(--accent);height:4px;animation:eq .55s ease-in-out infinite alternate}}
.wave i:nth-child(2){{animation-delay:.14s}}.wave i:nth-child(3){{animation-delay:.28s}}.wave i:nth-child(4){{animation-delay:.42s}}
.pill{{padding:4px 9px;border-radius:999px;background:#ffffff18;font-size:11px;text-transform:uppercase;letter-spacing:.07em}}
.pill.mic{{background:#10b98133;color:#6ee7b7}}
.pill.clock{{background:#ffffff14;color:var(--accent);font-family:Consolas,monospace;font-weight:700}}
.status{{margin-left:auto}}
.message{{margin-top:8px;font-size:20px;line-height:1.32;font-weight:600;overflow-wrap:anywhere}}
.message.pop{{animation:captionPop .24s ease-out}}
.meta{{margin-top:9px;display:flex;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--meta)}}
.eval-track{{margin-top:8px;height:7px;border-radius:999px;background:#2a2540;overflow:hidden}}
.eval-fill{{height:100%;width:50%;background:linear-gradient(90deg,#f8fafc,#cbd5e1);transition:width .35s ease}}
.chat{{margin-top:6px;font-size:12px;color:#93c5fd;display:none}}
.poll{{margin-top:6px;padding:5px 10px;border-radius:10px;background:#7c3aed33;border:1px solid #c084fc66;font-size:12px;font-weight:700;color:#fde68a;display:none}}
.pill.lvl{{background:#f59e0b2b;color:#fde68a;font-weight:700}}
@keyframes eq{{from{{height:3px}}to{{height:14px}}}}
@keyframes captionPop{{from{{opacity:.45;transform:translateY(3px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes breathe{{0%,100%{{transform:translateY(0) scaleY(1)}}50%{{transform:translateY(-2px) scaleY(1.018)}}}}
@keyframes talkBounce{{from{{transform:translateY(0) scale(1)}}to{{transform:translateY(-4px) scale(1.025)}}}}
@keyframes happyPop{{from{{transform:translateY(0) rotate(-2deg) scale(1)}}to{{transform:translateY(-5px) rotate(2deg) scale(1.04)}}}}
@keyframes shockShake{{0%,100%{{transform:translateX(0)}}25%{{transform:translateX(-3px)}}75%{{transform:translateX(3px)}}}}
@keyframes sigh{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(3px) scaleY(.985)}}}}
@keyframes shySway{{0%,100%{{transform:rotate(-1.8deg) translateY(0)}}50%{{transform:rotate(1.8deg) translateY(-2px)}}}}
@media(prefers-reduced-motion:reduce){{.vtuber-stage img,.wave i{{animation:none!important}}}}
body.potato .panel{{backdrop-filter:none!important;box-shadow:none!important}}
body.potato .rooki-rig img{{filter:none!important}}
</style></head>
<body><section class="panel" aria-live="polite">
<div class="vtuber-stage" id="vtuberStage">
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
.rooki-rig{{position:relative;width:100%;height:100%;transform-origin:50% 94%;will-change:transform}}
.rooki-rig img{{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;filter:drop-shadow(0 12px 24px #0008)}}
#rookiImgPrev{{opacity:0;pointer-events:none;z-index:2}}
#rookiImg{{z-index:1}}
.vtuber-stage.speaking #rookiImg{{animation:talkBounce .25s ease-in-out infinite alternate;
filter:drop-shadow(0 0 24px #c084fcbb) drop-shadow(0 12px 24px #0008)}}
.vtuber-stage.mood-excited #rookiImg,.vtuber-stage.mood-victory #rookiImg,.vtuber-stage.mood-celebrating #rookiImg{{animation:happyPop .45s ease-in-out infinite alternate;filter:drop-shadow(0 0 28px #fbbf24bb) drop-shadow(0 12px 24px #0008)}}
.vtuber-stage.mood-surprised #rookiImg,.vtuber-stage.mood-dramatic #rookiImg{{animation:shockShake .18s linear infinite}}
.vtuber-stage.mood-angry #rookiImg,.vtuber-stage.mood-frustrated #rookiImg{{animation:shockShake .14s linear infinite;filter:drop-shadow(0 0 24px #f43f5ecc) drop-shadow(0 12px 24px #0008)}}
.vtuber-stage.mood-shy #rookiImg,.vtuber-stage.mood-blush #rookiImg{{animation:shySway 1.5s ease-in-out infinite;filter:drop-shadow(0 0 24px #f472b6cc) drop-shadow(0 12px 24px #0008)}}
.vtuber-stage.mood-heartbreak #rookiImg,.vtuber-stage.mood-disappointed #rookiImg,.vtuber-stage.mood-cry #rookiImg{{animation:sigh 1.6s ease-in-out infinite;filter:drop-shadow(0 0 20px #60a5faaa) drop-shadow(0 12px 24px #0008)}}
.vtuber-stage.profile-evil #rookiImg{{filter:drop-shadow(0 0 28px #e11d48cc) drop-shadow(0 12px 24px #0008) saturate(1.14) contrast(1.06)}}
.fx-canvas{{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4}}
@keyframes sigh{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(5px) scaleY(.985)}}}}
@keyframes shySway{{0%,100%{{transform:rotate(-2deg) translateY(0)}}50%{{transform:rotate(2deg) translateY(-4px)}}}}
.vtuber-fx{{position:absolute;top:8%;right:10%;font-size:38px;font-weight:800;color:#fde68a;
text-shadow:0 4px 12px #000;transition:opacity .2s;z-index:5}}
@keyframes breathe{{0%,100%{{transform:translateY(0) scaleY(1) rotate(0deg)}}50%{{transform:translateY(-4px) scaleY(1.018) rotate(.6deg)}}}}
@keyframes talkBounce{{from{{transform:translateY(0) scale(1)}}to{{transform:translateY(-8px) scale(1.028)}}}}
@keyframes happyPop{{from{{transform:translateY(0) rotate(-2.2deg) scale(1)}}to{{transform:translateY(-10px) rotate(2.2deg) scale(1.045)}}}}
@keyframes shockShake{{0%,100%{{transform:translateX(0)}}25%{{transform:translateX(-6px)}}75%{{transform:translateX(6px)}}}}
body.potato .rooki-rig img{{filter:none!important}}
</style></head><body>
<div class="vtuber-stage" id="vtuberStage" data-rooki-svg="rookiSvg">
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
.cap{max-width:860px;padding:12px 22px;border-radius:14px;background:#110d1ce6;border:1px solid #a855f788;
font-size:24px;font-weight:700;text-align:center;text-shadow:0 2px 6px #000}
body[data-theme="cozy"] .cap{background:#241914eb;border-color:#f59e0b88;color:#fff9f0}
body[data-theme="minimal"] .cap{background:#0f141ce6;border-color:#94a3b866;color:#f8fafc}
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
body[data-theme="classic"]{--light:#eeeed2;--dark:#769656;--hi:#f6f669cc}
body[data-theme="ocean"]{--light:#dee8f2;--dark:#7292b2;--hi:#a2d6f5cc}
body[data-theme="midnight"]{--light:#e2dcf0;--dark:#7a66a6;--hi:#c3a8f5cc}
*{box-sizing:border-box}
body{margin:0;background:transparent;display:flex;align-items:center;justify-content:center;height:100vh;font-family:Inter,Segoe UI,Arial,sans-serif;overflow:hidden}
.wrap{display:flex;gap:8px;padding:10px;border-radius:16px;background:#120d22e8;border:1px solid #a855f788;box-shadow:0 12px 32px #000a}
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
const th=(new URLSearchParams(window.location.search).get('theme')||'lichess_wood').toLowerCase();
if(['classic','ocean','midnight'].includes(th))document.body.dataset.theme=th;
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
        "victory", "heartbreak", "shy", "angry", "blush", "cry",
    }
    VALID_EMOTIONS = {
        "neutral", "thinking", "curious", "excited", "confident",
        "surprised", "frustrated", "amused", "celebrating", "disappointed",
        "shy", "angry",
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
