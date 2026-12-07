/**
 * Dashboard client-side logic.
 * Polls /api/status every second and updates the UI.
 * Handles mode switching, manual D-pad commands, and keyboard shortcuts.
 */

'use strict';

// ── State ──────────────────────────────────────────────────────────────────
let currentMode        = 'auto';
let lastIntruderState  = false;
let uptimeStart        = Date.now();
let toastTimer         = null;

// ── DOM refs ───────────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);

// ── Poll status ────────────────────────────────────────────────────────────
async function fetchStatus() {
  try {
    const res  = await fetch('/api/status');
    if (!res.ok) return;
    const data = await res.json();
    updateUI(data);
  } catch (_) { /* server may not be reachable yet */ }
}

function updateUI(d) {
  // FPS
  $('fps-badge').textContent = `${d.fps} fps`;

  // Mode badge
  const modeEl = $('s-mode');
  modeEl.textContent = d.mode.toUpperCase();
  modeEl.className   = d.mode === 'auto'
    ? 'badge badge-auto'
    : 'badge badge-warn';
  currentMode = d.mode;
  $('btn-auto').className   = d.mode === 'auto'   ? 'btn btn-active' : 'btn btn-inactive';
  $('btn-manual').className = d.mode === 'manual' ? 'btn btn-active' : 'btn btn-inactive';

  // Intruder
  const intEl     = $('s-intruder');
  const overlayEl = $('intruder-overlay');
  const headerBadge = $('status-badge');

  if (d.intruder_detected) {
    intEl.textContent = 'DETECTED';
    intEl.className   = 'badge badge-danger';
    overlayEl.classList.remove('hidden');
    headerBadge.textContent = '⚠ INTRUDER';
    headerBadge.className   = 'badge badge-danger';
    if (!lastIntruderState) showToast();
  } else {
    intEl.textContent = 'NONE';
    intEl.className   = 'badge badge-ok';
    overlayEl.classList.add('hidden');
    headerBadge.textContent = 'SYSTEM OK';
    headerBadge.className   = 'badge badge-ok';
  }
  lastIntruderState = d.intruder_detected;

  // Confidence
  const conf = d.intruder_confidence;
  $('s-conf').textContent    = `${conf}%`;
  $('conf-bar').style.width  = `${conf}%`;
  $('conf-label').textContent = `${conf}%`;

  // Tracking
  const trackEl = $('s-track');
  trackEl.textContent = d.tracking_active ? 'ACTIVE' : 'OFF';
  trackEl.className   = d.tracking_active ? 'badge badge-danger' : 'badge badge-ok';

  // Direction & obstacle
  $('s-dir').textContent  = d.motor_direction;
  $('s-dist').textContent = `${d.obstacle_dist_cm} cm`;

  // Obstacle warning
  if (d.obstacle_dist_cm < 35) {
    $('s-dist').style.color = 'var(--danger)';
  } else {
    $('s-dist').style.color = '';
  }

  // Classifier
  const clfEl = $('s-clf');
  clfEl.textContent = d.classifier_loaded ? 'LOADED' : 'NOT LOADED';
  clfEl.className   = d.classifier_loaded ? 'badge badge-ok' : 'badge badge-warn';

  // Uptime
  updateUptime(d.uptime_s);
}

// ── Uptime clock ───────────────────────────────────────────────────────────
function updateUptime(totalSeconds) {
  const h = String(Math.floor(totalSeconds / 3600)).padStart(2, '0');
  const m = String(Math.floor((totalSeconds % 3600) / 60)).padStart(2, '0');
  const s = String(totalSeconds % 60).padStart(2, '0');
  $('uptime').textContent = `${h}:${m}:${s}`;
}

// ── Toast notification ─────────────────────────────────────────────────────
function showToast() {
  const toast = $('alert-toast');
  toast.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add('hidden'), 5000);
}

// ── Mode switch ────────────────────────────────────────────────────────────
async function setMode(mode) {
  try {
    await fetch('/api/mode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    });
  } catch (_) {}
}

// ── Manual command ─────────────────────────────────────────────────────────
async function sendCmd(cmd) {
  try {
    await fetch('/api/control', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cmd }),
    });
  } catch (_) {}
}

// ── Keyboard shortcuts ─────────────────────────────────────────────────────
const KEY_MAP = {
  'w': 'forward',
  'a': 'left',
  'd': 'right',
  'x': 'backward',
  's': 'stop',
  ' ': 'stop',
};

document.addEventListener('keydown', e => {
  const cmd = KEY_MAP[e.key.toLowerCase()];
  if (!cmd) return;
  e.preventDefault();
  if (currentMode === 'manual') {
    sendCmd(cmd);
  }
});

// ── Boot ───────────────────────────────────────────────────────────────────
setInterval(fetchStatus, 1000);
fetchStatus();
