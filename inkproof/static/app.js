
'use strict';

// All manuscript text and AI output pass through esc before entering a template.
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[char]);

const paths = {
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2',
  search: 'M18 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M16 15l5 6',
  save: 'M7 17H5a4 4 0 0 1 0-8 7 7 0 0 1 13-1 5 5 0 0 1 1 10h-2M9 16l3 3 5-6',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5',
  left: 'm15 6-6 6 6 6',
  right: 'm9 6 6 6-6 6',
  down: 'm6 9 6 6 6-6',
  up: 'm6 15 6-6 6 6',
  close: 'M6 6l12 12M6 18 18 6',
  tick: 'm4 12 5 5L20 6',
  check: 'm2 12 5 5L18 6m-6 10 1 1 9-10',
  note: 'M4 16 17 3l4 4L8 20l-5 1ZM14 6l4 4M13 20h8',
  time: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  terminal: 'M3 5h18v14H3zM7 9l3 3-3 3m6 0h4',
  copy: 'M8 8h12v13H8zM15 4V3H3v12h1',
  refresh: 'M20 10A8 8 0 0 0 6 7L3 10m0-6v6h6m-5 4a8 8 0 0 0 14 3l3-3m0 6v-6h-6',
  lock: 'M6 10h12v11H6zM8 10V7a4 4 0 0 1 8 0v3m-4 5v1',
  file: 'M5 3h9l5 5v13H5zM14 3v5h5M9 12h6m-6 4h4',
  book: 'M12 6C9 4 6 4 2 5v14q6-2 10 1 4-3 10-1V5c-4-1-7-1-10 1v14',
  pin: 'M6 3h12v18l-6-4-6 4z',
  warn: 'M12 3 2 20h20ZM12 9v4m0 3v.25',
  undo: 'M9 5 3 11l6 6M3 11h11q7 0 7 8',
  stats: 'M3 20h18M6 16V9m6 7V4m6 12v-5',
  message: 'M3 4h18v13H9l-5 4v-4H3zM7 9h10M7 13h5',
  play: 'M6 3v18l14-9Z',
};
const icon = key => `<svg viewBox="0 0 24 24" aria-hidden="true" class="icon"><path d="${paths[key]}"/></svg>`;
const button = (action, label, cls = '', disabled = false, title = '') =>
  `<button type="button" class="${cls}" data-action="${action}"${disabled ? ' disabled' : ''}
    ${title ? `aria-label="${title}" title="${title}"` : ''}>${label}</button>`;

const sheet = $('#sheet');
const small = matchMedia('(max-width: 840px)');
let state, selected, undo, token, toastTimer, relayView;
let pairing = false, labelDraft, sessionTimer, sessionProbe;
let reconnectTimer, reconnectFailures = 0;
let chapter = '', filter = '', expanded = false, comparison = 'diff', busy = false;
let pollTimer, polling = false, checkingStart = false, disconnected = false, conflict = false;
const direct = () => state?.codex?.enabled && !state.demo;
const running = () => direct() && (checkingStart || state.codex.status === 'running');
const readOnly = () => running() || conflict;
const localNotes = new Map();

const labels = {
  pending: '待决定', later: '稍后看', agree: '已同意', custom: '附条件',
  reject: '不同意', verify: '待核对', accept: '已接受', return: '已退回', keep: '保留原文',
};
const statuses = Object.keys(labels);
const isExtra = row => Object.hasOwn(row, 'dismissed');
const status = row => row.draft ? (row.verdict === 'pending' ? 'verify' : row.verdict) : row.decision;
const awaitsAuthor = row => ['pending', 'verify'].includes(status(row));
const awaitsAI = row => ['agree', 'custom', 'return'].includes(status(row));
const current = () => [...state.items, ...state.extras].find(row => row.id === selected);
const count = key => state.items.filter(row => status(row) === key).length;
const unexpected = () => state.extras.filter(row => !row.dismissed);
const section = row => row.location?.replace(/ · 第 \d+ [行段]$/, '') || '未标注章节';
const queue = () => state.items.filter(row => (!chapter || section(row) === chapter) && (!filter || status(row) === filter));

function flash(message) {
  const el = $('#toast');
  clearTimeout(toastTimer);
  el.textContent = message;
  toastTimer = setTimeout(() => { el.textContent = ''; }, 3200);
}

async function request(path, data, signal) {
  const headers = data ? {'Content-Type': 'application/json'} : {};
  if (path !== 'session' && !pairing && token) headers.Authorization = 'Bearer ' + token;
  const response = await fetch('/api/' + path, {
    method: data ? 'POST' : 'GET', cache: 'no-store', redirect: 'error', signal,
    credentials: 'same-origin', headers,
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw Object.assign(new Error(detail.error || `请求失败（${response.status}）`), {status: response.status});
  }
  return response;
}

// Bound stalls, not total transfer time. A full round can take much longer to
// download over a mobile connection while the server is still making progress.
async function requestJSON(path, data, controller = new AbortController()) {
  let timer;
  // The desktop may need several window reads before it can confirm a selection.
  const stall = path === 'desktop' ? 90000 : location.hostname.endsWith('.ts.net') ? 25000 : (data ? 15000 : 12000);
  const keepAlive = () => {
    clearTimeout(timer);
    timer = setTimeout(() => controller.abort(), stall);
  };
  keepAlive();
  try {
    const response = await request(path, data, controller.signal);
    if (!response.body?.getReader) return await response.json();
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const chunks = [];
    keepAlive();
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      keepAlive();
      chunks.push(decoder.decode(value, {stream: true}));
    }
    chunks.push(decoder.decode());
    return JSON.parse(chunks.join(''));
  } finally {
    clearTimeout(timer);
  }
}

function resetWelcome() {
  clearTimeout(reconnectTimer);
  relayView?.destroy();
  relayView = null;
  $('#masthead').classList.remove('on-paper');
  state = null;
  stopSessionCheck();
  selected = undo = null;
  chapter = filter = '';
  clearTimeout(pollTimer);
  clearTimeout(toastTimer);
  checkingStart = disconnected = conflict = false;
  localNotes.clear();
  sheet.close();
  $('#workspace').hidden = true;
  for (const id of ['tools', 'document', 'queue', 'navigation', 'job-status', 'notice', 'reading', 'controls', 'sheet', 'toast']) {
    $('#' + id).textContent = '';
  }
  $('#welcome').hidden = false;
}

function login(error = '') {
  resetWelcome();
  $('#welcome').innerHTML = `<form id="login">
    <h1>打开评审</h1><p>粘贴电脑上 InkProof 显示的完整链接或访问令牌。</p>
    <label for="token">链接或令牌</label>
    <input id="token" type="password" autocomplete="off" required autofocus>
    <p role="alert" class="error">${esc(error)}</p>
    <button type="submit" class="primary">连接到电脑</button></form>`;
}

function pairCode() {
  return /^\/pair\/([A-Za-z0-9_-]+)\/?$/.exec(location.pathname)?.[1];
}

function showPairing() {
  resetWelcome();
  const device = small.matches || matchMedia('(pointer: coarse)').matches ? '我的手机' : '我的电脑';
  $('#welcome').innerHTML = `<form id="pair-form" class="pairing">
    <div class="pair-host">${icon('lock')}${esc(location.host)}</div>
    <h1>配对这台设备</h1>
    <p>配对后，InkProof 会记住这个浏览器 <strong>90 天</strong>。请只在自己的设备上配对。</p>
    <label for="device-label">设备名称 <span>（可选）</span></label>
    <input id="device-label" type="text" maxlength="32" autocomplete="off" value="${esc(labelDraft ?? device)}" placeholder="${device}">
    <p id="pair-error" role="alert" class="error"></p>
    <button id="pair-submit" type="submit" class="primary">配对并打开</button>
    <p class="pair-hint">${icon('pin')}<span>配对后请收藏首页，下次用同一浏览器直接打开。想用系统浏览器？请先用它打开本页再配对。</span></p>
  </form>`;
}

function scanAgain(message = '') {
  resetWelcome();
  labelDraft = undefined;
  history.replaceState(null, '', '/');
  $('#welcome').innerHTML = `<form id="pair-help" class="pairing">
    <h1>扫码配对</h1>
    ${message ? `<p role="alert" class="error">${esc(message)}</p>` : ''}
    <p>请扫描电脑上新生成的 InkProof 配对码，选择「配对并打开」。</p>
    <p class="pair-hint">${icon('pin')}<span>已经配对过？请在上次配对的浏览器中打开首页。微信和系统浏览器需要分别配对。</span></p>
    <button type="submit" class="outline">重新检查配对</button>
  </form>`;
}

function retryConnection(message, auto = true) {
  resetWelcome();
  $('#welcome').innerHTML = `<form id="reconnect" class="pairing" data-auto="${auto}">
    <h1>连接到电脑</h1><p role="alert">${esc(message)}</p>
    ${auto ? '<p>恢复连接后会自动打开。</p>' : ''}
    <button type="submit" class="primary">重试连接</button></form>`;
  if (auto && !document.hidden) {
    reconnectTimer = setTimeout(reconnect, 2500 * 2 ** Math.min(reconnectFailures++, 3));
  }
}

// Retry only the session/state reads. Never replay a pairing submission.
function reconnect() {
  if (!document.hidden && !state && !busy && $('#reconnect')?.dataset.auto === 'true') perform(connect);
}

async function pairDevice() {
  const code = pairCode();
  if (!pairing || !code) return scanAgain();
  const field = $('#device-label');
  labelDraft = field.value.trim() || field.placeholder;
  $('#pair-submit').disabled = true;
  try {
    const result = await requestJSON('pair', {code, label: labelDraft});
    if (!result.ok) return scanAgain(result.error || '配对码已失效，请重新扫码。');
  } catch (error) {
    if (error.status === 400) {
      $('#pair-error').textContent = error.message;
      $('#pair-submit').disabled = false;
      return;
    }
    throw error;
  }
  history.replaceState(null, '', '/');
  labelDraft = undefined;
  await refresh();
  flash('已配对，请收藏当前首页，下次直接打开');
}

async function connect() {
  clearTimeout(reconnectTimer);
  let session;
  try {
    session = await requestJSON('session');
  } catch (error) {
    // Older HTTP servers know only the original fragment-token flow.
    if (location.protocol === 'http:' && [401, 404].includes(error.status)) session = {pairing: false};
    else return retryConnection('暂时无法连接电脑，请检查网络和 InkProof 服务后重试。');
  }
  pairing = session.pairing === true;
  if (pairing) {
    token = undefined;
    if (session.authenticated) {
      history.replaceState(null, '', '/');
      return refresh();
    }
    if (session.authenticated === false) forgetActiveRelay();
    return pairCode() ? showPairing() : scanAgain();
  }
  if (!token) {
    try { token = sessionStorage.getItem('inkproof.token'); } catch { /* manual entry */ }
  }
  if (token && /^[A-Za-z0-9_-]+$/.test(token)) return refresh();
  login();
}

function showError(error) {
  const message = error.status ? error.message : '无法连接到电脑，请检查网络和 InkProof 服务。';
  if (!state && (!error.status || error.status >= 500 || [408, 429].includes(error.status))) {
    return retryConnection(message);
  }
  if (pairing) {
    if (error.status === 401) {
      if (!state) forgetActiveRelay();
      return scanAgain(message);
    }
    if (!state) return retryConnection(message, error.status === 403);
    if (error.status === 403 && relayView) {
      scheduleSessionCheck(0);
      return;
    }
    if (error.status === 403) return scanAgain(message);
  }
  if (!state || error.status === 401 || error.status === 403) {
    login(message);
    return;
  }
  if (!sheet.open) openSheet('未能完成操作', '', 'failure');
  $('#error').innerHTML = esc(message) + (error.status === 409
    ? `${$('#input') ? '<p>在这里刷新可暂存尚未提交的文字。请重新核对后再提交。</p>' : ''}<div>${button('refresh', icon('refresh') + '刷新', 'outline')}</div>`
    : '');
}

async function perform(task) {
  if (busy) return;
  busy = true;
  document.body.setAttribute('aria-busy', 'true');
  try {
    await task();
  } catch (error) {
    console.error(error);
    showError(error);
  } finally {
    busy = false;
    document.body.removeAttribute('aria-busy');
  }
}

function firstTask() {
  if (direct() && state.codex.kind === 'revise' && state.codex.status === 'done') {
    const change = state.items.find(row => status(row) === 'verify');
    if (change) return change.id;
  }
  return state.items.find(awaitsAuthor)?.id ?? unexpected()[0]?.id ?? null;
}

async function refresh() {
  loadSession(await requestJSON('state'));
}

function loadSession(nextState, background = false) {
  clearTimeout(reconnectTimer);
  reconnectFailures = 0;
  const previous = state?.version;
  const old = state && !relayView && current();
  const waiting = running();
  const targets = waiting ? new Set(state.items.filter(awaitsAI).map(row => row.id)) : null;
  state = nextState;
  checkingStart = disconnected = conflict = false;
  if (!pairing) {
    try { sessionStorage.setItem('inkproof.token', token); } catch { /* session only */ }
  }
  sheet.close();
  $('#workspace').hidden = state.mode === 'relay';
  $('#welcome').hidden = true;
  $('#welcome').textContent = '';
  if (state.mode === 'relay') {
    relayView = mountRelay(state, {requestJSON, esc, icon, flash, onAuthError: showError, small});
    scheduleSessionCheck();
    return;
  }
  if (previous !== state.version) undo = null;
  let next = selected;
  if (!current() || !old || (awaitsAI(old) && !current().draft)) next = firstTask();
  if (waiting && !running() && state.codex?.status === 'done') {
    next = state.items.find(row => targets.has(row.id) && status(row) === 'verify')?.id ?? firstTask();
    chapter = filter = '';
  }
  if (!queue().some(row => row.id === next)) chapter = filter = '';
  if (!state.items.length && !state.extras.length) next = null;
  navigate(next);
  schedulePoll();
  scheduleSessionCheck();
  if (waiting && !running() && state.codex?.status === 'done') {
    flash(state.codex.skipped?.length ? 'Codex 已完成，请查看跳过原因' : state.codex.message || 'Codex 已完成，请逐条核对');
  } else if (!background && previous != null) {
    flash(previous === state.version ? '已是最新内容' : '已更新评审内容');
  }
}

// Check only the pairing cookie. Reloading the manuscript here would dismiss
// the editor and lose the author's position when returning from another app.
function stopSessionCheck() {
  clearTimeout(sessionTimer);
  sessionProbe?.abort();
  sessionProbe = null;
}

function scheduleSessionCheck(delay = 30000) {
  clearTimeout(sessionTimer);
  if (pairing && state && !document.hidden && !sessionProbe) {
    sessionTimer = setTimeout(checkSession, delay);
  }
}

async function checkSession() {
  if (!pairing || !state || document.hidden || sessionProbe) return;
  if (busy) return scheduleSessionCheck(500);
  const snapshot = state;
  const probe = new AbortController();
  sessionProbe = probe;
  const timeout = setTimeout(() => probe.abort(), 10000);
  let expired = false;
  let offline = false;
  try {
    const session = await (await request('session', null, probe.signal)).json();
    expired = session.pairing === true && session.authenticated === false;
  } catch (error) {
    expired = error.status === 401;
    offline = !expired;
  } finally {
    clearTimeout(timeout);
  }
  if (sessionProbe !== probe) return;
  sessionProbe = null;
  if (busy || state !== snapshot) return scheduleSessionCheck(500);
  if (expired) return scanAgain('此浏览器的配对已失效，请重新扫码。');
  if (offline) flash('暂时无法连接电脑，恢复网络后会重试');
  scheduleSessionCheck();
}

// A lost POST response is ambiguous. Reconnect with GET only so the same
// author confirmation can never launch a second job.
function schedulePoll(delay = 1500) {
  clearTimeout(pollTimer);
  if (running() && !document.hidden && !polling) pollTimer = setTimeout(pollJob, delay);
}

async function pollJob() {
  if (!running() || document.hidden || polling) return;
  if (busy) return schedulePoll();
  polling = true;
  const snapshot = state;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const job = await (await request('codex', null, controller.signal)).json();
    if (state !== snapshot || busy) return;
    if (job.status === 'running') {
      const changed = disconnected || checkingStart || job.jobId !== state.codex.jobId ||
        job.message !== state.codex.message;
      checkingStart = disconnected = false;
      state.codex = job;
      if (changed) renderJob();
      return;
    }
    const updated = await (await request('state', null, controller.signal)).json();
    if (state !== snapshot || busy) return;
    const unknown = checkingStart && job.jobId === state.codex.jobId;
    loadSession(updated, true);
    if (unknown && !running()) flash('未检测到新任务，请核对后再试');
  } catch (error) {
    if (state !== snapshot || busy) return;
    if (error.status === 401 || error.status === 403) return showError(error);
    if (error.status === 409) {
      // The task has finished, but its source may have changed. Never
      // continue polling or accept decisions against this stale manuscript.
      checkingStart = disconnected = false;
      conflict = true;
      state.codex = {...state.codex, status: 'failed', message: error.message};
      sheet.close();
      render();
      return;
    }
    disconnected = true;
    renderJob();
  } finally {
    clearTimeout(timeout);
    polling = false;
    schedulePoll(disconnected ? 3000 : 1500);
  }
}

async function startJob() {
  if (!direct() || readOnly() || !sheet.open || sheet.dataset.type !== 'confirm-codex') return;
  const kind = state.items.length ? 'revise' : 'review';
  if (kind === 'revise' && !state.items.some(awaitsAI)) return;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  let result;
  try {
    result = await (await request('codex', {version: state.version, kind}, controller.signal)).json();
  } catch (error) {
    if (error.status) {
      if (error.status === 409) $('#sheet [data-action=run-codex]').disabled = true;
      throw error;
    }
    checkingStart = true;
    disconnected = true;
  } finally {
    clearTimeout(timeout);
  }
  if (result) state = result;
  undo = null;
  if (!running() && state.codex.status === 'done') chapter = filter = '';
  navigate(running() ? null : firstTask());
  schedulePoll();
}

function renderJob() {
  const host = $('#job-status');
  if (!direct()) {
    host.textContent = '';
    return;
  }
  const job = state.codex;
  const task = job.kind === 'review' ? '评审' : '试改';
  if (!running() && job.status === 'done' && job.skipped?.length) {
    host.innerHTML = `<details class="job-skipped"><summary>Codex 跳过 ${job.skipped.length} 条，查看原因</summary>
      <ul>${job.skipped.map(row => `<li><strong>${esc(row.id)}</strong> ${esc(row.reason)}</li>`).join('')}</ul></details>`;
    return;
  }
  const failed = job.status === 'failed' && !running();
  let text = '';
  if (running()) {
    text = disconnected
      ? '正在重新连接电脑，任务不会重复提交'
      : job.message || `Codex 正在${task}，完成后自动显示结果`;
  } else if (failed) {
    text = job.message || `Codex ${task}失败，请检查电脑上的 Codex。`;
  }
  const retry = failed && !conflict && (!state.items.length || state.items.some(awaitsAI));
  host.innerHTML = text ? `<div class="job-bar${failed ? ' failed' : ''}"><div class="measure">
    ${failed ? icon('warn') : '<i aria-hidden="true"></i>'}<span>${esc(text)}</span>
    ${retry ? button('codex', '重试', 'link') : ''}</div></div>` : '';
}

// Move only within the chosen subset. A filtered list can shrink after a decision.
function afterDecision(previousQueue, id) {
  const index = previousQueue.findIndex(row => row.id === id);
  const order = [...previousQueue.slice(index + 1), ...previousQueue.slice(0, index)];
  // A verification run should never slip into approvals for unreviewed text.
  const phase = previousQueue[index] && status(previousQueue[index]);
  const available = new Set(queue().filter(row =>
    filter === 'later' || (awaitsAuthor(row) && (status(row) === 'verify') === (phase === 'verify'))
  ).map(row => row.id));
  const next = order.find(row => available.has(row.id));
  return next?.id ?? unexpected()[0]?.id ?? null;
}

async function act(data, mode = 'advance') {
  if (readOnly()) return;
  const row = current();
  const previousQueue = queue();
  const previousStatus = row && !isExtra(row) && status(row);
  state = await (await request('action', {version: state.version, ...data})).json();
  sheet.close();
  undo = null;
  let next;
  if (mode === 'undo') {
    chapter = filter = '';
    next = data.id;
    flash('已撤销');
  } else if (data.action === 'simulate') {
    chapter = filter = '';
    next = state.items.find(item => status(item) === 'verify')?.id ?? firstTask();
    flash('示例试改已生成，请逐条核对');
  } else if (mode === 'stay') {
    if (!queue().some(item => item.id === data.id)) filter = chapter = '';
    next = data.id;
  } else {
    if (data.action === 'decide' && !row.draft) {
      undo = {label: labels[data.decision], data: {action: 'decide', id: row.id, decision: row.decision, note: row.note}};
    }
    if (data.action === 'verify' && previousStatus === 'verify') {
      undo = {label: labels[data.verdict], data: {action: 'verify', id: row.id, verdict: 'pending', feedback: ''}};
    }
    next = data.action === 'dismiss' ? unexpected()[0]?.id ?? null : afterDecision(previousQueue, data.id);
    if (data.action === 'dismiss') flash('计划外改动已排除');
  }
  if (data.id != null) localNotes.delete(data.id);
  navigate(next);
  schedulePoll();
}

function navigation(rows, row) {
  const isIssue = row && !isExtra(row);
  const index = row ? rows.findIndex(entry => entry.id === row.id) : -1;
  const label = !row ? (state.items.length ? '本轮进度' : '开始评审')
    : isIssue ? (row.draft ? '核对试改' : '评审意见') : '计划外改动';
  const steps = row ? `<span class="steps"><b>${index + 1}</b> / ${rows.length}</span>` : '';
  if (!state.items.length) {
    $('#navigation').innerHTML = '';
    return;
  }
  const bars = isIssue && rows.length <= 60 ? rows.map((entry, i) =>
    `<i class="${index === i ? 'now' : !awaitsAuthor(entry) && status(entry) !== 'later' ? 'done' : ''}"></i>`).join('') : '';
  $('#navigation').innerHTML = `<div class="measure nav-row">
    ${button('queue', icon('list') + (filter || chapter ? '筛选结果' : '全部意见'), 'link mobile')}
    <div class="position"><span class="${row ? 'desktop' : ''}">${label}</span>${steps}</div>
    <div class="arrows">${row
      ? button('prev', icon('left'), 'bare', index <= 0, '上一条') +
        button('next', icon('right'), 'bare', index >= rows.length - 1, '下一条')
      : button('all', '浏览意见' + icon('right'), 'link', !state.items.length)}</div>
    </div>${bars ? `<div class="track" aria-hidden="true">${bars}</div>` : ''}`;
}

function header() {
  $('#masthead').classList.toggle('on-paper', !!state.items.length);
  $('#document').innerHTML = `${icon('file')}<span title="${esc(state.name)}">${esc(state.name)}</span>${state.demo ? '<strong>示例</strong>' : ''}`;
  $('#tools').innerHTML = button('refresh', icon('refresh'), 'bare', false, '刷新') +
    button('records', icon('history') + '<span>记录</span>', 'bare records', false, '审阅记录与任务') +
    (state.demo ? button('codex', icon('play') + '<span>模拟试改</span>', 'outline', false, '模拟试改')
      : button('codex', icon('terminal') + '<span>Codex</span>', direct() ? 'outline direct' : 'outline', readOnly(), '交给 Codex')) +
    button('export', icon('export') + '<span>导出</span>', 'primary', conflict, '导出');
}

function pick(key, label, options, value) {
  return `<label class="pick"><select aria-label="${label}" data-pick="${key}">
    <option value="">${label}</option>${options.map(([k, name]) =>
    `<option value="${esc(k)}"${k === value ? ' selected' : ''}>${esc(name)}</option>`).join('')}</select>${icon('down')}</label>`;
}

function queueBody(mobile = false) {
  if (!state.items.length) return '';
  const locations = [...new Set(state.items.map(section))].map(loc => [loc, loc]);
  const states = statuses.filter(key => count(key)).map(key => [key, labels[key] + ' (' + count(key) + ')']);
  if (filter && !states.some(([key]) => key === filter)) states.push([filter, labels[filter] + ' (0)']);
  const rows = queue();
  const line = row => {
    const extra = isExtra(row);
    const key = extra ? (row.dismissed ? 'keep' : 'warn') : status(row);
    const label = extra ? (row.dismissed ? '已排除' : '待核对') : labels[key];
    const title = extra ? row.reason || '计划外改动' : row.title;
    return `<button class="queue-item" data-action="open" data-id="${esc(row.id)}"
      aria-current="${selected === row.id}">
      <span class="queue-top"><span>${esc(extra ? row.id + ' · ' + row.location : section(row))}</span>
      <span class="status ${key}">${label}</span></span>
      <span class="queue-title">${esc(title)}</span>
      ${extra ? '' : `<span class="queue-foot"><span class="priority ${row.severity}">${importance(row)}</span>${esc(row.id)}</span>`}
      </button>`;
  };
  return `<div class="queue-heading">
    ${mobile ? '' : `<h2>评审意见 <small>${state.items.length}</small></h2>`}
    ${button('overview', icon('stats') + '本轮进度', 'link')}</div>
    ${mobile ? `<div class="file-name">${esc(state.name)}</div>` : ''}
    <label class="find">${icon('search')}<input type="search" placeholder="查找意见、原文或批注" aria-label="查找意见、原文或批注"></label>
    <div class="filters">${pick('chapter', '全部章节', locations, chapter)}${pick('status', '全部状态', states, filter)}</div>
    <div class="no-match" hidden>未找到相关意见</div>
    <div class="queue-scroll">
      ${rows.map(line).join('') || `<div class="empty">没有符合条件的意见${button('all', '清除筛选', 'link')}</div>`}
      ${state.extras.length ? `<h3 class="extra-head">${icon('warn')}计划外改动 <small>${state.extras.length}</small></h3>${state.extras.map(line).join('')}` : ''}
    </div>`;
}


function searchQueue(input) {
  const container = input.closest('.sheet-body, #queue');
  const q = input.value.trim().toLowerCase();
  const byId = new Map([...state.items, ...state.extras].map(row => [row.id, row]));
  let count = 0, extras = 0;
  for (const el of container.querySelectorAll('.queue-item')) {
    const row = byId.get(el.dataset.id);
    const values = [row.id, row.title, row.location, row.before, row.reason, row.suggestion,
      row.note, row.feedback, row.draft?.after, row.draft?.comment, row.after];
    el.hidden = q && !values.some(v => v?.toLowerCase().includes(q));
    if (!el.hidden) {
      count++;
      if (isExtra(row)) extras++;
    }
  }
  const head = container.querySelector('.extra-head');
  if (head) head.hidden = !extras;
  container.querySelector('.no-match').hidden = !q || !!count;
  container.querySelector('.queue-scroll').scrollTop = 0;
}

function extraAlert(row) {
  const n = unexpected().length;
  return n && (!row || !isExtra(row)) ? button('extra',
    icon('warn') + `计划外改动 ${n} 处<span>不会导出</span>` + icon('right'), 'notice') : '';
}

function excerpt(row) {
  const draft = row.draft;
  const hasContext = row.left || row.right;
  const left = row.left || '', right = row.right || '';
  // Keep the immediate sentence visible for short, phrase-level review anchors.
  const nearLeft = Array.from(left.split('\n').pop()).slice(-38).join('');
  const nearRight = Array.from(right.split('\n')[0]).slice(0, 38).join('');
  const prefix = expanded ? left : (left.length > nearLeft.length && nearLeft ? '…' : '') + nearLeft;
  const suffix = expanded ? right : nearRight + (right.length > nearRight.length && nearRight ? '…' : '');
  const compare = draft ? `<div class="switch" aria-label="显示方式" role="group">
    ${[['diff', '显示增删'], ['before', '原文'], ['after', '改后']].map(([value, name]) =>
    `<button type="button" data-action="compare" data-view="${value}" aria-pressed="${comparison === value}">${name}</button>`).join('')}</div>`
    : `<h2>${icon('book')}论文原文</h2>`;
  const toggle = hasContext ? button('context', (expanded ? '收起上下文' : '展开上下文') + icon(expanded ? 'up' : 'down'), 'link') : '';
  let content = `<mark>${esc(row.before)}</mark>`;
  if (draft) {
    if (comparison === 'before') content = esc(row.before);
    if (comparison === 'after') content = esc(draft.after) || '<em>该处已删除</em>';
    if (comparison === 'diff') {
      content = draft.diff.map(([tag, text]) => tag === 'delete' ? `<del>${esc(text)}</del>` :
        tag === 'insert' ? `<ins>${esc(text)}</ins>` : esc(text)).join('');
    }
  }
  const changeSize = tag => draft.diff.reduce((n, [op, text]) => op === tag ? n + Array.from(text).length : n, 0);
  const removed = draft && changeSize('delete');
  const added = draft && changeSize('insert');
  const summary = draft && comparison === 'diff' ? `<div class="legend">
    ${removed ? `<span class="removed">删除 ${removed} 字</span>` : ''}
    ${added ? `<span class="added">新增 ${added} 字</span>` : ''}
    </div>` : '';
  return `<section class="excerpt">
    <div class="excerpt-head">${compare}${toggle}</div>
    <blockquote><span>${esc(prefix)}</span>${content}<span>${esc(suffix)}</span></blockquote>
    ${summary}
  </section>`;
}

function note(heading, text, symbol, cls = '') {
  return text ? `<section class="note ${cls}"><h2>${icon(symbol)}${heading}</h2><p>${esc(text)}</p></section>` : '';
}

function importance(row) {
  return ({critical: '关键', major: '重要', minor: '一般'})[row.severity] || '一般';
}

function issue(row) {
  const s = status(row);
  const reasoning = note('评审理由', row.reason, 'message') + note('修改建议', row.suggestion, 'note');
  const details = row.draft
    ? note(row.note ? '我的要求' : '已同意的建议', row.note || row.suggestion, 'pin', 'mine') + excerpt(row) +
      note('试改说明', row.draft.comment, 'message') +
      note('退回理由', row.feedback, 'undo') +
      `<details><summary>原评审意见</summary>${reasoning}${readOnly() ? '' : button('reset', '重新决定是否试改', 'link')}</details>`
    : excerpt(row) + reasoning + note(s === 'reject' ? '不同意的理由' : '我的要求', row.note, 'pin', 'mine');
  return `<div class="meta"><span class="place">${icon('pin')}${esc(row.location)}</span>
    <span class="status ${s}">${labels[s]}</span></div>
    <h1 tabindex="-1">${esc(row.title)}</h1>
    <div class="identifier"><span class="level ${row.severity}"><i></i>${importance(row)}</span>${esc(row.id)}
      ${button('item-history', icon('history') + '本条记录', 'link')}</div>
    ${details}`;
}

function extra(row) {
  // Unplanned edits have no trusted anchor. Show both full texts and mark
  // the part between their common prefix and suffix without splitting Unicode pairs.
  const before = Array.from(row.before);
  const after = Array.from(row.after);
  const max = Math.min(before.length, after.length);
  let start = 0, end = 0;
  while (start < max && before[start] === after[start]) start++;
  while (end < max - start && before.at(-1-end) === after.at(-1-end)) end++;
  const highlight = (text, tag) => {
    const stop = text.length - end;
    const change = esc(text.slice(start, stop).join(''));
    return esc(text.slice(0, start).join('')) +
      (change ? `<${tag}>${change}</${tag}>` : '') + esc(text.slice(stop).join(''));
  };
  return `<div class="meta"><span class="place">${icon('pin')}${esc(row.location)}</span>
      <span class="status ${row.dismissed ? 'keep' : 'warn'}">${row.dismissed ? '已排除' : '待核对'}</span></div>
    <h1 tabindex="-1">计划外改动</h1><p>${esc(row.reason)}</p>
    <section class="excerpt"><h2>论文原文</h2><blockquote>${highlight(before, 'del') || '<em>空</em>'}</blockquote>
    <h2>提议改为</h2><blockquote>${highlight(after, 'ins') || '<em>删除这段文字</em>'}</blockquote></section>
    <p>这处改动不在你同意的试改范围内，已从修订稿中排除。</p>`;
}

function nextAction() {
  if (readOnly()) return '';
  if (direct()) return button('codex', icon('terminal') + '请 Codex 试改', 'primary');
  return state.demo
    ? button('simulate', icon('play') + '模拟生成试改', 'primary')
    : button('codex', icon('terminal') + '复制给 Codex 的指令', 'primary');
}

function startReview() {
  const auto = direct(), waiting = running();
  const noResults = auto && !waiting && state.codex.status === 'done';
  const title = waiting ? '正在评审论文' : noResults ? '本次没有可定位的意见' : '准备评审';
  const description = waiting ? '可以暂时离开此页。请保持电脑开机，评审完成后回来查看。'
    : noResults ? '请检查原稿及跳过原因。可以重新发起评审，也可以导入其他评审意见。'
    : auto ? '确认后，电脑上的 Codex 会阅读全文。你可以逐条提出要求，再核对每一处修改。'
    : '在电脑上把评审指令交给你的助手。导入结果后，刷新这里就能逐条审阅。';
  const actions = waiting ? button('tasks', icon('time') + '查看任务进度', 'outline')
    : button('codex', icon(auto ? 'play' : 'terminal') + (auto ? '请 Codex 评审' : '获取评审指令'), 'primary') +
      (auto ? '' : button('refresh', icon('refresh') + '刷新', 'outline'));
  return `<div class="start-panel">
    <div class="manuscript">
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <path d="M23 18 93 11 103 97 32 106Z" fill="#a3cfc5"/>
        <path d="M18 15H90V108H18Z" fill="#fff" stroke="#68a99d" stroke-width="1.5"/>
        <path d="M18 15H25V108H18Z" fill="#096456"/>
        <path d="M34 30H65" stroke="#0b6258" stroke-width="5"/>
        <path d="M34 43H80M34 50H72M34 70H77M34 77H62M34 93H72" stroke="#a0b9b7" stroke-width="2.5"/>
        <path d="M32 60H77" stroke="#ffdb78" stroke-width="9"/>
        <path d="M34 60H75" stroke="#9a7223" stroke-width="2"/>
        <path d="M79 48H111V70H96L87 78V70H79Z" fill="#086457"/>
        <path d="M88 59 93 64 103 54" fill="none" stroke="#fff" stroke-width="2.5"/>
      </svg>
      <div><div class="doc-type">${esc(state.name.split('.').pop().toUpperCase())} 文稿</div>
        <strong>${esc(state.name)}</strong></div>
    </div>
    <h1 tabindex="-1">${title}</h1><p>${description}</p>
    <div class="summary-actions">${actions}</div>
    <div class="pathway">
      <div>${icon('message')}<span><b>看评审</b>对照原文</span></div>${icon('right')}
      <div>${icon('note')}<span><b>提要求</b>划定范围</span></div>${icon('right')}
      <div>${icon('check')}<span><b>核对试改</b>逐条验收</span></div>
    </div>
    <p class="safety">${icon('lock')}原稿保持不变。只将你接受的修改写入副本。</p>
  </div>`;
}

function overview() {
  if (conflict) return '<h1 tabindex="-1">本轮已暂停</h1><p>当前显示上次读取的内容。请核对电脑上的原稿后再继续。</p>';
  if (!state.items.length) return startReview();
  const drafts = state.items.filter(awaitsAI).length;
  const todo = state.items.filter(awaitsAuthor).length;
  const kept = count('accept');
  const stats = statuses.filter(count).map(key =>
    `<button type="button" data-action="filter" data-key="${key}"><span class="status ${key}">${labels[key]}</span>
      <b>${count(key)}</b>${icon('right')}</button>`).join('');
  const heading = todo || running() ? '本轮进度' : drafts ? '可以试改了' : kept ? '已核对试改' : '本轮进度';
  let description = todo ? `还有 ${todo} 条意见等你处理。`
    : kept ? `已接受 ${kept} 条试改。导出时只合并这些改动，原稿保持不变。`
    : '尚无已接受的试改。你可以重新决定，或导出本轮评审记录。';
  if (drafts) {
    description = (todo ? `还有 ${todo} 条等你处理，` : '') + `${drafts} 条意见等待试改。`;
    if (running()) description += '等待时可以浏览意见，任务结束后再更改决定。';
    else if (state.demo) description += '演示使用预设改文，请对照你的要求核对。';
    else if (direct()) description += '确认后由电脑上的 Codex 试改，改完自动进入核对。';
    else description += '把指令交给 Codex，完成后刷新这里。';
  }
  return `<h1 tabindex="-1">${heading}</h1><p>${description}</p>
    <div class="summary-actions">${todo && !running() ? button('resume', '继续处理' + icon('right'), 'primary') : ''}
    ${drafts ? nextAction() : ''}
    ${kept && !drafts ? button('export', icon('export') + '导出修订稿', 'primary') : ''}</div>
    <h2>全部意见 <small>${state.items.length}</small></h2><div class="stats">${stats}</div>
    ${state.extras.length ? button('extras', icon('warn') + `计划外改动 ${state.extras.length} 处` + icon('right'), 'link') : ''}
    ${state.demo && !drafts && count('return') === 0 && !kept && !todo ? '<p class="hint">如需体验示例试改，请至少同意一条意见。</p>' : ''}`;
}

function controls(row) {
  let actions = '', layout = '';
  const overviewButton = button('overview', icon('stats') + '本轮进度', 'outline');
  if (readOnly()) {
    actions = row ? overviewButton : '';
  } else if (row && isExtra(row)) {
    actions = !row.dismissed ? button('dismiss', icon('tick') + '确认排除', 'primary') : overviewButton;
  } else if (row) {
    const s = status(row);
    if (['pending', 'later'].includes(s)) {
      layout = 'decision';
      actions = button('agree', icon('tick') + '同意试改', 'primary') +
        button('custom', icon('note') + '附条件试改', 'secondary') +
        button('reject', icon('close') + '不同意', 'outline') +
        (s === 'pending' ? button('later', icon('time') + '稍后看', 'outline') : button('reset', '恢复待决定', 'outline'));
    } else if (s === 'verify') {
      layout = 'verification';
      actions = button('accept', icon('check') + '接受试改', 'primary') +
        button('return', icon('undo') + '退回重改', 'secondary') + button('keep', '保留原文', 'outline');
    } else {
      const next = s === 'reject' ? button('explain', icon('note') + (row.note ? '修改理由' : '补充理由'), 'secondary') : overviewButton;
      if (!row.draft && awaitsAI(row)) layout = 'with-edit';
      actions = (awaitsAI(row) ? nextAction() : next) +
        (!row.draft && awaitsAI(row) ? button('edit-note', icon('note') + (row.note ? '编辑要求' : '补充要求'), 'secondary') : '') +
        (row.draft ? button('recheck', '重新核对', 'outline') : button('reset', '重新决定', 'outline'));
    }
  }
  const previous = undo && !readOnly()
    ? `<div class="undo"><span title="${esc(undo.data.id)}">${esc(undo.data.id)}</span>${undo.label}${button('undo', icon('undo') + '撤销', 'link')}</div>`
    : `<span class="safe">${icon('save')}${conflict ? '已暂停' : '已存至电脑'}</span>`;
  const shortcuts = ['pending', 'verify', 'accept'].map(key =>
    `<button type="button" data-action="filter" data-key="${key}" class="shortcut ${key}"
       ${count(key) ? '' : 'disabled'}>${labels[key]} <b>${count(key)}</b></button>`).join('');
  if (!state.items.length) return '';
  return `<div class="measure"><div class="audit">${previous}
    <div class="progress">${shortcuts}${button('overview', icon('stats'), 'bare', false, '查看本轮进度')}</div></div>
    ${actions ? `<div class="actions ${layout}">${actions}</div>` : ''}</div>`;
}

function render() {
  const row = current();
  $('#workspace').classList.toggle('start', !state.items.length);
  header();
  renderJob();
  $('#queue').innerHTML = small.matches ? '' : queueBody();
  navigation(row && isExtra(row) ? state.extras : queue(), row);
  $('#notice').innerHTML = extraAlert(row);
  $('#reading').innerHTML = row ? (isExtra(row) ? extra(row) : issue(row)) : overview();
  $('#controls').innerHTML = controls(row);
  $('#queue [aria-current="true"]')?.scrollIntoView({block: 'nearest'});
}

function navigate(id) {
  sheet.close();
  selected = id;
  comparison = 'diff';
  expanded = false;
  render();
  $('#scroll').scrollTop = 0;
  if (matchMedia('(max-height: 440px)').matches) window.scrollTo(0, 0);
  $('#reading h1')?.focus({preventScroll: true});
}


function openSheet(title, body, type) {
  sheet.dataset.type = type;
  sheet.innerHTML = `<div class="sheet-head"><h2 id="sheet-title">${title}</h2>
    ${button('close', icon('close'), 'bare', false, '关闭')}</div>
    <div class="sheet-body">${body}</div><div id="error" class="error" role="alert"></div>`;
  if (!sheet.open) sheet.showModal();
  sheet.scrollTop = 0;
}

function queueSheet() {
  openSheet('评审意见', queueBody(true), 'queue');
  $('#sheet [aria-current="true"]')?.scrollIntoView({block: 'nearest'});
}

const when = value => {
  if (!value || !Number.isFinite(Date.parse(value))) return '';
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  });
};

function recordTabs(tasks) {
  return `<div class="record-tabs" role="group" aria-label="记录类型">
    <button type="button" data-action="records" aria-pressed="${!tasks}">变更记录</button>
    <button type="button" data-action="tasks" aria-pressed="${tasks}">Codex 任务</button>
  </div>`;
}

function eventMarkup(entry, single) {
  const row = state.items.find(r => r.id === entry.id);
  const after = entry.after != null ? `<p class="revision">${esc(entry.after) || '删除此处原文'}</p>` : '';
  const note = entry.note && !entry.feedback && !after ? `<p>作者留言　${esc(entry.note)}</p>` : '';
  const jump = !single && row
    ? `<button type="button" class="jump" data-action="jump" data-id="${esc(row.id)}">
        <span>${esc(row.title)}</span>${icon('right')}</button>` : '';
  return `<li data-version="${entry.version}">
    <div class="stamp"><span>v${entry.version}</span>${esc(when(entry.time))}</div>
    <strong>${single ? '' : esc(entry.id) + '　'}${esc(entry.event)}</strong>
    ${jump}${note}${after}
    ${entry.comment ? `<p>试改说明　${esc(entry.comment)}</p>` : ''}
    ${entry.feedback ? `<p>退回理由　${esc(entry.feedback)}</p>` : ''}</li>`;
}

async function records(id = '', offset = 0) {
  const params = new URLSearchParams({version: state.version, offset});
  if (id) params.set('id', id);
  const previous = $('#sheet .timeline');
  let page;
  try {
    page = await (await request('history?' + params)).json();
  } catch (error) {
    if (error.status !== 409) throw error;
    return openSheet('审阅记录', `${recordTabs(false)}
      <p>${esc(error.message)}</p>
      <div class="record-bottom">${button('refresh', icon('refresh') + '刷新并查看评审', 'outline')}</div>`, 'records');
  }
  const rows = page.entries.map(entry => eventMarkup(entry, !!id)).join('');
  if (!offset) {
    const description = id
      ? `<p class="subject">${esc(id)}　${esc(current()?.title)}</p>` : recordTabs(false);
    openSheet(id ? '本条记录' : '审阅记录', `${description}
      <div class="record-meta"><span>${icon('save')}${id ? '已保存至电脑' : `${state.items.length} 条意见已保存至电脑`}</span>${page.total} 条变更</div>
      <ol class="timeline"></ol>
      ${!page.total ? '<p class="empty">提交决定或试改后，可以在这里回看。</p>' : ''}
      <div class="record-bottom">${id ? button('records', '查看全部记录', 'link') :
        button('report', icon('file') + '下载评审记录', 'outline')}</div>`, 'records');
  } else if (!sheet.open || previous !== $('#sheet .timeline')) return;
  const list = $('#sheet .timeline');
  list.insertAdjacentHTML('beforeend', rows);
  $('#sheet .more')?.remove();
  const next = offset + page.entries.length;
  if (next < page.total) {
    list.insertAdjacentHTML('afterend', `<button type="button" class="link more" data-action="more-records"
      data-id="${esc(id)}" data-offset="${next}">查看更早的记录 ${icon('down')}</button>`);
  }
}

function tasksMarkup(job) {
  const taskName = kind => kind === 'review' ? '评审' : '试改';
  const live = job.status === 'running' ? `<div class="live-task">${icon('time')}${esc(job.message)}</div>` : '';
  const recent = (job.recent || []).map(entry => {
    const done = entry.status === 'done';
    const text = done ? `新增 ${entry.added} 条${entry.kind === 'review' ? '意见' : '试改'}` +
      (entry.skipped ? `，跳过 ${entry.skipped} 条` : '') +
      (entry.excluded ? `，隔离 ${entry.excluded} 处` : '') : '未导入本次结果';
    return `<li><div class="stamp"><span>v${entry.version}</span>${esc(when(entry.ended))}</div>
      <strong>${taskName(entry.kind)}<span class="result ${done ? '' : 'failed'}">${done ? '已完成' : '未完成'}</span></strong>
      <p>${text} · 共 ${entry.batches} 批</p></li>`;
  }).join('');
  return live + (recent ? `<ol class="timeline jobs">${recent}</ol>` :
    !live ? '<p class="empty">本轮暂无直连任务记录</p>' : '');
}

let taskTimer;
function watchTasks(panel, snapshot = '') {
  clearTimeout(taskTimer);
  taskTimer = setTimeout(async () => {
    if (!sheet.open || !panel.isConnected) return;
    if (document.hidden || busy) return watchTasks(panel);
    const controller = new AbortController();
    const limit = setTimeout(() => controller.abort(), 10000);
    try {
      const job = await (await request('codex', null, controller.signal)).json();
      if (!sheet.open || !panel.isConnected || busy) return;
      const html = tasksMarkup(job);
      if (snapshot !== html) {
        panel.innerHTML = html;
        snapshot = html;
      }
      $('#error').textContent = '';
    } catch (error) {
      if (!sheet.open || !panel.isConnected || busy) return;
      if ([401, 403].includes(error.status)) return showError(error);
      $('#error').textContent = '暂时无法查询任务，正在重试。';
    } finally {
      clearTimeout(limit);
      if (sheet.open && panel.isConnected) watchTasks(panel, snapshot);
    }
  }, 5000);
}

async function tasks() {
  const job = await (await request('codex')).json();
  openSheet('审阅记录', `${recordTabs(true)}
    <p class="history-help">此处显示电脑上最近 20 次直连任务的摘要。每批由 Codex 独立处理，桌面聊天里不会留下可续聊的会话。</p>
    <div id="activities" aria-live="polite">${tasksMarkup(job)}</div>
    <div class="record-bottom">${button('refresh', icon('refresh') + '刷新并查看评审', 'outline')}</div>`, 'records');
  watchTasks($('#activities'), tasksMarkup(job));
}
sheet.addEventListener('close', () => { if (!sheet.open) clearTimeout(taskTimer); });

function edit(type, row) {
  const custom = type === 'custom';
  const explain = type === 'explain';
  const title = custom ? '我的修改要求' : explain ? '不同意的理由' : '退回理由';
  const value = localNotes.get(row.id)?.[type] ?? (type === 'return' ? row.feedback : row.note);
  const hint = custom ? '哪些可以改？哪些内容必须保留？' : explain ? '为什么保留原文？' : '还有哪里需要修改？';
  openSheet(custom ? '附条件试改' : explain ? '补充理由' : '退回重改',
    `<p class="subject">${esc(row.title)}</p>
    <label for="input">${title}${custom ? '' : '（选填）'}</label>
    <textarea id="input" rows="4" maxlength="2000" placeholder="${hint}">${esc(value)}</textarea>
    <div class="sheet-actions">${button('close', '取消', 'outline')}
    ${button('save', custom ? '保存要求' : explain ? '保存理由' : '确认退回', 'primary')}</div>`, type);
  $('#input').focus();
}

function codex(manual = false) {
  if (readOnly()) return;
  if (state.demo) {
    const n = state.items.filter(awaitsAI).length;
    return openSheet('模拟试改', n
      ? `<p>将为 ${n} 条意见生成预设试改，不会调用 AI。请对照自己的要求逐条核对。</p>${nextAction()}`
      : '<p>当前没有等待试改的意见。请先同意至少一条试改，或退回已有试改。</p>', 'demo');
  }
  const canCopy = !state.items.length || state.items.some(awaitsAI);
  if (direct() && !manual && canCopy) {
    const rows = state.items.filter(awaitsAI);
    const review = !state.items.length;
    const task = review ? '评审' : '试改';
    const scope = review
      ? '将把这篇论文的<strong>全文</strong>发送给电脑上的 Codex 进行评审。'
      : `将向电脑上的 Codex 发送 <strong>${rows.length} 条待试改意见</strong>、相关原文和上下文、同段决定，以及你的要求、上次试改和退回理由。`;
    const shown = new Set(queue().map(row => row.id));
    const outside = rows.filter(row => !shown.has(row.id)).length;
    const list = review ? '' : `${outside ? `<p class="outside">全篇共 ${rows.length} 条，其中 ${outside} 条在当前筛选范围外。</p>` : ''}
      <details class="job-list"${outside ? ' open' : ''}>
        <summary>查看本次试改范围</summary><ol>${rows.map(row => `<li>
          <b>${esc(row.id)}　${esc(section(row))}</b>${esc(row.title)}
          ${row.note ? `<p>我的要求　${esc(row.note)}</p>` : ''}
          ${row.feedback ? `<p>退回理由　${esc(row.feedback)}</p>` : ''}</li>`).join('')}</ol></details>`;
    return openSheet(`请 Codex ${task}`, `<p class="subject">${esc(state.name)}</p>
      <p>${scope}内容可能分批处理，会使用电脑上的 Codex 账号额度。</p>${list}
      <p class="job-note">原稿保持不变。${review ? '完成后自动显示评审意见。' : '完成后逐条核对，只有你接受的改动才会导出。'}</p>
      <div class="sheet-actions">${button('close', '取消', 'outline')}
      ${button('run-codex', '确认' + task, 'primary')}</div>
      ${button('manual', '改用复制指令', 'link')}`, 'confirm-codex');
  }
  openSheet('交给 Codex', `<p>${canCopy
    ? '复制这段指令，发给电脑上当前论文工作目录中的 Codex。完成后刷新评审。'
    : esc(state.prompt)}</p>
    ${canCopy ? `<textarea id="prompt" aria-label="Codex 指令" readonly rows="8">${esc(state.prompt)}</textarea>` : ''}
    <div class="sheet-actions">${button('refresh', icon('refresh') + '刷新', 'outline')}
      ${canCopy ? button('copy', icon('copy') + '复制指令', 'primary') : ''}</div>`, 'codex');
}

async function copy() {
  const field = $('#prompt');
  try {
    await navigator.clipboard.writeText(field.value);
  } catch {
    field.focus();
    field.select();
    let copied = false;
    try { copied = document.execCommand('copy'); } catch { /* manual copy */ }
    if (!copied) {
      $('#error').textContent = '浏览器未允许自动复制，请长按选中的文字复制。';
      return;
    }
  }
  sheet.close();
  flash('指令已复制，完成后请刷新');
}

function exportSheet() {
  const n = count('accept');
  openSheet('导出', `<p>仅将你已接受的 <strong>${n}</strong> 条试改写入副本，保留原稿。${state.extras.length ? '计划外改动不导出。' : ''}</p>
    <p class="subject">${n ? esc(state.exportName) : '请先接受至少一条试改。'}</p>
    <div class="sheet-actions">${button('report', icon('file') + '下载评审记录', 'outline')}
    ${button('download', icon('export') + '下载修订稿', 'primary', !n)}</div>`, 'export');
}

async function download(report) {
  const file = await request((report ? 'report' : 'export') + '?version=' + state.version);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(await file.blob());
  link.download = report ? state.name.replace(/\.[^./]+$/, '') + '-review.md' : state.exportName;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  sheet.close();
}

function handle(action, el) {
  const row = current();
  const rows = row && isExtra(row) ? state.extras : queue();
  const decide = (decision, note = '', mode) => act({action: 'decide', id: row.id, decision, note}, mode);
  const verify = (verdict, feedback = '', mode) => act({action: 'verify', id: row.id, verdict, feedback}, mode);
  switch (action) {
    case 'close': return sheet.close();
    case 'refresh': return refresh();
    case 'records': return records();
    case 'item-history': return records(row.id);
    case 'more-records': return records(el.dataset.id, Number(el.dataset.offset));
    case 'tasks': return tasks();
    case 'jump':
      chapter = filter = '';
      return navigate(el.dataset.id);
    case 'queue': return queueSheet();
    case 'open': return navigate(el.dataset.id);
    case 'prev':
    case 'next': return navigate(rows[rows.indexOf(row) + (action === 'next' ? 1 : -1)].id);
    case 'overview': return navigate(null);
    case 'resume':
    case 'all':
    case 'filter':
      filter = el.dataset.key || '';
      chapter = '';
      return navigate(action === 'resume' ? firstTask() : queue()[0]?.id);
    case 'extra': return navigate(unexpected()[0].id);
    case 'extras': return navigate(state.extras[0].id);
    case 'context':
    case 'compare': {
      if (action === 'context') expanded = !expanded;
      else comparison = el.dataset.view;
      $('#reading .excerpt').outerHTML = excerpt(row);
      const focus = action === 'context' ? '[data-action=context]' : `[data-view="${comparison}"]`;
      $(focus)?.focus({preventScroll: true});
      return;
    }
    case 'edit-note': return edit('custom', row);
    case 'custom':
    case 'explain':
    case 'return': return edit(action, row);
    case 'save': {
      const value = $('#input').value.trim();
      if (sheet.dataset.type === 'return') return verify('return', value);
      if (sheet.dataset.type === 'explain') return decide('reject', value, 'stay');
      if (value) return decide('custom', value, ['agree', 'custom'].includes(status(row)) ? 'stay' : 'advance');
      $('#error').textContent = '请写下你的修改要求。';
      $('#input').focus();
      return;
    }
    case 'agree':
    case 'reject':
    case 'later': return decide(action);
    case 'accept':
    case 'keep': return verify(action);
    case 'dismiss': return act({action: 'dismiss', id: row.id});
    case 'undo': return act(undo.data, 'undo');
    case 'reset':
      if (!row.draft) return decide('pending', '', 'stay');
      return openSheet('重新决定', `<p>重新决定将清除这条意见的试改和核对结果。原稿保持不变。</p>
        <div class="sheet-actions">${button('close', '取消', 'outline')}${button('clear', '重新决定', 'primary')}</div>`, 'reset');
    case 'clear': return decide('pending', '', 'stay');
    case 'recheck': return verify('pending', '', 'stay');
    case 'simulate': return act({action: 'simulate'});
    case 'codex': return codex();
    case 'run-codex': return startJob();
    case 'manual': return codex(true);
    case 'copy': return copy();
    case 'export': return exportSheet();
    case 'report':
    case 'download': return download(action === 'report');
  }
}

document.addEventListener('click', event => {
  if (relayView) return;
  const el = event.target.closest('[data-action]');
  if (el && !el.disabled) perform(() => handle(el.dataset.action, el));
});

document.addEventListener('input', event => {
  if (event.target.matches('.find input')) searchQueue(event.target);
  if (event.target.id === 'input') {
    const text = localNotes.get(selected) || {};
    text[sheet.dataset.type] = event.target.value;
    localNotes.set(selected, text);
  }
});

document.addEventListener('change', event => {
  const field = event.target.dataset.pick;
  if (!field || busy) return;
  if (field === 'chapter') chapter = event.target.value;
  else filter = event.target.value;
  const rows = queue();
  selected = rows.find(row => row.id === selected)?.id ?? rows[0]?.id ?? null;
  expanded = false;
  comparison = 'diff';
  render();
  $('#scroll').scrollTop = 0;
  if (sheet.open) queueSheet();
  $(`${sheet.open ? '#sheet' : '#queue'} [data-pick="${field}"]`)?.focus();
});

document.addEventListener('keydown', event => {
  if (relayView || !state || busy || sheet.open || event.altKey || event.ctrlKey || event.metaKey || event.target.matches('select,textarea,input')) return;
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    event.preventDefault();
    $(event.key === 'ArrowLeft' ? '[data-action=prev]' : '[data-action=next]')?.click();
  }
});

small.addEventListener('change', () => {
  if (relayView) return;
  if (sheet.open && sheet.dataset.type === 'queue') sheet.close();
  if (state) $('#queue').innerHTML = small.matches ? '' : queueBody();
});

function resumeConnection() {
  reconnect();
  relayView?.resume();
  schedulePoll(0);
  if (document.hidden) stopSessionCheck();
  else scheduleSessionCheck(0);
}
document.addEventListener('visibilitychange', resumeConnection);
window.addEventListener('pagehide', stopSessionCheck);
window.addEventListener('pageshow', resumeConnection);
window.addEventListener('online', resumeConnection);

document.addEventListener('submit', event => {
  event.preventDefault();
  if (busy) return;
  if (event.target.id === 'pair-form') return perform(pairDevice);
  if (event.target.id !== 'login') return perform(connect);
  const text = $('#token').value.trim();
  token = text.includes('#') ? new URLSearchParams(text.split('#')[1]).get('token') : text;
  if (!token || !/^[A-Za-z0-9_-]+$/.test(token)) return login('请检查链接或令牌是否完整。');
  perform(refresh);
});

token = new URLSearchParams(location.hash.slice(1)).get('token');
if (location.hash) history.replaceState(null, '', location.pathname);
perform(connect);
