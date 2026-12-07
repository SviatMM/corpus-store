/**
 * CORPUS TERRAE · 10 FPS Aged Archival Video Entry Gate
 * Renders the night ascent video through an offscreen 10 FPS (100ms) buffer
 * with non-B&W aged earth grading, dynamic film grain, and a tiled 3x3 grid.
 * Remembers dismissal per browser session via sessionStorage ('ct_gate_entered').
 */

const FRAME_INTERVAL_MS = 100; // Exact 10 frames per second
const GATE_SESSION_KEY = "ct_gate_entered";

let gateState = {
  isOpen: true,
  isPlaying: true,
  selectedProfile: "archivist",
  rafId: null,
  lastFrameAt: 0,
  onEnterCallback: null,
};

function hasEnteredSession() {
  try {
    return sessionStorage.getItem(GATE_SESSION_KEY) === "1";
  } catch {
    return false;
  }
}

function markEnteredSession() {
  try {
    sessionStorage.setItem(GATE_SESSION_KEY, "1");
  } catch {
    // Ignore storage access errors in restricted contexts.
  }
}

function createGrainCanvas(size = 192) {
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const gctx = c.getContext("2d");
  if (!gctx) return c;

  const img = gctx.createImageData(size, size);
  const data = img.data;
  for (let i = 0; i < data.length; i += 4) {
    const v = Math.floor(Math.random() * 255);
    data[i] = v;
    data[i + 1] = Math.max(0, v - 8);
    data[i + 2] = Math.max(0, v - 18);
    data[i + 3] = 28;
  }
  gctx.putImageData(img, 0, 0);
  return c;
}

export function initGate({ onEnter, autoDismiss = false } = {}) {
  gateState.onEnterCallback = typeof onEnter === "function" ? onEnter : null;

  const gateEl = document.getElementById("entry-gate");
  const canvas = document.getElementById("gate-canvas");
  const video = document.getElementById("gate-video");
  const enterBtn = document.getElementById("btn-gate-enter");
  const toggleBtn = document.getElementById("btn-gate-toggle");
  const openGateBtn = document.getElementById("btn-open-gate");
  const profileButtons = document.querySelectorAll("[data-gate-profile]");

  if (!gateEl || !canvas || !video) return;

  const ctx = canvas.getContext("2d", { alpha: false });
  if (!ctx) return;

  const offscreen = document.createElement("canvas");
  const offCtx = offscreen.getContext("2d", { alpha: false });
  const grainCanvas = createGrainCanvas(192);

  function resizeCanvas() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(320, Math.floor(window.innerWidth * dpr));
    const h = Math.max(320, Math.floor(window.innerHeight * dpr));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
  }

  function renderTenFpsFrame() {
    if (!offCtx) return;

    const cw = canvas.width;
    const ch = canvas.height;
    const cols = window.innerWidth < 720 ? 2 : 3;
    const rows = 3;
    const cellW = Math.ceil(cw / cols);
    const cellH = Math.ceil(ch / rows);

    const bufW = Math.max(240, Math.min(480, cellW));
    const bufH = Math.max(160, Math.round((bufW * cellH) / Math.max(1, cellW)));
    if (offscreen.width !== bufW || offscreen.height !== bufH) {
      offscreen.width = bufW;
      offscreen.height = bufH;
    }

    offCtx.save();
    offCtx.fillStyle = "#110f0d";
    offCtx.fillRect(0, 0, bufW, bufH);

    if (video.readyState >= 2 && video.videoWidth > 0) {
      offCtx.filter =
        "contrast(1.34) saturate(0.46) sepia(0.28) brightness(0.84) hue-rotate(-7deg)";

      const vw = video.videoWidth;
      const vh = video.videoHeight;
      const scale = Math.max(bufW / vw, bufH / vh);
      const dw = vw * scale;
      const dh = vh * scale;
      const dx = (bufW - dw) / 2;
      const dy = (bufH - dh) / 2;
      offCtx.drawImage(video, dx, dy, dw, dh);
      offCtx.filter = "none";

      offCtx.fillStyle = "rgba(58, 36, 22, 0.16)";
      offCtx.fillRect(0, 0, bufW, bufH);
    }

    const gx = -Math.floor(Math.random() * 64);
    const gy = -Math.floor(Math.random() * 64);
    for (let y = gy; y < bufH; y += grainCanvas.height) {
      for (let x = gx; x < bufW; x += grainCanvas.width) {
        offCtx.drawImage(grainCanvas, x, y);
      }
    }
    offCtx.restore();

    ctx.fillStyle = "#0b0a09";
    ctx.fillRect(0, 0, cw, ch);

    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        const x = c * cellW;
        const y = r * cellH;
        ctx.drawImage(offscreen, x, y, cellW - 1, cellH - 1);
      }
    }
  }

  function loop(now) {
    if (!gateState.isOpen) {
      gateState.rafId = null;
      return;
    }

    if (gateState.isPlaying && now - gateState.lastFrameAt >= FRAME_INTERVAL_MS) {
      gateState.lastFrameAt = now;
      renderTenFpsFrame();
    }

    gateState.rafId = window.requestAnimationFrame(loop);
  }

  function startVideoAndLoop() {
    resizeCanvas();
    if (gateState.isPlaying) {
      video.play().catch(() => {});
    }
    renderTenFpsFrame();
    if (!gateState.rafId) {
      gateState.lastFrameAt = 0;
      gateState.rafId = window.requestAnimationFrame(loop);
    }
  }

  function openGate() {
    gateState.isOpen = true;
    gateEl.classList.remove("is-dismissed");
    document.body.classList.add("gate-locked");
    startVideoAndLoop();
  }

  function dismissGate() {
    if (!gateState.isOpen) return;
    gateState.isOpen = false;
    markEnteredSession();
    gateEl.classList.add("is-dismissed");
    document.body.classList.remove("gate-locked");
    video.pause();
    if (gateState.rafId) {
      window.cancelAnimationFrame(gateState.rafId);
      gateState.rafId = null;
    }
    if (gateState.onEnterCallback) {
      gateState.onEnterCallback(gateState.selectedProfile);
    }
  }

  profileButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const chosen = btn.dataset.gateProfile === "observer" ? "observer" : "archivist";
      gateState.selectedProfile = chosen;
      profileButtons.forEach((item) => {
        const isSel = item.dataset.gateProfile === chosen;
        item.classList.toggle("is-selected", isSel);
        item.setAttribute("aria-pressed", String(isSel));
      });
    });
  });

  enterBtn?.addEventListener("click", dismissGate);

  toggleBtn?.addEventListener("click", () => {
    gateState.isPlaying = !gateState.isPlaying;
    if (gateState.isPlaying) {
      video.play().catch(() => {});
      toggleBtn.textContent = "pause";
    } else {
      video.pause();
      toggleBtn.textContent = "play";
    }
  });

  openGateBtn?.addEventListener("click", () => {
    openGate();
    window.scrollTo({ top: 0, behavior: "instant" });
  });

  window.addEventListener("resize", () => {
    if (gateState.isOpen) {
      resizeCanvas();
      renderTenFpsFrame();
    }
  });

  window.addEventListener("keydown", (evt) => {
    if (gateState.isOpen && evt.key === "Enter") {
      evt.preventDefault();
      dismissGate();
    }
  });

  video.addEventListener("loadeddata", () => {
    if (gateState.isOpen) renderTenFpsFrame();
  });

  if (autoDismiss || hasEnteredSession()) {
    if (autoDismiss) markEnteredSession();
    gateState.isOpen = false;
    gateEl.classList.add("is-dismissed");
    document.body.classList.remove("gate-locked");
    video.pause();
  } else {
    document.body.classList.add("gate-locked");
    startVideoAndLoop();
  }
}
