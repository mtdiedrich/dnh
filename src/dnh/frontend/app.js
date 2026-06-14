'use strict';

const API = '';  // same origin

let campaignId = null;
let turnNumber = 0;

// ── DOM refs ──────────────────────────────────────────────────────────────

const $narration   = document.getElementById('narration-panel');
const $sidePanel   = document.getElementById('side-panel');
const $gameTime    = document.getElementById('game-time');
const $pcSheet     = document.getElementById('pc-sheet');
const $sceneInfo   = document.getElementById('scene-info');
const $campLabel   = document.getElementById('campaign-label');
const $modelLabel  = document.getElementById('model-label');

const $newForm     = document.getElementById('new-campaign-form');
const $campName    = document.getElementById('camp-name');
const $campSeed    = document.getElementById('camp-seed');
const $createBtn   = document.getElementById('create-btn');

const $inputRow    = document.getElementById('input-row');
const $playerInput = document.getElementById('player-input');
const $sendBtn     = document.getElementById('send-btn');

// ── Init ─────────────────────────────────────────────────────────────────

async function init() {
  loadModelLabel();  // fire-and-forget; header fills in when ready
  const hash = location.hash.slice(1);
  if (hash) {
    await loadCampaign(hash);
  } else {
    showNewCampaignForm();
  }
}

async function loadModelLabel() {
  try {
    const resp = await fetch(`${API}/config`);
    if (!resp.ok) return;
    const cfg = await resp.json();
    if (cfg.model) {
      $modelLabel.textContent = cfg.model;
      $modelLabel.title = `Active LLM model — ${cfg.base_url || ''}`;
    }
  } catch (_) { /* non-fatal */ }
}

function showNewCampaignForm() {
  $newForm.hidden = false;
  $inputRow.hidden = true;
  $campName.focus();
}

// ── Create campaign ───────────────────────────────────────────────────────

$createBtn.addEventListener('click', createCampaign);
$campName.addEventListener('keydown', e => { if (e.key === 'Enter') createCampaign(); });

async function createCampaign() {
  const name = $campName.value.trim();
  if (!name) { $campName.focus(); return; }
  const seed = parseInt($campSeed.value, 10) || 42;

  $createBtn.disabled = true;
  try {
    const resp = await fetch(`${API}/campaigns`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, rng_seed: seed, ruleset_id: 'default-d20' }),
    });
    if (!resp.ok) throw new Error(`Create failed: ${resp.status}`);
    const data = await resp.json();
    location.hash = data.id;
    $newForm.hidden = true;
    await loadCampaign(data.id);
  } catch (err) {
    appendError(err.message);
  } finally {
    $createBtn.disabled = false;
  }
}

// ── Load campaign ─────────────────────────────────────────────────────────

async function loadCampaign(id) {
  campaignId = id;
  turnNumber = 0;

  try {
    const resp = await fetch(`${API}/campaigns/${id}`);
    if (!resp.ok) {
      if (resp.status === 404) {
        appendError(`Campaign "${id}" not found. Create a new one.`);
        showNewCampaignForm();
        return;
      }
      throw new Error(`Load failed: ${resp.status}`);
    }
    const campaign = await resp.json();
    $campLabel.textContent = `#${id}`;
    renderSidePanel(campaign, null);

    // Figure out turn number from log length
    try {
      const logResp = await fetch(`${API}/campaigns/${id}/log?n=100`);
      if (logResp.ok) {
        const entries = await logResp.json();
        turnNumber = entries.length;
        if (entries.length > 0) {
          const last = entries[entries.length - 1];
          renderSceneFromSnapshot(last.scene_snapshot);
        }
      }
    } catch (_) { /* non-fatal */ }

    $newForm.hidden = true;
    $inputRow.hidden = false;
    $playerInput.focus();
  } catch (err) {
    appendError(err.message);
  }
}

// ── Send turn ─────────────────────────────────────────────────────────────

$sendBtn.addEventListener('click', () => sendTurn($playerInput.value.trim()));
$playerInput.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) sendTurn($playerInput.value.trim());
});

async function sendTurn(text) {
  if (!text || !campaignId) return;

  $playerInput.value = '';
  $playerInput.disabled = true;
  $sendBtn.disabled = true;

  appendPlayerInput(text);

  let reasoningBlock = null;   // <details> for thinking
  let streamPara = null;       // narration <p>

  try {
    const resp = await fetch(`${API}/campaigns/${campaignId}/turn`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ player_input: text, turn_number: turnNumber }),
    });

    if (!resp.ok) throw new Error(`Turn failed: ${resp.status}`);

    await readSSE(resp.body, {
      reasoning(data) {
        if (!reasoningBlock) reasoningBlock = appendReasoningBlock();
        reasoningBlock.pre.textContent += data;
        scrollBottom();
      },
      token(data) {
        if (reasoningBlock && !reasoningBlock.sealed) {
          reasoningBlock.details.open = false;
          reasoningBlock.sealed = true;
        }
        if (!streamPara) streamPara = appendStreamingPara();
        streamPara.textContent += data;
        scrollBottom();
      },
      done(data) {
        if (streamPara) streamPara.classList.remove('narration-streaming');
        turnNumber++;
        scrollBottom();
        refreshSidePanel();
      },
      error(data) {
        if (streamPara) streamPara.classList.remove('narration-streaming');
        appendError(data);
      },
    });
  } catch (err) {
    if (streamPara) streamPara.classList.remove('narration-streaming');
    appendError(err.message);
  } finally {
    $playerInput.disabled = false;
    $sendBtn.disabled = false;
    $playerInput.focus();
  }
}

// ── SSE reader ────────────────────────────────────────────────────────────

async function readSSE(body, handlers) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buf = '';

  // Event state persists across network chunks (an event may span reads).
  let event = null;
  let dataLines = [];

  const dispatch = () => {
    if (event === null && dataLines.length === 0) return;
    const name = event || 'message';
    const data = dataLines.join('\n');
    const handler = handlers[name];
    if (handler) handler(name === 'done' ? tryParseJSON(data) : data);
    event = null;
    dataLines = [];
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    const lines = buf.split('\n');
    buf = lines.pop();  // incomplete last line stays in buffer

    for (let line of lines) {
      if (line.endsWith('\r')) line = line.slice(0, -1);  // sse-starlette uses \r\n

      if (line === '') {
        dispatch();                       // blank line terminates an event
      } else if (line.startsWith(':')) {
        continue;                         // comment line, ignore
      } else if (line.startsWith('event:')) {
        event = line.slice(6).replace(/^ /, '');
      } else if (line.startsWith('data:')) {
        // Strip exactly one leading space (SSE spec) — preserve all other
        // whitespace so spaces inside narration tokens survive.
        dataLines.push(line.slice(5).replace(/^ /, ''));
      }
    }
  }
  dispatch();  // flush any trailing event with no terminating blank line
}

function tryParseJSON(s) {
  try { return JSON.parse(s); } catch (_) { return s; }
}

// ── Side panel refresh ────────────────────────────────────────────────────

async function refreshSidePanel() {
  if (!campaignId) return;
  try {
    const [campResp, logResp] = await Promise.all([
      fetch(`${API}/campaigns/${campaignId}`),
      fetch(`${API}/campaigns/${campaignId}/log?n=1`),
    ]);
    const campaign = campResp.ok ? await campResp.json() : null;
    const log = logResp.ok ? await logResp.json() : [];
    const lastEntry = log.length > 0 ? log[0] : null;
    if (campaign) renderSidePanel(campaign, lastEntry);
  } catch (_) { /* non-fatal */ }
}

// ── Render ────────────────────────────────────────────────────────────────

function renderSidePanel(campaign, logEntry) {
  const gt = campaign.game_time || {};
  $gameTime.textContent = `⏱ Day ${gt.day ?? '?'} · ${capitalize(gt.segment ?? '')}`;

  // PC sheet comes from campaign creation defaults — we don't have it directly
  // so render what we know; log scene_snapshot has present list
  $pcSheet.innerHTML = `<div class="pc-name">Hero</div>
<div class="attr-grid">
  <span>STR</span><span>—</span>
  <span>DEX</span><span>—</span>
  <span>INT</span><span>—</span>
  <span>CHA</span><span>—</span>
  <span>WIL</span><span>—</span>
</div>`;

  if (logEntry && logEntry.scene_snapshot) {
    renderSceneFromSnapshot(logEntry.scene_snapshot);
  } else {
    $sceneInfo.innerHTML = '<div class="scene-location">—</div>';
  }
}

function renderSceneFromSnapshot(snapshot) {
  if (!snapshot) return;
  const loc = snapshot.location || '—';
  const present = (snapshot.present || []).join(', ') || '—';
  $sceneInfo.innerHTML = `
    <div class="scene-location">${escHtml(loc)}</div>
    <div class="scene-present">Present: ${escHtml(present)}</div>`;
}

// ── DOM helpers ───────────────────────────────────────────────────────────

function appendReasoningBlock() {
  const details = document.createElement('details');
  details.className = 'reasoning-block';
  details.open = true;
  const summary = document.createElement('summary');
  summary.textContent = 'Thinking…';
  const pre = document.createElement('pre');
  details.appendChild(summary);
  details.appendChild(pre);
  $narration.appendChild(details);
  scrollBottom();
  return { details, pre, sealed: false };
}

function appendPlayerInput(text) {
  const p = document.createElement('p');
  p.className = 'player-input';
  p.textContent = text;
  $narration.appendChild(p);
  scrollBottom();
}

function appendStreamingPara() {
  const p = document.createElement('p');
  p.className = 'narration narration-streaming';
  $narration.appendChild(p);
  scrollBottom();
  return p;
}

function appendError(msg) {
  const p = document.createElement('p');
  p.className = 'error';
  p.textContent = msg;
  $narration.appendChild(p);
  scrollBottom();
}

function scrollBottom() {
  $narration.scrollTop = $narration.scrollHeight;
}

function capitalize(s) {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : '';
}

function escHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

// ── Boot ─────────────────────────────────────────────────────────────────

window.addEventListener('hashchange', () => {
  const id = location.hash.slice(1);
  if (id && id !== campaignId) loadCampaign(id);
});

init();
