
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
  globe: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-5 5-5 15 0 20 5-5 5-15 0-20Z',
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
  pending: ['待决定', 'Pending'], later: ['稍后看', 'Later'], agree: ['已同意', 'Agreed'],
  custom: ['附条件', 'With notes'], reject: ['不同意', 'Rejected'], verify: ['待核对', 'To check'],
  accept: ['已接受', 'Accepted'], return: ['已退回', 'Returned'], keep: ['保留原文', 'Kept original'],
};
const statuses = Object.keys(labels);
const decisionLabel = key => tr(...labels[key]);
const amount = (n, word, plural = word + 's') => `${n} ${n === 1 ? word : plural}`;
const isExtra = row => Object.hasOwn(row, 'dismissed');
const status = row => row.draft ? (row.verdict === 'pending' ? 'verify' : row.verdict) : row.decision;
const awaitsAuthor = row => ['pending', 'verify'].includes(status(row));
const awaitsAI = row => ['agree', 'custom', 'return'].includes(status(row));
const current = () => [...state.items, ...state.extras].find(row => row.id === selected);
const count = key => state.items.filter(row => status(row) === key).length;
const unexpected = () => state.extras.filter(row => !row.dismissed);
// Keep chapter keys stable when switching language. Only the trailing position is generated.
const section = row => row.location?.replace(/ · 第 \d+ [行段]$/, '') || '未标注章节';
const positionText = place => tr(place, place?.replace(/(^| · )第 (\d+) ([行段])$/, (_, prefix, n, unit) =>
  prefix + (unit === '行' ? 'Line ' : 'Paragraph ') + n));
const sectionText = row => !row.location ? tr('未标注章节', 'No section')
  : row.location === section(row) ? positionText(row.location) : section(row);
const queue = () => state.items.filter(row => (!chapter || section(row) === chapter) && (!filter || status(row) === filter));

function localizeShell() {
  document.documentElement.lang = i18n.locale;
  const brand = tr('手机审阅台', 'Review desk');
  document.title = 'InkProof · ' + brand;
  $('.brand span').textContent = brand;
  $('#queue').setAttribute('aria-label', tr('评审队列', 'Review queue'));
  $('#navigation').setAttribute('aria-label', tr('浏览意见', 'Browse reviews'));
  const trigger = $('#language-button');
  trigger.title = tr('语言设置', 'Language settings');
  trigger.setAttribute('aria-label', trigger.title);
  trigger.innerHTML = icon('globe') + '<span>' + tr('语言', 'Language') + '</span>';
  trigger.hidden = false;
}

function showLanguages() {
  const dialog = $('#language-dialog');
  const choices = '<option value="zh-CN" lang="zh-CN">简体中文</option><option value="en" lang="en">English</option>';
  const channel = state?.mode === 'relay';
  const hint = channel
    ? tr('偏好随下一条回复发给原会话，由原会话按偏好答复。已有消息保持原样。',
      'Your next reply will tell the workspace which language to use. Existing messages stay unchanged.')
    : state?.demo
      ? tr('示例使用预设内容。此设置适用于新的真实评审和试改。', 'The demo uses fixed examples. This setting applies to new reviews and revisions.')
      : tr('用于新评审的意见和试改说明。论文正文保留原语言。', 'Applies to new reviews and revision notes. The manuscript keeps its original language.');
  dialog.innerHTML = `
    <div class="sheet-head">
      <h2 id="language-title">${tr('语言设置', 'Language settings')}</h2>
      <button class="bare" id="language-close" aria-label="${tr('关闭', 'Close')}">${icon('close')}</button>
    </div>
    <div class="sheet-body">
      <label for="ui-language">${tr('界面语言', 'Interface language')}</label>
      <div class="pick"><select id="ui-language">
        <option value="auto">${tr('跟随浏览器', 'Use browser language')}</option>
        ${choices}
      </select>${icon('down')}</div>
      ${state ? `<label for="review-language">${tr('评审输出语言', 'Review output language')}</label>
        <div class="pick"><select id="review-language" aria-describedby="language-hint">
          <option value="">${channel ? tr('沿用原会话', 'Workspace default') : tr('默认（简体中文）', 'Default (Simplified Chinese)')}</option>
          <option value="interface">${tr('跟随界面', 'Match interface')}</option>
          ${choices}
        </select>${icon('down')}</div>
        <p id="language-hint" class="subject">${hint}</p>` : ''}
      <div class="sheet-actions">
        <button id="language-cancel" class="outline">${tr('取消', 'Cancel')}</button>
        <button id="language-save" class="primary">${tr('保存', 'Save')}</button>
      </div>
    </div>`;
  $('#ui-language').value = i18n.ui;
  if ($('#review-language')) $('#review-language').value = i18n.output;
  $('#language-close').onclick = $('#language-cancel').onclick = () => dialog.close();
  $('#language-save').onclick = () => {
    const previous = i18n.locale;
    const saved = i18n.save($('#ui-language').value, $('#review-language')?.value ?? i18n.output);
    dialog.close();
    if (previous !== i18n.locale) {
      localizeShell();
      if (relayView) relayView.languageChanged();
      else if (state) {
        const query = $('#queue input')?.value;
        render();
        if (query && $('#queue input')) {
          $('#queue input').value = query;
          searchQueue($('#queue input'));
        }
      } else localizeWelcome();
    }
    flash(saved ? tr('语言设置已保存', 'Language settings saved')
      : tr('浏览器禁用了本地存储，设置仅本页有效', 'Storage unavailable. Your choices apply only to this page.'));
  };
  dialog.showModal();
}

localizeShell();
$('#language-button').onclick = showLanguages;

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
    const message = i18n.serverText(detail.error) || tr(`请求失败（${response.status}）`, `Request failed (${response.status})`);
    throw Object.assign(new Error(message), {status: response.status, serverMessage: detail.error});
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
  $('#language-dialog').close();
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

// Changing the interface while signing in must not repeat a request or clear typed credentials.
function localizeWelcome() {
  if ($('#login')) {
    const value = $('#token').value;
    login();
    $('#token').value = value;
  } else if ($('#pair-form')) {
    const field = $('#device-label');
    labelDraft = field.value === field.placeholder ? undefined : field.value;
    showPairing();
  } else if ($('#pair-help')) scanAgain();
  else if ($('#reconnect')) retryConnection(connectionError(), $('#reconnect').dataset.auto === 'true');
}

function login(error = '') {
  resetWelcome();
  $('#welcome').innerHTML = `<form id="login">
    <h1>${tr('打开评审', 'Open review')}</h1><p>${tr('粘贴电脑上 InkProof 显示的完整链接或访问令牌。', 'Paste the full link or access token shown by InkProof on your computer.')}</p>
    <label for="token">${tr('链接或令牌', 'Link or token')}</label>
    <input id="token" type="password" autocomplete="off" required autofocus>
    <p role="alert" class="error">${esc(error)}</p>
    <button type="submit" class="primary">${tr('连接到电脑', 'Connect')}</button></form>`;
}

function pairCode() {
  return /^\/pair\/([A-Za-z0-9_-]+)\/?$/.exec(location.pathname)?.[1];
}

function showPairing() {
  resetWelcome();
  const device = small.matches || matchMedia('(pointer: coarse)').matches ? tr('我的手机', 'My phone') : tr('我的电脑', 'My computer');
  $('#welcome').innerHTML = `<form id="pair-form" class="pairing">
    <div class="pair-host">${icon('lock')}${esc(location.host)}</div>
    <h1>${tr('配对这台设备', 'Pair this device')}</h1>
    <p>${tr('配对后，InkProof 会记住这个浏览器 <strong>90 天</strong>。请只在自己的设备上配对。',
      'InkProof will remember this browser for <strong>90 days</strong>. Only pair devices you own.')}</p>
    <label for="device-label">${tr('设备名称 <span>（可选）</span>', 'Device name <span>(optional)</span>')}</label>
    <input id="device-label" type="text" maxlength="32" autocomplete="off" value="${esc(labelDraft ?? device)}" placeholder="${device}">
    <p id="pair-error" role="alert" class="error"></p>
    <button id="pair-submit" type="submit" class="primary">${tr('配对并打开', 'Pair and open')}</button>
    <p class="pair-hint">${icon('pin')}<span>${tr('配对后请收藏首页，下次用同一浏览器直接打开。想用系统浏览器？请先用它打开本页再配对。',
      'Bookmark the home page after pairing. To use your default browser, open this page in it before pairing.')}</span></p>
  </form>`;
}

function scanAgain(message = '') {
  resetWelcome();
  labelDraft = undefined;
  history.replaceState(null, '', '/');
  $('#welcome').innerHTML = `<form id="pair-help" class="pairing">
    <h1>${tr('扫码配对', 'Scan to pair')}</h1>
    ${message ? `<p role="alert" class="error">${esc(message)}</p>` : ''}
    <p>${tr('请扫描电脑上新生成的 InkProof 配对码，选择「配对并打开」。', 'Scan a new InkProof code on your computer and select “Pair and open”.')}</p>
    <p class="pair-hint">${icon('pin')}<span>${tr('已经配对过？请在上次配对的浏览器中打开首页。微信和系统浏览器需要分别配对。',
      'Already paired? Open the home page in the same browser. In-app browsers and your default browser pair separately.')}</span></p>
    <button type="submit" class="outline">${tr('重新检查配对', 'Check pairing again')}</button>
  </form>`;
}

function connectionError() {
  return tr('暂时无法连接电脑，请检查网络和 InkProof 服务后重试。', 'Cannot connect. Check your network and the InkProof server, then try again.');
}

function retryConnection(message, auto = true) {
  resetWelcome();
  $('#welcome').innerHTML = `<form id="reconnect" class="pairing" data-auto="${auto}">
    <h1>${tr('连接到电脑', 'Connect to your computer')}</h1><p role="alert">${esc(message)}</p>
    ${auto ? `<p>${tr('恢复连接后会自动打开。', 'InkProof will reopen when the connection returns.')}</p>` : ''}
    <button type="submit" class="primary">${tr('重试连接', 'Try again')}</button></form>`;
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
    if (!result.ok) return scanAgain(i18n.serverText(result.error) || tr('配对码已失效，请重新扫码。', 'The pairing code has expired. Scan a new code.'));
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
  flash(tr('已配对，请收藏当前首页，下次直接打开', 'Paired. Bookmark this page for next time.'));
}

async function connect() {
  clearTimeout(reconnectTimer);
  let session;
  try {
    session = await requestJSON('session');
  } catch (error) {
    // Older HTTP servers know only the original fragment-token flow.
    if (location.protocol === 'http:' && [401, 404].includes(error.status)) session = {pairing: false};
    else return retryConnection(connectionError());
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
  const message = error.status ? error.message : tr('无法连接到电脑，请检查网络和 InkProof 服务。', 'Cannot connect. Check the network and the InkProof server.');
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
  if (!sheet.open) openSheet(tr('未能完成操作', 'Action failed'), '', 'failure');
  $('#error').innerHTML = esc(message) + (error.status === 409
    ? `${$('#input') ? tr('<p>在这里刷新可暂存尚未提交的文字。请重新核对后再提交。</p>', '<p>Refresh here to keep your draft. Check it before submitting again.</p>') : ''}<div>${button('refresh', icon('refresh') + tr('刷新', 'Refresh'), 'outline')}</div>`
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
    flash(state.codex.skipped?.length ? tr('Codex 已完成，请查看跳过原因', 'Codex finished. Check the skipped items.')
      : i18n.serverText(state.codex.message) || tr('Codex 已完成，请逐条核对', 'Codex finished. Check each item.'));
  } else if (!background && previous != null) {
    flash(previous === state.version ? tr('已是最新内容', 'Already up to date') : tr('已更新评审内容', 'Review updated'));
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
  if (expired) return scanAgain(tr('此浏览器的配对已失效，请重新扫码。', 'Pairing expired. Scan a new code.'));
  if (offline) flash(tr('暂时无法连接电脑，恢复网络后会重试', 'Connection lost. Retrying when online.'));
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
    if (unknown && !running()) flash(tr('未检测到新任务，请核对后再试', 'No new task detected. Check before trying again.'));
  } catch (error) {
    if (state !== snapshot || busy) return;
    if (error.status === 401 || error.status === 403) return showError(error);
    if (error.status === 409) {
      // The task has finished, but its source may have changed. Never
      // continue polling or accept decisions against this stale manuscript.
      checkingStart = disconnected = false;
      conflict = true;
      state.codex = {...state.codex, status: 'failed', message: error.serverMessage || error.message};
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
    const job = {version: state.version, kind};
    if (i18n.reviewLanguage) job.reviewLanguage = i18n.reviewLanguage;
    result = await (await request('codex', job, controller.signal)).json();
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
  const task = job.kind === 'review' ? tr('评审', 'review') : tr('试改', 'revision');
  if (!running() && job.status === 'done' && job.skipped?.length) {
    const summary = tr(`Codex 跳过 ${job.skipped.length} 条，查看原因`,
      `Codex skipped ${amount(job.skipped.length, 'item')}. See why`);
    host.innerHTML = `<details class="job-skipped"><summary>${summary}</summary>
      <ul>${job.skipped.map(row => {
        const system = job.kind === 'review' && row.id === '评审';
        const id = system ? tr('评审', 'Review') : row.id;
        const reason = system ? i18n.serverText(row.reason) : row.reason;
        return `<li><strong>${esc(id)}</strong> ${esc(reason)}</li>`;
      }).join('')}</ul></details>`;
    return;
  }
  const failed = job.status === 'failed' && !running();
  let text = '';
  if (running()) {
    text = disconnected
      ? tr('正在重新连接电脑，任务不会重复提交', 'Reconnecting. Your task will only run once.')
      : i18n.serverText(job.message) || tr(`Codex 正在${task}，完成后自动显示结果`,
        `Codex ${task} in progress. Results will appear here.`);
  } else if (failed) {
    text = i18n.serverText(job.message) || tr(`Codex ${task}失败，请检查电脑上的 Codex。`,
      `The ${task} failed. Check Codex on your computer.`);
  }
  const retry = failed && !conflict && (!state.items.length || state.items.some(awaitsAI));
  host.innerHTML = text ? `<div class="job-bar${failed ? ' failed' : ''}"><div class="measure">
    ${failed ? icon('warn') : '<i aria-hidden="true"></i>'}<span>${esc(text)}</span>
    ${retry ? button('codex', tr('重试', 'Retry'), 'link') : ''}</div></div>` : '';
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
    flash(tr('已撤销', 'Undone'));
  } else if (data.action === 'simulate') {
    chapter = filter = '';
    next = state.items.find(item => status(item) === 'verify')?.id ?? firstTask();
    flash(tr('示例试改已生成，请逐条核对', 'Sample edits are ready to check.'));
  } else if (mode === 'stay') {
    if (!queue().some(item => item.id === data.id)) filter = chapter = '';
    next = data.id;
  } else {
    if (data.action === 'decide' && !row.draft) {
      undo = {label: data.decision, data: {action: 'decide', id: row.id, decision: row.decision, note: row.note}};
    }
    if (data.action === 'verify' && previousStatus === 'verify') {
      undo = {label: data.verdict, data: {action: 'verify', id: row.id, verdict: 'pending', feedback: ''}};
    }
    next = data.action === 'dismiss' ? unexpected()[0]?.id ?? null : afterDecision(previousQueue, data.id);
    if (data.action === 'dismiss') flash(tr('计划外改动已排除', 'Unplanned edit excluded.'));
  }
  if (data.id != null) localNotes.delete(data.id);
  navigate(next);
  schedulePoll();
}

function navigation(rows, row) {
  const isIssue = row && !isExtra(row);
  const index = row ? rows.findIndex(entry => entry.id === row.id) : -1;
  const label = !row ? (state.items.length ? tr('本轮进度', 'Progress') : tr('开始评审', 'Start review'))
    : isIssue ? (row.draft ? tr('核对试改', 'Check edit') : tr('评审意见', 'Feedback')) : tr('计划外改动', 'Unplanned edit');
  const steps = row ? `<span class="steps"><b>${index + 1}</b> / ${rows.length}</span>` : '';
  if (!state.items.length) {
    $('#navigation').innerHTML = '';
    return;
  }
  const bars = isIssue && rows.length <= 60 ? rows.map((entry, i) =>
    `<i class="${index === i ? 'now' : !awaitsAuthor(entry) && status(entry) !== 'later' ? 'done' : ''}"></i>`).join('') : '';
  $('#navigation').innerHTML = `<div class="measure nav-row">
    ${button('queue', icon('list') + (filter || chapter ? tr('筛选结果', 'Filtered') : tr('全部意见', 'All items')), 'link mobile')}
    <div class="position"><span class="${row ? 'desktop' : ''}">${label}</span>${steps}</div>
    <div class="arrows">${row
      ? button('prev', icon('left'), 'bare', index <= 0, tr('上一条', 'Previous item')) +
        button('next', icon('right'), 'bare', index >= rows.length - 1, tr('下一条', 'Next item'))
      : button('all', tr('浏览意见', 'Browse') + icon('right'), 'link', !state.items.length)}</div>
    </div>${bars ? `<div class="track" aria-hidden="true">${bars}</div>` : ''}`;
}

function header() {
  $('#masthead').classList.toggle('on-paper', !!state.items.length);
  $('#document').innerHTML = `${icon('file')}<span title="${esc(state.name)}">${esc(state.name)}</span>${state.demo ? tr('<strong>示例</strong>', '<strong>Demo</strong>') : ''}`;
  $('#tools').innerHTML = button('refresh', icon('refresh'), 'bare', false, tr('刷新', 'Refresh')) +
    button('records', icon('history') + tr('<span>记录</span>', '<span>History</span>'), 'bare records', false, tr('审阅记录与任务', 'History and tasks')) +
    (state.demo ? button('codex', icon('play') + tr('<span>模拟试改</span>', '<span>Demo edits</span>'), 'outline', false, tr('模拟试改', 'Try demo edits'))
      : button('codex', icon('terminal') + '<span>Codex</span>', direct() ? 'outline direct' : 'outline', readOnly(), tr('交给 Codex', 'Send to Codex'))) +
    button('export', icon('export') + tr('<span>导出</span>', '<span>Export</span>'), 'primary', conflict, tr('导出', 'Export'));
}

function pick(key, label, options, value) {
  return `<label class="pick"><select aria-label="${label}" data-pick="${key}">
    <option value="">${label}</option>${options.map(([k, name]) =>
    `<option value="${esc(k)}"${k === value ? ' selected' : ''}>${esc(name)}</option>`).join('')}</select>${icon('down')}</label>`;
}

function extraReason(row) {
  if (!row.reason) return tr('计划外改动', 'Unplanned edit');
  const split = row.reason.indexOf(' · ');
  return split < 0 ? i18n.serverText(row.reason)
    : row.reason.slice(0, split + 3) + i18n.serverText(row.reason.slice(split + 3));
}

function queueBody(mobile = false) {
  if (!state.items.length) return '';
  const locations = [...new Map(state.items.map(row => [section(row), sectionText(row)]))];
  const states = statuses.filter(key => count(key)).map(key => [key, decisionLabel(key) + ' (' + count(key) + ')']);
  if (filter && !states.some(([key]) => key === filter)) states.push([filter, decisionLabel(filter) + ' (0)']);
  const rows = queue();
  const line = row => {
    const extra = isExtra(row);
    const key = extra ? (row.dismissed ? 'keep' : 'warn') : status(row);
    const label = extra ? (row.dismissed ? tr('已排除', 'Excluded') : tr('待核对', 'To check')) : decisionLabel(key);
    const title = extra ? extraReason(row) : row.title;
    return `<button class="queue-item" data-action="open" data-id="${esc(row.id)}"
      aria-current="${selected === row.id}">
      <span class="queue-top"><span>${esc(extra ? row.id + ' · ' + row.location : sectionText(row))}</span>
      <span class="status ${key}">${label}</span></span>
      <span class="queue-title">${esc(title)}</span>
      ${extra ? '' : `<span class="queue-foot"><span class="priority ${row.severity}">${importance(row)}</span>${esc(row.id)}</span>`}
      </button>`;
  };
  return `<div class="queue-heading">
    ${mobile ? '' : `<h2>${tr('评审意见', 'Feedback')} <small>${state.items.length}</small></h2>`}
    ${button('overview', icon('stats') + tr('本轮进度', 'Progress'), 'link')}</div>
    ${mobile ? `<div class="file-name">${esc(state.name)}</div>` : ''}
    <label class="find">${icon('search')}<input type="search" placeholder="${tr('查找意见、原文或批注', 'Search feedback, text or notes')}" aria-label="${tr('查找意见、原文或批注', 'Search feedback, text or notes')}"></label>
    <div class="filters">${pick('chapter', tr('全部章节', 'All sections'), locations, chapter)}${pick('status', tr('全部状态', 'All statuses'), states, filter)}</div>
    <div class="no-match" hidden>${tr('未找到相关意见', 'No matching feedback')}</div>
    <div class="queue-scroll">
      ${rows.map(line).join('') || `<div class="empty">${tr('没有符合条件的意见', 'No items match the filters')}${button('all', tr('清除筛选', 'Clear filters'), 'link')}</div>`}
      ${state.extras.length ? `<h3 class="extra-head">${icon('warn')}${tr('计划外改动', 'Unplanned edits')} <small>${state.extras.length}</small></h3>${state.extras.map(line).join('')}` : ''}
    </div>`;
}


function searchQueue(input) {
  const container = input.closest('.sheet-body, #queue');
  const q = input.value.trim().toLowerCase();
  const byId = new Map([...state.items, ...state.extras].map(row => [row.id, row]));
  let count = 0, extras = 0;
  for (const el of container.querySelectorAll('.queue-item')) {
    const row = byId.get(el.dataset.id);
    const values = [row.id, row.title, row.location, positionText(row.location), row.before, row.reason, row.suggestion,
      isExtra(row) ? extraReason(row) : null, row.note, row.feedback, row.draft?.after, row.draft?.comment, row.after];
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
    icon('warn') + tr(`计划外改动 ${n} 处<span>不会导出</span>`,
      `${amount(n, 'unplanned edit')}<span>Excluded</span>`) + icon('right'), 'notice') : '';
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
  const compare = draft ? `<div class="switch" aria-label="${tr('显示方式', 'Comparison view')}" role="group">
    ${[['diff', tr('显示增删', 'Changes')], ['before', tr('原文', 'Original')], ['after', tr('改后', 'Revised')]].map(([value, name]) =>
    `<button type="button" data-action="compare" data-view="${value}" aria-pressed="${comparison === value}">${name}</button>`).join('')}</div>`
    : `<h2>${icon('book')}${tr('论文原文', 'Original text')}</h2>`;
  const toggle = hasContext ? button('context', (expanded ? tr('收起上下文', 'Less context') : tr('展开上下文', 'More context')) + icon(expanded ? 'up' : 'down'), 'link') : '';
  let content = `<mark>${esc(row.before)}</mark>`;
  if (draft) {
    if (comparison === 'before') content = esc(row.before);
    if (comparison === 'after') content = esc(draft.after) || tr('<em>该处已删除</em>', '<em>Text deleted</em>');
    if (comparison === 'diff') {
      content = draft.diff.map(([tag, text]) => tag === 'delete' ? `<del>${esc(text)}</del>` :
        tag === 'insert' ? `<ins>${esc(text)}</ins>` : esc(text)).join('');
    }
  }
  const changeSize = tag => draft.diff.reduce((n, [op, text]) => op === tag ? n + Array.from(text).length : n, 0);
  const removed = draft && changeSize('delete');
  const added = draft && changeSize('insert');
  const summary = draft && comparison === 'diff' ? `<div class="legend">
    ${removed ? `<span class="removed">${tr(`删除 ${removed} 字`, `${amount(removed, 'character')} deleted`)}</span>` : ''}
    ${added ? `<span class="added">${tr(`新增 ${added} 字`, `${amount(added, 'character')} added`)}</span>` : ''}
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
  return ({critical: tr('关键', 'Critical'), major: tr('重要', 'Major'), minor: tr('一般', 'Minor')})[row.severity] || tr('一般', 'Minor');
}

function issue(row) {
  const s = status(row);
  const reasoning = note(tr('评审理由', 'Rationale'), row.reason, 'message') + note(tr('修改建议', 'Suggestion'), row.suggestion, 'note');
  const details = row.draft
    ? note(row.note ? tr('我的要求', 'My instructions') : tr('已同意的建议', 'Agreed suggestion'), row.note || row.suggestion, 'pin', 'mine') + excerpt(row) +
      note(tr('试改说明', 'Revision notes'), row.draft.comment, 'message') +
      note(tr('退回理由', 'Reason for return'), row.feedback, 'undo') +
      `<details><summary>${tr('原评审意见', 'Original feedback')}</summary>${reasoning}${readOnly() ? '' : button('reset', tr('重新决定是否试改', 'Reconsider this edit'), 'link')}</details>`
    : excerpt(row) + reasoning + note(s === 'reject' ? tr('不同意的理由', 'Reason for rejection') : tr('我的要求', 'My instructions'), row.note, 'pin', 'mine');
  return `<div class="meta"><span class="place">${icon('pin')}${esc(positionText(row.location))}</span>
    <span class="status ${s}">${decisionLabel(s)}</span></div>
    <h1 tabindex="-1">${esc(row.title)}</h1>
    <div class="identifier"><span class="level ${row.severity}"><i></i>${importance(row)}</span>${esc(row.id)}
      ${button('item-history', icon('history') + tr('本条记录', 'Item history'), 'link')}</div>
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
      <span class="status ${row.dismissed ? 'keep' : 'warn'}">${row.dismissed ? tr('已排除', 'Excluded') : tr('待核对', 'To check')}</span></div>
    <h1 tabindex="-1">${tr('计划外改动', 'Unplanned edit')}</h1><p>${esc(extraReason(row))}</p>
    <section class="excerpt"><h2>${tr('论文原文', 'Original text')}</h2><blockquote>${highlight(before, 'del') || tr('<em>空</em>', '<em>Empty</em>')}</blockquote>
    <h2>${tr('提议改为', 'Proposed edit')}</h2><blockquote>${highlight(after, 'ins') || tr('<em>删除这段文字</em>', '<em>Delete this text</em>')}</blockquote></section>
    <p>${tr('这处改动不在你同意的试改范围内，已从修订稿中排除。', 'This edit was outside the scope you approved. It is excluded from the revision.')}</p>`;
}

function nextAction() {
  if (readOnly()) return '';
  if (direct()) return button('codex', icon('terminal') + tr('请 Codex 试改', 'Ask Codex to revise'), 'primary');
  return state.demo
    ? button('simulate', icon('play') + tr('模拟生成试改', 'Try demo edits'), 'primary')
    : button('codex', icon('terminal') + tr('复制给 Codex 的指令', 'Copy Codex prompt'), 'primary');
}

function startReview() {
  const auto = direct(), waiting = running();
  const noResults = auto && !waiting && state.codex.status === 'done';
  const title = waiting ? tr('正在评审论文', 'Review in progress') : noResults ? tr('本次没有可定位的意见', 'No feedback matched the text') : tr('准备评审', 'Ready to review');
  const description = waiting ? tr('可以暂时离开此页。请保持电脑开机，评审完成后回来查看。', 'You can leave this page. Keep your computer on and come back when the review is ready.')
    : noResults ? tr('请检查原稿及跳过原因。可以重新发起评审，也可以导入其他评审意见。', 'Check the manuscript and any reasons for skipped items. Retry or import other feedback.')
    : auto ? tr('确认后，电脑上的 Codex 会阅读全文。你可以逐条提出要求，再核对每一处修改。', 'Once you confirm, Codex on your computer will read the full text. Give instructions for each item, then check each edit.')
    : tr('在电脑上把评审指令交给你的助手。导入结果后，刷新这里就能逐条审阅。', 'Give your assistant the review prompt on your computer. Import the results, then refresh to review each item.');
  const actions = waiting ? button('tasks', icon('time') + tr('查看任务进度', 'View task progress'), 'outline')
    : button('codex', icon(auto ? 'play' : 'terminal') + (auto ? tr('请 Codex 评审', 'Ask Codex to review') : tr('获取评审指令', 'Get review prompt')), 'primary') +
      (auto ? '' : button('refresh', icon('refresh') + tr('刷新', 'Refresh'), 'outline'));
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
      <div><div class="doc-type">${esc(state.name.split('.').pop().toUpperCase())} ${tr('文稿', 'manuscript')}</div>
        <strong>${esc(state.name)}</strong></div>
    </div>
    <h1 tabindex="-1">${title}</h1><p>${description}</p>
    <div class="summary-actions">${actions}</div>
    <div class="pathway">
      <div>${icon('message')}<span><b>${tr('看评审', 'Review')}</b>${tr('对照原文', 'Read text')}</span></div>${icon('right')}
      <div>${icon('note')}<span><b>${tr('提要求', 'Instruct')}</b>${tr('划定范围', 'Set limits')}</span></div>${icon('right')}
      <div>${icon('check')}<span><b>${tr('核对试改', 'Verify')}</b>${tr('逐条验收', 'Check edits')}</span></div>
    </div>
    <p class="safety">${icon('lock')}${tr('原稿保持不变。只将你接受的修改写入副本。', 'Only accepted edits go into the copy. The original stays unchanged.')}</p>
  </div>`;
}

function overview() {
  if (conflict) return tr('<h1 tabindex="-1">本轮已暂停</h1><p>当前显示上次读取的内容。请核对电脑上的原稿后再继续。</p>', '<h1 tabindex="-1">Review paused</h1><p>You are viewing a previous version. Check the original on your computer before continuing.</p>');
  if (!state.items.length) return startReview();
  const drafts = state.items.filter(awaitsAI).length;
  const todo = state.items.filter(awaitsAuthor).length;
  const kept = count('accept');
  const stats = statuses.filter(count).map(key =>
    `<button type="button" data-action="filter" data-key="${key}"><span class="status ${key}">${decisionLabel(key)}</span>
      <b>${count(key)}</b>${icon('right')}</button>`).join('');
  const heading = todo || running() ? tr('本轮进度', 'Progress') : drafts ? tr('可以试改了', 'Ready to revise') : kept ? tr('已核对试改', 'Edits reviewed') : tr('本轮进度', 'Progress');
  let description = todo ? tr(`还有 ${todo} 条意见等你处理。`, `${amount(todo, 'item')} left to review.`)
    : kept ? tr(`已接受 ${kept} 条试改。导出时只合并这些改动，原稿保持不变。`,
      `${amount(kept, 'edit')} accepted. Only accepted edits go into the copy. The original stays unchanged.`)
    : tr('尚无已接受的试改。你可以重新决定，或导出本轮评审记录。', 'No edits accepted yet. You can change your decisions or download the review report.');
  if (drafts) {
    description = tr((todo ? `还有 ${todo} 条等你处理，` : '') + `${drafts} 条意见等待试改。`,
      (todo ? `${amount(todo, 'item')} left to review. ` : '') + `${amount(drafts, 'item')} ready to revise.`);
    if (running()) description += tr('等待时可以浏览意见，任务结束后再更改决定。', ' You can browse the feedback now and change decisions once the task finishes.');
    else if (state.demo) description += tr('演示使用预设改文，请对照你的要求核对。', ' Check the preset demo edits against your instructions.');
    else if (direct()) description += tr('确认后由电脑上的 Codex 试改，改完自动进入核对。', ' Once you confirm, Codex on your computer will propose edits for you to check.');
    else description += tr('把指令交给 Codex，完成后刷新这里。', ' Give the prompt to Codex, then refresh when it finishes.');
  }
  return `<h1 tabindex="-1">${heading}</h1><p>${description}</p>
    <div class="summary-actions">${todo && !running() ? button('resume', tr('继续处理', 'Continue') + icon('right'), 'primary') : ''}
    ${drafts ? nextAction() : ''}
    ${kept && !drafts ? button('export', icon('export') + tr('导出修订稿', 'Export revision'), 'primary') : ''}</div>
    <h2>${tr('全部意见', 'All items')} <small>${state.items.length}</small></h2><div class="stats">${stats}</div>
    ${state.extras.length ? button('extras', icon('warn') + tr(`计划外改动 ${state.extras.length} 处`, amount(state.extras.length, 'unplanned edit')) + icon('right'), 'link') : ''}
    ${state.demo && !drafts && count('return') === 0 && !kept && !todo ? tr('<p class="hint">如需体验示例试改，请至少同意一条意见。</p>', '<p class="hint">Allow at least one edit to try the demo.</p>') : ''}`;
}

function controls(row) {
  let actions = '', layout = '';
  const overviewButton = button('overview', icon('stats') + tr('本轮进度', 'Progress'), 'outline');
  if (readOnly()) {
    actions = row ? overviewButton : '';
  } else if (row && isExtra(row)) {
    actions = !row.dismissed ? button('dismiss', icon('tick') + tr('确认排除', 'Exclude edit'), 'primary') : overviewButton;
  } else if (row) {
    const s = status(row);
    if (['pending', 'later'].includes(s)) {
      layout = 'decision';
      actions = button('agree', icon('tick') + tr('同意试改', 'Allow edit'), 'primary') +
        button('custom', icon('note') + tr('附条件试改', 'Add conditions'), 'secondary') +
        button('reject', icon('close') + tr('不同意', 'Reject'), 'outline') +
        (s === 'pending' ? button('later', icon('time') + tr('稍后看', 'Later'), 'outline') : button('reset', tr('恢复待决定', 'Set pending'), 'outline'));
    } else if (s === 'verify') {
      layout = 'verification';
      actions = button('accept', icon('check') + tr('接受试改', 'Accept'), 'primary') +
        button('return', icon('undo') + tr('退回重改', 'Return'), 'secondary') + button('keep', tr('保留原文', 'Keep original'), 'outline');
    } else {
      const next = s === 'reject' ? button('explain', icon('note') + (row.note ? tr('修改理由', 'Edit reason') : tr('补充理由', 'Add reason')), 'secondary') : overviewButton;
      if (!row.draft && awaitsAI(row)) layout = 'with-edit';
      actions = (awaitsAI(row) ? nextAction() : next) +
        (!row.draft && awaitsAI(row) ? button('edit-note', icon('note') + (row.note ? tr('编辑要求', 'Edit notes') : tr('补充要求', 'Add notes')), 'secondary') : '') +
        (row.draft ? button('recheck', tr('重新核对', 'Recheck'), 'outline') : button('reset', tr('重新决定', 'Reconsider'), 'outline'));
    }
  }
  const previous = undo && !readOnly()
    ? `<div class="undo"><span title="${esc(undo.data.id)}">${esc(undo.data.id)}</span>${decisionLabel(undo.label)}${button('undo', icon('undo') + tr('撤销', 'Undo'), 'link')}</div>`
    : `<span class="safe">${icon('save')}${conflict ? tr('已暂停', 'Paused') : tr('已存至电脑', 'Saved')}</span>`;
  const shortcuts = ['pending', 'verify', 'accept'].map(key =>
    `<button type="button" data-action="filter" data-key="${key}" class="shortcut ${key}"
       ${count(key) ? '' : 'disabled'}>${decisionLabel(key)} <b>${count(key)}</b></button>`).join('');
  if (!state.items.length) return '';
  return `<div class="measure"><div class="audit">${previous}
    <div class="progress">${shortcuts}${button('overview', icon('stats'), 'bare', false, tr('查看本轮进度', 'View progress'))}</div></div>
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
    ${button('close', icon('close'), 'bare', false, tr('关闭', 'Close'))}</div>
    <div class="sheet-body">${body}</div><div id="error" class="error" role="alert"></div>`;
  if (!sheet.open) sheet.showModal();
  sheet.scrollTop = 0;
}

function queueSheet() {
  openSheet(tr('评审意见', 'Feedback'), queueBody(true), 'queue');
  $('#sheet [aria-current="true"]')?.scrollIntoView({block: 'nearest'});
}

const when = value => {
  if (!value || !Number.isFinite(Date.parse(value))) return '';
  return new Date(value).toLocaleString(i18n.locale, {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  });
};

function recordTabs(tasks) {
  return `<div class="record-tabs" role="group" aria-label="${tr('记录类型', 'History type')}">
    <button type="button" data-action="records" aria-pressed="${!tasks}">${tr('变更记录', 'Changes')}</button>
    <button type="button" data-action="tasks" aria-pressed="${tasks}">${tr('Codex 任务', 'Codex tasks')}</button>
  </div>`;
}

function eventMarkup(entry, single) {
  const row = state.items.find(r => r.id === entry.id);
  const after = entry.after != null ? `<p class="revision">${esc(entry.after) || tr('删除此处原文', 'Delete original text')}</p>` : '';
  const note = entry.note && !entry.feedback && !after ? `<p>${tr('作者留言　', 'Author note · ')}${esc(entry.note)}</p>` : '';
  const jump = !single && row
    ? `<button type="button" class="jump" data-action="jump" data-id="${esc(row.id)}">
        <span>${esc(row.title)}</span>${icon('right')}</button>` : '';
  return `<li data-version="${entry.version}">
    <div class="stamp"><span>v${entry.version}</span>${esc(when(entry.time))}</div>
    <strong>${single ? '' : esc(entry.id) + '　'}${esc(i18n.serverText(entry.event))}</strong>
    ${jump}${note}${after}
    ${entry.comment ? `<p>${tr('试改说明　', 'Revision notes · ')}${esc(entry.comment)}</p>` : ''}
    ${entry.feedback ? `<p>${tr('退回理由　', 'Reason for return · ')}${esc(entry.feedback)}</p>` : ''}</li>`;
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
    return openSheet(tr('审阅记录', 'Review history'), `${recordTabs(false)}
      <p>${esc(error.message)}</p>
      <div class="record-bottom">${button('refresh', icon('refresh') + tr('刷新并查看评审', 'Refresh review'), 'outline')}</div>`, 'records');
  }
  const rows = page.entries.map(entry => eventMarkup(entry, !!id)).join('');
  if (!offset) {
    const description = id
      ? `<p class="subject">${esc(id)}　${esc(current()?.title)}</p>` : recordTabs(false);
    openSheet(id ? tr('本条记录', 'Item history') : tr('审阅记录', 'Review history'), `${description}
      <div class="record-meta"><span>${icon('save')}${id ? tr('已保存至电脑', 'Saved to computer')
        : tr(`${state.items.length} 条意见已保存至电脑`, `${amount(state.items.length, 'item')} saved to computer`)}</span>
      ${tr(`${page.total} 条变更`, amount(page.total, 'change'))}</div>
      <ol class="timeline"></ol>
      ${!page.total ? tr('<p class="empty">提交决定或试改后，可以在这里回看。</p>', '<p class="empty">Decisions and proposed edits will appear here.</p>') : ''}
      <div class="record-bottom">${id ? button('records', tr('查看全部记录', 'View all history'), 'link') :
        button('report', icon('file') + tr('下载评审记录', 'Download report'), 'outline')}</div>`, 'records');
  } else if (!sheet.open || previous !== $('#sheet .timeline')) return;
  const list = $('#sheet .timeline');
  list.insertAdjacentHTML('beforeend', rows);
  $('#sheet .more')?.remove();
  const next = offset + page.entries.length;
  if (next < page.total) {
    list.insertAdjacentHTML('afterend', `<button type="button" class="link more" data-action="more-records"
      data-id="${esc(id)}" data-offset="${next}">${tr('查看更早的记录', 'Show earlier changes')} ${icon('down')}</button>`);
  }
}

function languageName(language) {
  return language === 'en' ? tr('英文', 'English') : tr('简体中文', 'Simplified Chinese');
}

function tasksMarkup(job) {
  const taskName = kind => kind === 'review' ? tr('评审', 'Review') : tr('试改', 'Revision');
  const language = task => task.reviewLanguage ? ' · ' + languageName(task.reviewLanguage) : '';
  const live = job.status === 'running'
    ? `<div class="live-task">${icon('time')}${esc(i18n.serverText(job.message))}${language(job)}</div>` : '';
  const recent = (job.recent || []).map(entry => {
    const done = entry.status === 'done';
    const text = done ? tr(
      `新增 ${entry.added} 条${entry.kind === 'review' ? '意见' : '试改'}`
        + (entry.skipped ? `，跳过 ${entry.skipped} 条` : '')
        + (entry.excluded ? `，隔离 ${entry.excluded} 处` : ''),
      `${amount(entry.added, entry.kind === 'review' ? 'item' : 'edit')} added`
        + (entry.skipped ? `, ${entry.skipped} skipped` : '')
        + (entry.excluded ? `, ${entry.excluded} excluded` : '')
    ) : tr('未导入本次结果', 'Results were not imported');
    return `<li><div class="stamp"><span>v${entry.version}</span>${esc(when(entry.ended))}</div>
      <strong>${taskName(entry.kind)}<span class="result ${done ? '' : 'failed'}">${done ? tr('已完成', 'Done') : tr('未完成', 'Failed')}</span></strong>
      <p>${text} · ${tr(`共 ${entry.batches} 批`, amount(entry.batches, 'batch', 'batches'))}${language(entry)}</p></li>`;
  }).join('');
  return live + (recent ? `<ol class="timeline jobs">${recent}</ol>` :
    !live ? tr('<p class="empty">本轮暂无直连任务记录</p>', '<p class="empty">No direct tasks in this round yet.</p>') : '');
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
      $('#error').textContent = tr('暂时无法查询任务，正在重试。', 'Task status is unavailable. Retrying…');
    } finally {
      clearTimeout(limit);
      if (sheet.open && panel.isConnected) watchTasks(panel, snapshot);
    }
  }, 5000);
}

async function tasks() {
  const job = await (await request('codex')).json();
  openSheet(tr('审阅记录', 'Review history'), `${recordTabs(true)}
    <p class="history-help">${tr('此处显示电脑上最近 20 次直连任务的摘要。每批由 Codex 独立处理，桌面聊天里不会留下可续聊的会话。', 'The last 20 direct tasks on this computer appear here. Codex processes each batch separately. You cannot resume these tasks in desktop chat.')}</p>
    <div id="activities" aria-live="polite">${tasksMarkup(job)}</div>
    <div class="record-bottom">${button('refresh', icon('refresh') + tr('刷新并查看评审', 'Refresh review'), 'outline')}</div>`, 'records');
  watchTasks($('#activities'), tasksMarkup(job));
}
sheet.addEventListener('close', () => { if (!sheet.open) clearTimeout(taskTimer); });

function edit(type, row) {
  const custom = type === 'custom';
  const explain = type === 'explain';
  const title = custom ? tr('我的修改要求', 'My instructions') : explain ? tr('不同意的理由', 'Reason for rejection') : tr('退回理由', 'Reason for return');
  const value = localNotes.get(row.id)?.[type] ?? (type === 'return' ? row.feedback : row.note);
  const hint = custom ? tr('哪些可以改？哪些内容必须保留？', 'What can change? What needs to stay?') : explain ? tr('为什么保留原文？', 'Why keep the original?') : tr('还有哪里需要修改？', 'What still needs work?');
  openSheet(custom ? tr('附条件试改', 'Add conditions') : explain ? tr('补充理由', 'Add reason') : tr('退回重改', 'Return'),
    `<p class="subject">${esc(row.title)}</p>
    <label for="input">${title}${custom ? '' : tr('（选填）', ' (optional)')}</label>
    <textarea id="input" rows="4" maxlength="2000" placeholder="${hint}">${esc(value)}</textarea>
    <div class="sheet-actions">${button('close', tr('取消', 'Cancel'), 'outline')}
    ${button('save', custom ? tr('保存要求', 'Save notes') : explain ? tr('保存理由', 'Save reason') : tr('确认退回', 'Return edit'), 'primary')}</div>`, type);
  $('#input').focus();
}

function codex(manual = false) {
  if (readOnly()) return;
  if (state.demo) {
    const n = state.items.filter(awaitsAI).length;
    return openSheet(tr('模拟试改', 'Try demo edits'), n
      ? `<p>${tr(`将为 ${n} 条意见生成预设试改，不会调用 AI。请对照自己的要求逐条核对。`,
        `The demo uses preset edits for ${amount(n, 'item')} without calling AI. Check each edit against your instructions.`)}</p>${nextAction()}`
      : tr('<p>当前没有等待试改的意见。请先同意至少一条试改，或退回已有试改。</p>', '<p>Nothing to revise yet. Allow an edit or return a proposed edit first.</p>'), 'demo');
  }
  const canCopy = !state.items.length || state.items.some(awaitsAI);
  if (direct() && !manual && canCopy) {
    const rows = state.items.filter(awaitsAI);
    const review = !state.items.length;
    const scope = review
      ? tr('将把这篇论文的<strong>全文</strong>发送给电脑上的 Codex 进行评审。',
        'Codex on your computer will receive the <strong>full manuscript</strong> for review.')
      : tr(`将向电脑上的 Codex 发送 <strong>${rows.length} 条待试改意见</strong>、相关原文和上下文、同段决定，以及你的要求、上次试改和退回理由。`,
        `Codex on your computer will receive <strong>${amount(rows.length, 'item')} to revise</strong>, the relevant text and context, decisions in the same paragraph, your instructions, previous edits and reasons for return.`);
    const shown = new Set(queue().map(row => row.id));
    const outside = rows.filter(row => !shown.has(row.id)).length;
    const warning = tr(`全篇共 ${rows.length} 条，其中 ${outside} 条在当前筛选范围外。`,
      `Your current filters hide ${outside} of the ${rows.length} items.`);
    const list = review ? '' : `${outside ? `<p class="outside">${warning}</p>` : ''}
      <details class="job-list"${outside ? ' open' : ''}>
        <summary>${tr('查看本次试改范围', 'View items to revise')}</summary><ol>${rows.map(row => `<li>
          <b>${esc(row.id)}　${esc(sectionText(row))}</b>${esc(row.title)}
          ${row.note ? `<p>${tr('我的要求　', 'My instructions · ')}${esc(row.note)}</p>` : ''}
          ${row.feedback ? `<p>${tr('退回理由　', 'Reason for return · ')}${esc(row.feedback)}</p>` : ''}</li>`).join('')}</ol></details>`;
    const title = review ? tr('请 Codex 评审', 'Ask Codex to review') : tr('请 Codex 试改', 'Ask Codex to revise');
    const confirm = review ? tr('确认评审', 'Confirm review') : tr('确认试改', 'Confirm revision');
    return openSheet(title, `<p class="subject">${esc(state.name)}</p>
      <p>${scope}${tr('内容可能分批处理，会使用电脑上的 Codex 账号额度。', ' Codex may process the material in batches and use your account quota.')}</p>${list}
      <p>${tr('评审输出语言', 'Review language')} · ${languageName(i18n.reviewLanguage)}</p>
      <p class="job-note">${tr('原稿保持不变。', 'The original stays unchanged. ')}${review
        ? tr('完成后自动显示评审意见。', 'Feedback will appear here automatically.')
        : tr('完成后逐条核对，只有你接受的改动才会导出。', 'Check each edit when ready. Only accepted edits will be exported.')}</p>
      <div class="sheet-actions">${button('close', tr('取消', 'Cancel'), 'outline')}
      ${button('run-codex', confirm, 'primary')}</div>
      ${button('manual', tr('改用复制指令', 'Copy prompt instead'), 'link')}`, 'confirm-codex');
  }
  const prompt = tr(state.prompt, state.promptEn || state.prompt);
  const language = languageName(i18n.reviewLanguage);
  const instruction = tr(`评语和说明使用${language}，论文文字保留原语言。`,
    `Write feedback and explanations in ${language}. Keep the manuscript in its original language.`);
  openSheet(tr('交给 Codex', 'Send to Codex'), `<p>${canCopy
    ? tr('复制这段指令，发给电脑上当前论文工作目录中的 Codex。完成后刷新评审。', 'Copy this prompt to Codex in the manuscript workspace on your computer. Refresh when the task finishes.')
    : esc(prompt)}</p>
    ${canCopy ? `<textarea id="prompt" aria-label="${tr('Codex 指令', 'Codex prompt')}" readonly rows="8">${esc(prompt + '\n' + instruction)}</textarea>` : ''}
    <div class="sheet-actions">${button('refresh', icon('refresh') + tr('刷新', 'Refresh'), 'outline')}
      ${canCopy ? button('copy', icon('copy') + tr('复制指令', 'Copy prompt'), 'primary') : ''}</div>`, 'codex');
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
      $('#error').textContent = tr('浏览器未允许自动复制，请长按选中的文字复制。', 'Clipboard access is blocked. Press and hold the selected text to copy it.');
      return;
    }
  }
  sheet.close();
  flash(tr('指令已复制，完成后请刷新', 'Prompt copied. Refresh when the task finishes.'));
}

function exportSheet() {
  const n = count('accept');
  openSheet(tr('导出', 'Export'), `<p>${tr(`仅将你已接受的 <strong>${n}</strong> 条试改写入副本，保留原稿。`,
    `The copy will include only the <strong>${n}</strong> accepted ${n === 1 ? 'edit' : 'edits'}. The original stays unchanged.`)}${state.extras.length ? tr('计划外改动不导出。', ' Unplanned edits are excluded.') : ''}</p>
    <p class="subject">${n ? esc(state.exportName) : tr('请先接受至少一条试改。', 'Accept at least one edit first.')}</p>
    <div class="sheet-actions">${button('report', icon('file') + tr('下载评审记录', 'Download report'), 'outline')}
    ${button('download', icon('export') + tr('下载修订稿', 'Download revision'), 'primary', !n)}</div>`, 'export');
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
      $('#error').textContent = tr('请写下你的修改要求。', 'Enter your instructions.');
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
      return openSheet(tr('重新决定', 'Reconsider'), `<p>${tr('重新决定将清除这条意见的试改和核对结果。原稿保持不变。', 'Reconsidering clears the proposed edit and your verdict for this item. The original stays unchanged.')}</p>
        <div class="sheet-actions">${button('close', tr('取消', 'Cancel'), 'outline')}${button('clear', tr('重新决定', 'Reconsider'), 'primary')}</div>`, 'reset');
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
  if (relayView || !state || busy || $('dialog[open]') || event.altKey || event.ctrlKey || event.metaKey || event.target.matches('select,textarea,input')) return;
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
  if (!token || !/^[A-Za-z0-9_-]+$/.test(token)) return login(tr('请检查链接或令牌是否完整。', 'Check that you entered the full link or token.'));
  perform(refresh);
});

token = new URLSearchParams(location.hash.slice(1)).get('token');
if (location.hash) history.replaceState(null, '', location.pathname);
perform(connect);
