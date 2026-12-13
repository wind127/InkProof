'use strict';

// The relay only transports messages. The original workspace owns all edits.
function mountRelay(initial, {request, esc, icon, flash, onAuthError, small}) {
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
  let stored = true;
  const current = () => data.items.find(row => row.id === selected);
  const draft = () => drafts.get(selected);

  // Keep text and the sequence it responds to together, for this tab only.
  try {
    const saved = JSON.parse(sessionStorage.getItem(draftKey) || '{}');
    selected = saved.selected;
    for (const [id, entry] of saved.drafts || []) {
      if (entry && typeof entry.text === 'string' && intents.includes(entry.kind)) drafts.set(id, entry);
    }
  } catch { stored = false; }

  function persist() {
    try {
      sessionStorage.setItem(draftKey, JSON.stringify({selected, drafts: [...drafts]}));
      stored = true;
    } catch { stored = false; }
  }

  function record(kind, after = draft()?.after ?? latest(current())) {
    const text = el('text').value;
    const hadDraft = !!draft();
    if (text || kind !== 'comment') {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      const clientId = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
      drafts.set(selected, {kind, text, after, clientId});
    } else drafts.delete(selected);
    persist();
    updateEditor();
    if (hadDraft !== !!draft()) renderList();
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
      <div id="relay-network" role="alert"></div>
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
    return `<span class="r-tag${name === '待验收' ? ' r-gold' : ''}">${esc(name)}</span>`;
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
        <span class="r-row"><b>${esc(item.id)}</b>${unread.has(item.id) ? '<small>新消息</small>' : ''}${drafts.has(item.id) ? '<small>草稿</small>' : ''}${tag(item)}</span>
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
      if (i > fromA) left += '<del>' + esc(a.slice(start + fromA, start + i).join('')) + '</del>';
      if (j > fromB) right += '<ins>' + esc(b.slice(start + fromB, start + j).join('')) + '</ins>';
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
      ${both && !diff ? '<div>片段较长，显示完整前后文。</div>' : ''}
      ${before != null ? `<div><b>修改前</b><p>${a || '（空）'}</p></div>` : ''}
      ${after != null ? `<div><b>修改后</b><p>${b || '（空）'}</p></div>` : ''}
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
    if (item.messages.length > 1 && (reset || previous < item.messages.length && (readingEnd || sending))) {
      jump(log.lastElementChild);
    }
    if (reset) el('rows').querySelector('[aria-current=true]')?.scrollIntoView({block: 'nearest'});
  }


  function updateEditor() {
    const item = current();
    if (!item) return;
    const note = draft();
    const kind = note?.kind || 'comment';
    const count = Array.from(el('text').value).length;
    const waiting = awaitingRefresh.has(selected);
    const stale = waiting || (!!note && note.after !== latest(item));
    const canVerify = hasResult(item);
    for (const button of el('intents').children) {
      button.hidden = !canVerify && ['accept', 'return'].includes(button.dataset.kind);
      button.disabled = !!sending;
      button.setAttribute('aria-pressed', String(button.dataset.kind === kind));
    }
    el('text').readOnly = !!sending;
    el('text').placeholder = hints[kind];
    el('send').disabled = !!sending || stale || !note || count > 8000 ||
      (!canVerify && ['accept', 'return'].includes(kind)) || (!optional.includes(kind) && !note.text.trim());
    el('send').textContent = sending ? '发送中' : kind === 'accept' ? '确认通过' : kind === 'return' ? '发送退回' : '发送';
    el('warning').hidden = !stale;
    el('conflict').textContent = waiting ? '有新消息，正在同步。请核对后再发送。' : '有新消息，请核对后再发送。';
    el('confirm').hidden = waiting;
    const status = el('status');
    status.classList.toggle('r-error', count > 8000);
    status.textContent = count > 8000 ? '超过 8000 字' : sending ? '正在发送…' : note
      ? (stored ? '已暂存' : '未暂存，请勿刷新') + (count ? ` · ${count} / 8000` : '') : '草稿仅留在本标签页';
  }

  function select(id) {
    if (sending || !id) return;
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
    for (const item of data.items) {
      const note = drafts.get(item.id);
      if (!note?.sent) continue;
      if (item.messages.some(m => m.from === 'author' && m.replyTo === note.after &&
          m.kind === note.kind && m.text === note.text)) {
        drafts.delete(item.id);
        if (item.id === selected) el('text').value = '';
        persist();
      }
    }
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
  }

  function schedule() {
    clearTimeout(timer);
    if (!destroyed && !document.hidden && !sending && !polling) {
      timer = setTimeout(() => refresh(true), 2500);
    }
  }

  async function refresh(periodic = false) {
    if (destroyed || sending || document.hidden || (polling && periodic)) return;
    polling?.abort();
    const controller = new AbortController();
    polling = controller;
    const timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const path = periodic && !awaitingRefresh.size ? 'state?since=' + encodeURIComponent(data.version) : 'state';
      const next = await (await request(path, null, controller.signal)).json();
      if (polling !== controller || destroyed) return;
      el('network').textContent = '';
      if (!next.unchanged) apply(next);
      else if (next.round !== data.round) location.reload();
    } catch (error) {
      if (polling !== controller || destroyed) return;
      if ([401, 403].includes(error.status)) return onAuthError(error);
      el('network').textContent = '暂时无法同步，恢复连接后会自动更新。';
    } finally {
      clearTimeout(timeout);
      if (polling === controller) {
        polling = null;
        schedule();
      }
    }
  }

  async function send() {
    if (destroyed || sending || el('send').disabled) return;
    const note = draft();
    if (!note || note.after !== latest(current())) return;
    polling?.abort();
    polling = null;
    clearTimeout(timer);
    const {kind, text, clientId, after} = note;
    const payload = {action: 'reply', round: data.round, id: selected, kind, text, clientId, after};
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    sending = controller;
    note.sent = true;
    persist();
    updateEditor();
    let recheck = false;
    try {
      const next = await (await request('action', payload, controller.signal)).json();
      if (destroyed) return;
      drafts.delete(selected);
      persist();
      el('text').value = '';
      el('network').textContent = '';
      apply(next);
    } catch (error) {
      if (destroyed) return;
      if ([401, 403].includes(error.status)) return onAuthError(error);
      if (error.status === 409) {
        awaitingRefresh.add(selected);
        note.sent = false;
        persist();
        recheck = true;
      } else flash(error.status ? error.message : '发送结果未知，已保留草稿。请先刷新核对。');
    } finally {
      clearTimeout(timeout);
      sending = null;
      if (!destroyed) {
        updateEditor();
        if (recheck) refresh();
        else schedule();
      }
    }
  }

  root.onclick = event => {
    const button = event.target.closest('button');
    if (!button || button.disabled) return;
    const {kind, relayId, reply} = button.dataset;
    if (relayId) return select(relayId);
    if (kind && !sending) return record(kind);
    if (reply) {
      const source = [...el('log').children].find(node => node.dataset.seq === reply);
      return jump(source);
    }
    const index = data.items.indexOf(current());
    switch (button.id) {
      case 'relay-prev': return select(data.items[index - 1]?.id);
      case 'relay-next': return select(data.items[index + 1]?.id);
      case 'relay-send': return send();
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
    if (!destroyed && !el('network').textContent) flash('已同步最新消息');
  };
  el('list').onclick = openList;
  el('drawer').onclose = restoreList;
  small.addEventListener('change', restoreList);
  reconcile();
  render(true);
  schedule();
  return {
    resume() {
      if (document.hidden) clearTimeout(timer);
      else refresh();
    },
    destroy() {
      destroyed = true;
      clearTimeout(timer);
      polling?.abort();
      sending?.abort();
      small.removeEventListener('change', restoreList);
      el('drawer').close();
      root.onclick = null;
      root.replaceChildren();
      root.hidden = true;
      document.body.classList.remove('relay-mode');
      try { sessionStorage.removeItem(draftKey); } catch { /* Already unavailable. */ }
    },
  };
}
