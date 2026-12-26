'use strict';

// A reload may discover revoked pairing before any view has mounted. Remember
// just this tab's last round so clearing it leaves unrelated drafts alone.
const activeRelayKey = 'inkproof.activeRelay';
function forgetActiveRelay(draftKey) {
  try {
    const active = sessionStorage.getItem(activeRelayKey);
    const key = draftKey || active;
    if (key?.startsWith('inkproof.relay.')) sessionStorage.removeItem(key);
    if (active === key) sessionStorage.removeItem(activeRelayKey);
  } catch { /* Storage unavailable. */ }
}

// Desktop operations are explicit and never enter the draft or retry queues.
function mountDesktopControls(root, el, round, {requestJSON, icon, onAuthError}) {
  el('refresh').insertAdjacentHTML('afterend', `
    <button id="relay-desktop" class="bare" aria-haspopup="dialog" title="模型与推理强度">模型</button>`);
  root.insertAdjacentHTML('beforeend', `
    <dialog id="relay-settings" aria-labelledby="relay-settings-title">
      <div class="sheet-head">
        <h2 id="relay-settings-title">Codex 模型与推理强度</h2>
        <button id="relay-settings-close" class="bare" aria-label="关闭设置">${icon('close')}</button>
      </div>
      <div class="sheet-body">
        <p class="subject">请让电脑保持显示绑定的原会话。读取和切换时会短暂打开桌面菜单，权限提示需在电脑上处理。</p>
        <div class="r-row r-settings-read">
          <p id="relay-settings-status" role="status" aria-atomic="true"></p>
          <button id="relay-inspect" class="outline">${icon('refresh')}读取设置</button>
        </div>
        <div id="relay-options" hidden>
          <label for="relay-model">模型</label>
          <div class="r-row">
            <div class="pick"><select id="relay-model"></select>${icon('down')}</div>
            <button id="relay-apply-model" class="primary" disabled>切换模型</button>
          </div>
          <label for="relay-level">推理强度</label>
          <div class="r-row">
            <div class="pick"><select id="relay-level"></select>${icon('down')}</div>
            <button id="relay-apply-effort" class="primary" disabled>调整强度</button>
          </div>
          <p class="subject">只更改原会话的桌面设置。模型和强度会影响额度消耗，正在进行的推理可能沿用原设置。</p>
        </div>
      </div>
    </dialog>`);
  const dialog = el('settings'), status = el('settings-status'), inspect = el('inspect');
  const model = el('model'), level = el('level'), options = el('options');
  const setModel = el('apply-model'), setEffort = el('apply-effort');
  let current, pending;

  function sync() {
    inspect.disabled = !!pending;
    options.hidden = !current;
    model.disabled = level.disabled = !!pending;
    setModel.disabled = !!pending || !current || model.value === current.model;
    setEffort.disabled = !!pending || !current || Number(level.value) === current.level;
  }

  async function submit(action, change = {}) {
    if (pending || !dialog.open) return;
    pending = new AbortController();
    status.classList.remove('error');
    status.textContent = action === 'inspect' ? '正在读取电脑设置…' : '正在切换并核对，请稍候…';
    sync();
    try {
      const payload = {round, action, ...change};
      if (action !== 'inspect') payload.revision = current.revision;
      const result = await requestJSON('desktop', payload, pending);
      if (!dialog.isConnected) return;
      model.replaceChildren(...result.models.map(name => new Option(name, name)));
      model.value = result.model;
      level.replaceChildren(...Array.from({length: result.levels}, (_, i) => {
        const suffix = i + 1 === result.level ? ' · ' + result.effort : '';
        return new Option(`第 ${i + 1} 档${suffix}`, i + 1);
      }));
      level.value = result.level;
      current = result;
      status.textContent = `桌面已选\n${result.model} · ${result.effort}`;
    } catch (error) {
      if (!dialog.isConnected) return;
      current = null;
      status.classList.add('error');
      status.textContent = error.status ? error.message : '未收到电脑确认。请重新读取设置，核对后再切换。';
      if ([401, 403].includes(error.status)) onAuthError(error);
    } finally {
      pending = null;
      sync();
    }
  }

  el('desktop').onclick = () => dialog.showModal();
  el('settings-close').onclick = () => dialog.close();
  dialog.onclose = () => {
    if (current && !pending) {
      model.value = current.model;
      level.value = current.level;
      sync();
    }
  };
  inspect.onclick = () => submit('inspect');
  model.onchange = () => { level.value = current.level; sync(); };
  level.onchange = () => { model.value = current.model; sync(); };
  setModel.onclick = () => submit('model', {model: model.value});
  setEffort.onclick = () => submit('effort', {level: Number(level.value)});
  return () => {
    pending?.abort();
    dialog.close();
    el('desktop').remove();
  };
}

// The original workspace owns all edits.
function mountRelay(initial, {requestJSON, esc, icon, flash, onAuthError, small}) {
  const root = document.getElementById('relay');
  const el = id => document.getElementById('relay-' + id);
  const labels = {
    review: '评审意见', answer: '答复', plan: '修改计划', result: '处理结果',
    comment: '留言', question: '提问', request: '修改要求', agree: '同意', reject: '不同意',
    accept: '验收通过', return: '退回',
  };
  const intents = ['comment', 'question', 'request', 'agree', 'reject', 'accept', 'return'];
  const optional = ['agree', 'reject', 'accept'];
  const clock = new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
  });
  const hints = {
    comment: '写下你的意见…', question: '希望工作区进一步说明什么？', request: '说明修改范围或限制…',
    agree: '同意这条建议，可补充说明…', reject: '不同意这条建议，可补充理由…',
    accept: '确认本条结果，可补充说明…', return: '哪里还需要调整？',
  };
  const tail = item => item?.messages.at(-1);
  const latest = item => tail(item)?.seq ?? 0;
  const hasResult = item => item.messages.some(m => m.kind === 'result');
  const draftKey = 'inkproof.relay.' + initial.round;
  const drafts = new Map();
  const unread = new Set();
  const awaitingRefresh = new Set();
  let data = initial, selected, polling, sending, timer, destroyed = false;
  let stored = true, failures = 0, resumeRequested = false;
  const queued = note => note?.pending === true && note !== sending?.note;
  const queue = () => [...drafts].filter(([, note]) => queued(note));
  const current = () => data.items.find(row => row.id === selected);
  const draft = () => drafts.get(selected);

  // Keep text and the sequence it responds to together, for this tab only.
  try { sessionStorage.setItem(activeRelayKey, draftKey); } catch { /* Try reading existing drafts anyway. */ }
  try {
    const saved = JSON.parse(sessionStorage.getItem(draftKey) || '{}');
    selected = saved.selected;
    for (const [id, entry] of saved.drafts || []) {
      if (entry && typeof entry.text === 'string' && intents.includes(entry.kind) &&
          Number.isSafeInteger(entry.after) && typeof entry.clientId === 'string' &&
          /^[A-Za-z0-9_-]{8,80}$/.test(entry.clientId)) {
        drafts.set(id, entry);
      }
    }
  } catch { stored = false; }

  function persist() {
    try {
      sessionStorage.setItem(draftKey, JSON.stringify({selected, drafts: [...drafts]}));
      stored = true;
    } catch {
      stored = false;
      // An older snapshot may still contain a retry the author has cancelled.
      try { sessionStorage.removeItem(draftKey); } catch { /* Storage disabled. */ }
    }
  }

  function record(kind, after = draft()?.after ?? latest(current())) {
    const text = el('text').value;
    const previous = draft();
    // Editing replaces the pending note. Only an explicit send can arm a new one.
    if (text || kind !== 'comment') {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      const clientId = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
      drafts.set(selected, {kind, text, after, clientId});
    } else drafts.delete(selected);
    persist();
    updateEditor();
    if (!!previous !== !!draft() || previous?.pending) renderList();
  }

  document.body.classList.add('relay-mode');
  document.getElementById('masthead').classList.add('on-paper');
  document.getElementById('document').innerHTML = `${icon('file')}<span>${esc(data.name)}</span>`;
  document.getElementById('tools').innerHTML = `
    <button id="relay-refresh" class="bare" aria-label="刷新消息" title="刷新消息">${icon('refresh')}</button>
    <button id="relay-list" class="secondary" aria-haspopup="dialog">${icon('list')}意见清单</button>`;
  root.innerHTML = `
    <aside id="relay-queue" aria-label="意见清单">
      <div class="r-row"><h2>意见清单 <small id="relay-total"></small></h2>
        <button id="relay-close" class="bare" aria-label="关闭清单" autofocus>${icon('close')}</button>
      </div>
      <label class="r-search">${icon('search')}<input type="search" id="relay-search" aria-label="搜索意见" placeholder="搜索标题、位置或消息"></label>
      <div id="relay-rows"></div>
    </aside>
    <main aria-label="工作区通信">
      <div id="relay-network" hidden>
        <span id="relay-connection" role="status"></span>
        <button id="relay-cancel" class="outline" hidden>停止重试</button>
      </div>
      <div id="relay-empty">
        ${icon('message')}<h2>等待工作区发来意见</h2>
        <p>新消息会自动显示在这里。</p>
      </div>
      <nav id="relay-nav" aria-label="逐条浏览">
        <strong id="relay-id"></strong><span id="relay-place"></span>
        <button id="relay-badge" title="跳到最新消息"></button>
        <button class="bare" id="relay-prev" aria-label="上一条">${icon('left')}</button>
        <span id="relay-position"></span>
        <button class="bare" id="relay-next" aria-label="下一条">${icon('right')}</button>
      </nav>
      <div id="relay-thread" tabindex="0" aria-label="来往消息">
        <h1 id="relay-title"></h1>
        <details id="relay-context"><summary>${icon('book')}查看上下文 ${icon('down')}</summary><blockquote></blockquote></details>
        <div id="relay-log" role="log" aria-relevant="additions"></div>
      </div>
      <footer id="relay-editor">
        <div id="relay-warning">
          <span id="relay-conflict"></span><button class="outline" id="relay-confirm">已核对，保留草稿</button>
        </div>
        <div id="relay-intents" role="group" aria-label="回复方式">
          ${intents.map(kind => `<button data-kind="${kind}" title="${labels[kind]}">${kind === 'accept' ? '通过' : kind === 'request' ? '要求' : labels[kind]}</button>`).join('')}
        </div>
        <div class="r-compose">
          <textarea id="relay-text" rows="2" autocomplete="off" aria-label="回复内容"></textarea>
          <button id="relay-send" class="primary">发送</button>
        </div>
        <div class="r-row r-receipt"><span id="relay-hint">工作区已收 ≠ 已执行</span>
          <span id="relay-status" role="status"></span>
        </div>
      </footer>
    </main>
    <dialog id="relay-drawer" aria-label="意见清单"></dialog>`;
  const destroyDesktop = initial.desktopControls === true
    ? mountDesktopControls(root, el, initial.round, {requestJSON, icon, onAuthError}) : null;
  root.hidden = false;

  function receipt(message) {
    return message.seq <= data.ack ? '工作区已收' : '已发送';
  }

  function badge(item) {
    const last = tail(item);
    if (!last) return '待回复';
    for (let i = item.messages.length - 1; i >= 0; i--) {
      const kind = item.messages[i].kind;
      if (kind === 'result') return '待验收';
      if (['accept', 'return'].includes(kind)) break;
    }
    if (last.kind === 'accept') return '已通过';
    if (last.kind === 'return') return '已退回';
    return last.from === 'author' ? receipt(last) : last.kind === 'review' ? '待回复' : '有' + labels[last.kind];
  }

  function tag(item) {
    const name = badge(item);
    const tone = name === '待验收' ? ' r-gold' : name === '已通过' ? ' r-done' : name === '已退回' ? ' r-warn' : '';
    return `<span class="r-tag${tone}">${esc(name)}</span>`;
  }

  function renderList() {
    el('total').textContent = data.items.length;
    el('list').classList.toggle('r-unread', !!unread.size);
    const query = el('search').value.trim().toLowerCase();
    const items = data.items.filter(item => !query ||
      [item.id, item.title, item.location, item.context, ...item.messages.map(m => m.text)]
        .some(text => text?.toLowerCase().includes(query)));
    el('rows').innerHTML = items.map(item => `
      <button data-relay-id="${esc(item.id)}" aria-current="${selected === item.id}">
        <span class="r-row"><b>${esc(item.id)}</b>${unread.has(item.id) ? '<small>新消息</small>' : ''}${drafts.has(item.id) ? `<small>${queued(drafts.get(item.id)) ? '待发送' : '草稿'}</small>` : ''}${tag(item)}</span>
        <span class="r-subject">${esc(item.title)}</span>
        <span class="r-location">${esc(item.location)}</span>
      </button>`).join('') || `<p class="no-match">${query ? '没有匹配的意见' : '还没有意见'}</p>`;
  }

  // Find matching runs in the changed middle. Bound memory on long excerpts.
  function compareText(before, after) {
    const a = Array.from(before), b = Array.from(after);
    let start = 0, end = 0;
    while (start < a.length && a[start] === b[start]) start++;
    while (end < Math.min(a.length, b.length) - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++;
    const n = a.length - start - end, m = b.length - start - end;
    if (n * m > 600000) return null;
    const width = m + 1;
    const matches = new Uint16Array((n + 1) * width);
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        const at = i * width + j;
        matches[at] = a[start + i] === b[start + j] ? matches[at + width + 1] + 1
          : Math.max(matches[at + width], matches[at + 1]);
      }
    }
    let i = 0, j = 0;
    let left = esc(a.slice(0, start).join('')), right = left;
    while (i < n || j < m) {
      const fromA = i, fromB = j;
      while ((i < n || j < m) && (i === n || j === m || a[start + i] !== b[start + j])) {
        const at = i * width + j;
        if (j === m || (i < n && matches[at + width] >= matches[at + 1])) i++;
        else j++;
      }
      if (i > fromA) {
        const chunk = a.slice(start + fromA, start + i).join('');
        const m = chunk.match(/^(\s*)([\s\S]*?\S)(\s*)$/);
        left += m ? esc(m[1]) + '<del>' + esc(m[2]) + '</del>' + esc(m[3]) : '<del>' + esc(chunk) + '</del>';
      }
      if (j > fromB) {
        const chunk = b.slice(start + fromB, start + j).join('');
        const m = chunk.match(/^(\s*)([\s\S]*?\S)(\s*)$/);
        right += m ? esc(m[1]) + '<ins>' + esc(m[2]) + '</ins>' + esc(m[3]) : '<ins>' + esc(chunk) + '</ins>';
      }
      if (i < n && j < m) {
        const equal = esc(a[start + i]);
        left += equal;
        right += equal;
        i++;
        j++;
      }
    }
    const tail = esc(a.slice(a.length - end).join(''));
    return [left + tail, right + tail];
  }

  function comparison({before, after}) {
    if (before == null && after == null) return '';
    const both = before != null && after != null;
    const diff = both && compareText(before, after);
    const [a, b] = diff || [esc(before), esc(after)];
    return `<div class="r-changes">
      ${both && !diff ? '<div class="r-long">片段较长，显示完整前后文。</div>' : ''}
      ${before != null ? `<div class="r-before"><b>修改前</b><p>${a || '（空）'}</p></div>` : ''}
      ${after != null ? `<div class="r-after"><b>修改后</b><p>${b || '（空）'}</p></div>` : ''}
    </div>`;
  }

  function messageHTML(m) {
    const mine = m.from === 'author';
    const date = new Date(m.created);
    const stamp = Number.isNaN(date.getTime()) ? '' : clock.format(date);
    return `<section class="r-message${mine ? ' r-author' : ''}" data-seq="${esc(m.seq)}">
      <div class="r-row">
        ${icon(mine ? 'note' : 'message')}<strong>${mine ? '我' : '工作区'}</strong>
        <b>${esc(labels[m.kind])}</b>
        ${m.replyTo ? `<button class="r-ref" data-reply="${esc(m.replyTo)}" aria-label="查看引用消息 ${esc(m.replyTo)}">${icon('undo')}#${esc(m.replyTo)}</button>` : ''}
        <time>${esc(stamp)}</time>
      </div>
      ${m.text ? `<p>${esc(m.text)}</p>` : ''}
      ${comparison(m)}
      ${m.verification ? `<div class="r-verify"><b>核验说明</b><p>${esc(m.verification)}</p></div>` : ''}
      ${mine ? `<div class="r-delivery"></div>` : ''}
    </section>`;
  }

  function jump(message) {
    if (!message) return;
    message.scrollIntoView({block: message.offsetHeight > el('thread').clientHeight - 25 ? 'start' : 'end'});
  }

  function render(reset = false) {
    let item = current();
    if (!item) {
      item = data.items[0];
      selected = item?.id;
      reset = true;
    }
    unread.delete(selected);
    renderList();
    el('empty').hidden = !!item;
    for (const name of ['nav', 'thread', 'editor']) el(name).hidden = !item;
    if (!item) return;

    const index = data.items.indexOf(item);
    el('prev').disabled = index === 0;
    el('next').disabled = index === data.items.length - 1;
    el('position').textContent = `${index + 1} / ${data.items.length}`;
    el('id').textContent = item.id;
    el('place').textContent = item.location || '';
    el('title').textContent = item.title;
    el('badge').innerHTML = tag(item);
    const log = el('log');
    if (reset) {
      el('context').hidden = !item.context;
      el('context').querySelector('blockquote').textContent = item.context || '';
      el('context').open = !!item.context && item.context.length <= 150 && item.messages.length <= 1;
      log.replaceChildren();
      el('thread').scrollTop = 0;
      el('text').value = draft()?.text || '';
    }
    const previous = log.childElementCount;
    const thread = el('thread');
    const readingEnd = thread.scrollHeight - thread.clientHeight - thread.scrollTop < 50;
    log.insertAdjacentHTML('beforeend', item.messages.slice(previous).map(messageHTML).join(''));
    for (const node of log.querySelectorAll('.r-delivery')) {
      const received = Number(node.parentNode.dataset.seq) <= data.ack;
      node.innerHTML = received ? icon('check') + '工作区已收' : icon('tick') + '已发送';
    }
    updateEditor();
    if (item.messages.length > 1 && (reset || previous < item.messages.length && (readingEnd || sending?.id === selected))) {
      jump(log.lastElementChild);
    }
    if (reset) el('rows').querySelector('[aria-current=true]')?.scrollIntoView({block: 'nearest'});
  }

  function updateNetwork() {
    const pending = queue().length;
    const here = queued(draft());
    const message = here ? '重连后核对补发，编辑会停止重试。'
      : pending ? `${pending} 条回复等待重连，恢复后会自动核对并补发。`
      : failures ? '暂时无法同步，恢复连接后会自动更新。' : '';
    el('network').hidden = !message;
    el('cancel').hidden = !here;
    if (el('connection').textContent !== message) el('connection').textContent = message;
  }

  function updateEditor() {
    updateNetwork();
    const item = current();
    if (!item) return;
    const note = draft();
    const kind = note?.kind || 'comment';
    const count = Array.from(el('text').value).length;
    const waiting = awaitingRefresh.has(selected);
    const stale = waiting || (!!note && note.after !== latest(item));
    const canVerify = hasResult(item);
    const active = sending && sending.note === note;
    for (const button of el('intents').children) {
      button.hidden = !canVerify && ['accept', 'return'].includes(button.dataset.kind);
      button.setAttribute('aria-pressed', String(button.dataset.kind === kind));
    }
    el('text').placeholder = hints[kind];
    el('send').disabled = !!sending || stale || !note || queued(note) || count > 8000 ||
      (!canVerify && ['accept', 'return'].includes(kind)) || (!optional.includes(kind) && !note.text.trim());
    el('send').textContent = active ? '发送中' : queued(note) ? '待发送'
      : kind === 'accept' ? '确认通过' : kind === 'return' ? '发送退回' : '发送';
    el('warning').hidden = !stale;
    el('conflict').textContent = waiting ? '有新消息，正在同步。请核对后再发送。' : '有新消息，请核对后再发送。';
    el('confirm').hidden = waiting;
    const status = el('status');
    status.classList.toggle('r-error', count > 8000);
    status.classList.toggle('r-queued', queued(note));
    status.textContent = count > 8000 ? '超过 8000 字' : active ? '正在发送…'
      : queued(note) ? (stored ? '等待重连' : '等待重连，请勿刷新') : note
      ? (stored ? '已暂存' : '未暂存，请勿刷新') + (count ? ` · ${count} / 8000` : '') : '草稿仅留在本标签页';
  }

  function select(id) {
    if (!id) return;
    el('drawer').close();
    selected = id;
    persist();
    render(true);
  }

  function openList() {
    el('drawer').append(el('queue'));
    el('drawer').showModal();
    el('rows').querySelector('[aria-current=true]')?.scrollIntoView({block: 'nearest'});
  }

  function restoreList() {
    if (destroyed) return;
    el('drawer').close();
    root.prepend(el('queue'));
  }

  // If an earlier POST lost its response, the one reply to this exact
  // sequence is sufficient to reconcile the pending message without resending.
  function reconcile() {
    let changed = false;
    for (const item of data.items) {
      const note = drafts.get(item.id);
      if (!note?.pending && !note?.sent) continue;
      if (item.messages.some(m => m.from === 'author' && m.replyTo === note.after &&
          m.kind === note.kind && m.text === note.text)) {
        drafts.delete(item.id);
        if (item.id === selected) el('text').value = '';
        changed = true;
      } else if (note.pending && note.after !== latest(item)) {
        // The draft is now out of date. Never move it to the new head automatically.
        note.pending = false;
        changed = true;
      }
    }
    if (changed) persist();
  }

  function apply(next) {
    if (next.mode !== 'relay' || next.round !== data.round) {
      location.reload();
      return;
    }
    if (next.version < data.version) return;
    const old = new Map(data.items.map(item => [item.id, latest(item)]));
    for (const item of next.items) {
      if (latest(item) !== old.get(item.id)) unread.add(item.id);
    }
    awaitingRefresh.clear();
    data = next;
    reconcile();
    render();
    return true;
  }

  function schedule() {
    clearTimeout(timer);
    if (!destroyed && !document.hidden && !sending && !polling) {
      // Slow down repeated failures. Foreground/online events skip the delay.
      const backoff = Math.max(0, Math.min(failures - 1, 3));
      timer = setTimeout(() => refresh(true), 2500 * 2 ** backoff);
    }
  }

  async function refresh(periodic = false) {
    if (destroyed || sending || document.hidden || (polling && periodic)) return;
    polling?.abort();
    const controller = new AbortController();
    polling = controller;
    let checked = false;
    try {
      const incremental = periodic && !awaitingRefresh.size && !queue().length;
      const path = incremental ? 'state?since=' + encodeURIComponent(data.version) : 'state';
      const next = await requestJSON(path, null, controller);
      if (polling !== controller || destroyed) return;
      if (!next.unchanged) checked = apply(next);
      else if (next.round !== data.round) location.reload();
      if (!queue().length) failures = 0;
    } catch (error) {
      if (polling !== controller || destroyed) return;
      failures++;
      if ([401, 403].includes(error.status)) return onAuthError(error);
    } finally {
      if (polling === controller && !destroyed) {
        polling = null;
        updateNetwork();
        if (checked) retryNext();
        schedule();
      }
    }
  }

  // Called only after a full, authenticated state read, including on page reload.
  // Reuse the original key and payload if the server has no matching reply.
  function retryNext() {
    if (destroyed || document.hidden || sending) return;
    for (const [id, note] of queue()) {
      const item = data.items.find(row => row.id === id);
      if (item && latest(item) === note.after) return deliver(id, note);
    }
  }

  function send() {
    if (destroyed || sending || el('send').disabled) return;
    const note = draft();
    if (!note || note.pending || note.after !== latest(current())) return;
    note.pending = true;
    persist();
    return deliver(selected, note);
  }

  async function deliver(id, note) {
    polling?.abort();
    polling = null;
    clearTimeout(timer);
    const {kind, text, clientId, after} = note;
    const payload = {action: 'reply', round: data.round, id, kind, text, clientId, after};
    const controller = new AbortController();
    sending = {controller, id, note};
    updateEditor();
    let recheck = false;
    try {
      const next = await requestJSON('action', payload, controller);
      if (destroyed) return;
      failures = 0;
      // Reconcile against the current drafts. The author may have edited the
      // text, changed intent or selected another thread while the POST ran.
      recheck = apply(next) && queue().length > 0;
    } catch (error) {
      if (destroyed) return;
      if ([401, 403].includes(error.status)) {
        failures++;
        return onAuthError(error);
      }
      if (!error.status || error.status === 408 || error.status === 429 || error.status >= 500) {
        failures++;
      } else {
        failures = 0;
        note.pending = false;
        persist();
        if (error.status === 409) {
          awaitingRefresh.add(id);
          recheck = true;
        } else flash(error.message);
      }
    } finally {
      sending = null;
      if (!destroyed) {
        updateEditor();
        renderList();
        if (recheck || resumeRequested) {
          resumeRequested = false;
          refresh();
        } else schedule();
      }
    }
  }

  root.onclick = event => {
    const button = event.target.closest('button');
    if (!button || button.disabled) return;
    const {kind, relayId, reply} = button.dataset;
    if (relayId) return select(relayId);
    if (kind) {
      if (kind !== draft()?.kind) record(kind);
      return;
    }
    if (reply) {
      const source = [...el('log').children].find(node => node.dataset.seq === reply);
      return jump(source);
    }
    const index = data.items.indexOf(current());
    switch (button.id) {
      case 'relay-prev': return select(data.items[index - 1]?.id);
      case 'relay-next': return select(data.items[index + 1]?.id);
      case 'relay-send': return send();
      case 'relay-cancel':
        if (queued(draft())) {
          record(draft().kind);
          flash('已停止重试，草稿保留。已送达的消息无法撤回。');
        }
        return;
      case 'relay-badge': return jump(el('log').lastElementChild);
      case 'relay-close': return restoreList();
      case 'relay-confirm': return record(draft().kind, latest(current()));
    }
  };
  el('search').oninput = renderList;
  el('text').oninput = () => record(draft()?.kind || 'comment');
  el('text').onkeydown = event => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      send();
    }
  };
  el('refresh').onclick = async () => {
    if (sending) return;
    await refresh();
    if (!destroyed && !sending && el('network').hidden) flash('已同步最新消息');
  };
  el('list').onclick = openList;
  el('drawer').onclose = restoreList;
  small.addEventListener('change', restoreList);
  reconcile();
  render(true);
  retryNext();
  schedule();
  return {
    resume() {
      if (document.hidden) clearTimeout(timer);
      else if (sending) resumeRequested = true;
      else refresh();
    },
    destroy() {
      destroyed = true;
      clearTimeout(timer);
      polling?.abort();
      sending?.controller.abort();
      destroyDesktop?.();
      small.removeEventListener('change', restoreList);
      el('drawer').close();
      root.onclick = null;
      root.replaceChildren();
      root.hidden = true;
      document.body.classList.remove('relay-mode');
      forgetActiveRelay(draftKey);
    },
  };
}
