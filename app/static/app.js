// 障害受付の画面。受付フォーム → 送信 → 経過の表示と返信までを、1画面で扱う。
// 受け取った文章は、すべて textContent で入れる（innerHTML は使わない）。
(() => {
  'use strict';

  const MAX_FILE_BYTES = 20 * 1024 * 1024;
  const MAX_FILES = 10;
  const NEAR_BOTTOM_PX = 120;
  const RETRY_MS = 3000;
  const LINE_JOINER = ' ／ ';
  const IP_MESSAGE = 'IPアドレスのように見える文字列があります。IPアドレスであれば「端末1」のように置き換えてください。';
  // 前後が数字やドットで続かない「数字.数字.数字.数字」。各部分が 0〜255 のものだけを対象にする
  const IPV4_RE = /(?:^|[^0-9.])((?:[0-9]{1,3}\.){3}[0-9]{1,3})(?![0-9]|\.[0-9])/g;

  const KIND_LABELS = {
    status: '状態', user: '送信', thought: '考え', action: '実行',
    delegate: '委任', result: '結果', message: '発言', error: 'エラー'
  };
  const STATE_LABELS = { running: '実行中', waiting: '返信待ち', done: '完了', error: 'エラー' };
  const REPLY_HELP = {
    running: 'エージェントが作業しています。返信待ちになると送信できます。',
    waiting: '返信を入力して送信してください。Ctrl+Enter（Macは ⌘+Enter）でも送信できます。',
    done: 'この案件は完了しました。新しく始めるときは、ページを読み込み直してください。',
    error: 'エラーで止まりました。ページを読み込み直して、受付からやり直してください。'
  };

  const $ = (id) => document.getElementById(id);
  const dom = {
    modeLabel: $('mode-label'),
    practiceBanner: $('practice-banner'),
    loadError: $('load-error'),
    intake: $('intake'),
    form: $('intake-form'),
    sections: $('sections'),
    fileInput: $('file-input'),
    fileWarn: $('file-warn'),
    fileList: $('file-list'),
    ipConfirm: $('ip-confirm'),
    ipConfirmText: $('ip-confirm-text'),
    btnIpBack: $('btn-ip-back'),
    btnIpSend: $('btn-ip-send'),
    btnSubmit: $('btn-submit'),
    submitStatus: $('submit-status'),
    progress: $('progress'),
    progressTitle: $('progress-title'),
    submitted: $('submitted-markdown'),
    statusbar: $('statusbar'),
    stateLabel: $('state-label'),
    statePractice: $('state-practice'),
    connLabel: $('conn-label'),
    live: $('live'),
    timeline: $('timeline'),
    replyForm: $('reply-form'),
    replyInput: $('reply-input'),
    replyHelp: $('reply-help'),
    btnReply: $('btn-reply'),
    replyStatus: $('reply-status')
  };

  let schema = null;
  let items = [];       // 項目ごとの入力欄。並びはスキーマと同じ
  let files = [];       // 添付する資料（File）
  let submitting = false;

  let caseBase = '';    // /api/cases/<id>
  let state = 'running';
  let lastSeq = 0;
  let source = null;
  let finished = false; // 完了・エラーで、これ以上の出来事が来ない
  let lost = false;     // サーバーに案件が残っていない
  let replying = false;
  let gotForm = false;

  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach((key) => { node.setAttribute(key, attrs[key]); });
    }
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }

  function setStatus(node, message, kind) {
    node.setAttribute('data-kind', kind || 'info');
    node.textContent = message;
  }

  // サーバーのAPIを呼ぶ。失敗は、画面に出せる日本語の説明を持つ Error にする
  async function api(path, options) {
    let res;
    try {
      res = await fetch(path, options);
    } catch (e) {
      throw new Error('送信できませんでした。サーバーが動いているか（資料の場合は、ファイルが移動・削除されていないか）を確認してください。');
    }
    let data = null;
    try { data = await res.json(); } catch (e) { /* 本文がJSONでない応答は、下の状態コードで扱う */ }
    if (!res.ok) {
      throw new Error((data && typeof data.error === 'string' && data.error) || ('要求が失敗しました（' + res.status + '）。'));
    }
    return data;
  }

  // ------------------------------------------------------------ 受付フォーム

  function isValidSchema(data) {
    if (!data || typeof data.title !== 'string' || !Array.isArray(data.sections) || data.sections.length === 0) {
      return false;
    }
    return data.sections.every((section) => (
      section && typeof section.title === 'string' && Array.isArray(section.fields) &&
      section.fields.every((field) => {
        const needsOptions = field && (field.type === 'select' || field.type === 'select+text');
        return field && typeof field.label === 'string' &&
          ['text', 'textarea', 'select', 'select+text'].indexOf(field.type) !== -1 &&
          (!needsOptions || (Array.isArray(field.options) && field.options.length > 0));
      })
    ));
  }

  function makeSelect(field, id) {
    const select = el('select', { id: id });
    select.appendChild(el('option', { value: '' }, '（未選択）'));
    field.options.forEach((text) => { select.appendChild(el('option', { value: text }, text)); });
    return select;
  }

  function makeTextControl(tag, id, field, warnId) {
    const attrs = { id: id, 'aria-describedby': warnId };
    if (tag === 'input') { attrs.type = 'text'; } else { attrs.rows = '4'; }
    if (field.placeholder) { attrs.placeholder = field.placeholder; }
    return el(tag, attrs);
  }

  function renderField(field, id) {
    const wrap = el('div', { 'class': 'field' });
    const warnId = id + '-warn';
    const warn = el('p', { 'class': 'warn', id: warnId, role: 'status' });
    const item = { field: field, wrap: wrap, warn: warn, select: null, text: null };

    if (field.type === 'select+text') {
      wrap.className = 'field wide';
      const combo = el('div', { 'class': 'combo' });
      const left = el('div');
      left.appendChild(el('label', { 'for': id }, field.label));
      item.select = makeSelect(field, id);
      left.appendChild(item.select);
      const right = el('div');
      const textId = id + '-text';
      const subLabel = el('label', { 'for': textId });
      subLabel.appendChild(el('span', { 'class': 'vh' }, field.label + 'の'));
      subLabel.appendChild(document.createTextNode(field.text_label || '補足'));
      right.appendChild(subLabel);
      item.text = makeTextControl('input', textId, field, warnId);
      right.appendChild(item.text);
      combo.appendChild(left);
      combo.appendChild(right);
      wrap.appendChild(combo);
    } else {
      wrap.appendChild(el('label', { 'for': id }, field.label));
      if (field.type === 'select') {
        item.select = makeSelect(field, id);
        wrap.appendChild(item.select);
      } else if (field.type === 'textarea') {
        wrap.className = 'field wide';
        item.text = makeTextControl('textarea', id, field, warnId);
        wrap.appendChild(item.text);
      } else {
        item.text = makeTextControl('input', id, field, warnId);
        wrap.appendChild(item.text);
      }
    }

    wrap.appendChild(warn);
    items.push(item);
    return wrap;
  }

  function renderForm() {
    schema.sections.forEach((section, sectionIndex) => {
      const fieldset = el('fieldset');
      fieldset.appendChild(el('legend', null, section.title));
      const grid = el('div', { 'class': 'fields' });
      section.fields.forEach((field, fieldIndex) => {
        grid.appendChild(renderField(field, 'f-' + (sectionIndex + 1) + '-' + (fieldIndex + 1)));
      });
      fieldset.appendChild(grid);
      dom.sections.appendChild(fieldset);
    });
  }

  // 値の中の改行を「 ／ 」でつなぎ、1行にする。空行と前後の空白は捨てる
  function oneLine(value) {
    return String(value).split(/\r\n|\r|\n/)
      .map((line) => line.trim())
      .filter((line) => line !== '')
      .join(LINE_JOINER);
  }

  function valueOf(item) {
    const selected = item.select ? item.select.value : '';
    const written = item.text ? oneLine(item.text.value) : '';
    if (selected && written) { return selected + '（' + written + '）'; }
    return selected || written;
  }

  // サーバーへ送る値。1行にまとめる処理はサーバーが行うので、改行はそのまま送る
  function collectAnswers() {
    const answers = {};
    items.forEach((item) => {
      if (item.select && item.text) {
        answers[item.field.label] = valueOf(item);
      } else if (item.select) {
        answers[item.field.label] = item.select.value;
      } else {
        answers[item.field.label] = item.text.value;
      }
    });
    return answers;
  }

  function countFilled() {
    return items.filter((item) => valueOf(item) !== '').length;
  }

  function hasIpv4(text) {
    let match;
    IPV4_RE.lastIndex = 0;
    while ((match = IPV4_RE.exec(text)) !== null) {
      if (match[1].split('.').every((part) => Number(part) <= 255)) { return true; }
    }
    return false;
  }

  function updateWarnings() {
    let count = 0;
    items.forEach((item) => {
      if (!item.text) { return; }
      const message = hasIpv4(item.text.value) ? IP_MESSAGE : '';
      if (message) { count += 1; }
      if (item.warn.textContent !== message) { item.warn.textContent = message; }
      item.wrap.classList.toggle('has-warn', message !== '');
    });
    return count;
  }

  function updateCount() {
    const filled = String(countFilled());
    const total = String(items.length);
    document.querySelectorAll('.js-filled').forEach((node) => { node.textContent = filled; });
    document.querySelectorAll('.js-total').forEach((node) => { node.textContent = total; });
  }

  function onInputChanged() {
    updateCount();
    updateWarnings();
    if (!dom.ipConfirm.hidden) { dom.ipConfirm.hidden = true; }
  }

  // ------------------------------------------------------------ 資料

  function formatSize(bytes) {
    if (bytes < 1024) { return bytes + ' バイト'; }
    if (bytes < 1024 * 1024) { return (bytes / 1024).toFixed(1) + ' KB'; }
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  }

  function renderFiles() {
    while (dom.fileList.firstChild) { dom.fileList.removeChild(dom.fileList.firstChild); }
    files.forEach((file) => {
      const li = el('li');
      li.appendChild(el('span', { 'class': 'file-name' }, file.name));
      li.appendChild(el('span', { 'class': 'file-size' }, formatSize(file.size)));
      const remove = el('button', { type: 'button', 'aria-label': '「' + file.name + '」の添付を取り消す' }, '取り消す');
      remove.addEventListener('click', () => {
        files = files.filter((f) => f !== file);
        renderFiles();
        dom.fileWarn.textContent = '';
        dom.fileInput.focus();
      });
      li.appendChild(remove);
      dom.fileList.appendChild(li);
    });
  }

  function addFiles(list) {
    const messages = [];
    let overCount = false;
    Array.from(list).forEach((file) => {
      const same = files.some((f) => f.name === file.name && f.size === file.size && f.lastModified === file.lastModified);
      if (same) { return; }
      if (file.size > MAX_FILE_BYTES) {
        messages.push('「' + file.name + '」は20MBを超えているため、添付できません。');
        return;
      }
      if (files.length >= MAX_FILES) { overCount = true; return; }
      files.push(file);
    });
    if (overCount) { messages.push('資料は' + MAX_FILES + '件までです。超えた分は添付していません。'); }
    dom.fileWarn.textContent = messages.join(' ');
    renderFiles();
  }

  // ------------------------------------------------------------ 送信

  function setSubmitting(value) {
    submitting = value;
    dom.btnSubmit.disabled = value;
  }

  async function submitAll() {
    if (submitting) { return; }
    setSubmitting(true);
    try {
      setStatus(dom.submitStatus, '受付内容を送信しています…');
      const created = await api('/api/cases', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answers: collectAnswers() })
      });
      const base = '/api/cases/' + encodeURIComponent(created.case_id);
      for (let i = 0; i < files.length; i += 1) {
        setStatus(dom.submitStatus, '資料を送信しています（' + (i + 1) + '／' + files.length + '）：' + files[i].name);
        await api(base + '/materials', {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream', 'X-Filename': encodeURIComponent(files[i].name) },
          body: files[i]
        });
      }
      setStatus(dom.submitStatus, '解析を始めています…');
      await api(base + '/start', { method: 'POST' });
      showProgress(base);
    } catch (e) {
      setStatus(dom.submitStatus, e.message + ' 内容はそのまま残っています。もう一度送信できます。', 'warn');
      setSubmitting(false);
    }
  }

  function onSubmit(event) {
    event.preventDefault();
    if (submitting) { return; }
    if (countFilled() === 0 && files.length === 0) {
      setStatus(dom.submitStatus, '1項目以上を記入するか、資料を添付してから送信してください。', 'warn');
      return;
    }
    const warnCount = updateWarnings();
    if (warnCount > 0) {
      dom.ipConfirmText.textContent = 'IPアドレスのように見える文字列が ' + warnCount + ' 項目にあります。このまま送信しますか。';
      dom.ipConfirm.hidden = false;
      dom.btnIpBack.focus();
      return;
    }
    submitAll();
  }

  function closeIpConfirm() {
    dom.ipConfirm.hidden = true;
    const warned = items.find((item) => item.wrap.classList.contains('has-warn'));
    if (warned && warned.text) { warned.text.focus(); } else { dom.btnSubmit.focus(); }
  }

  // ------------------------------------------------------------ 経過

  function isNearBottom() {
    const doc = document.documentElement;
    return window.innerHeight + window.scrollY >= doc.scrollHeight - NEAR_BOTTOM_PX;
  }

  function formatTime(value) {
    const date = new Date(value);
    if (!value || Number.isNaN(date.getTime())) { return value || ''; }
    return date.toLocaleTimeString('ja-JP', { hour12: false });
  }

  function updateReply() {
    dom.btnReply.disabled = state !== 'waiting' || replying || lost;
    dom.replyHelp.textContent = REPLY_HELP[state] || '';
  }

  function setConnection(message) {
    dom.connLabel.textContent = message;
    dom.connLabel.hidden = message === '';
  }

  function setState(next) {
    if (!STATE_LABELS[next]) { return; }
    state = next;
    dom.statusbar.setAttribute('data-state', next);
    dom.stateLabel.textContent = '状態：' + STATE_LABELS[next];
    if (next === 'done' || next === 'error') {
      finished = true;
      if (source) { source.close(); source = null; }
      setConnection('');
    }
    updateReply();
  }

  function appendEvent(ev) {
    const kind = typeof ev.kind === 'string' ? ev.kind : 'message';
    const li = el('li', { 'class': 'event', 'data-kind': kind });

    const head = el('div', { 'class': 'event-head' });
    head.appendChild(el('span', { 'class': 'kind' }, KIND_LABELS[kind] || kind));
    if (ev.actor) { head.appendChild(el('span', { 'class': 'actor' }, ev.actor)); }
    const time = el('time', { 'class': 'time' }, formatTime(ev.time));
    if (typeof ev.time === 'string') { time.setAttribute('datetime', ev.time); }
    head.appendChild(time);
    li.appendChild(head);

    if (ev.title) { li.appendChild(el('p', { 'class': 'event-title' }, ev.title)); }
    const text = kind === 'status' ? '状態：' + (STATE_LABELS[ev.text] || ev.text) : ev.text;
    if (text) { li.appendChild(el('p', { 'class': 'event-text' }, text)); }
    if (ev.detail) {
      // 長い内容は、最初は閉じておく
      const details = el('details');
      details.appendChild(el('summary', null, '詳しい内容を開く'));
      details.appendChild(el('pre', { tabindex: '0' }, ev.detail));
      li.appendChild(details);
    }
    dom.timeline.appendChild(li);
  }

  // 読み上げは、状態の変化・エージェントの発言・エラーだけにする（すべてを読むと追えなくなるため）
  function announce(ev) {
    let message = '';
    if (ev.kind === 'status') {
      message = '状態：' + (STATE_LABELS[ev.text] || ev.text);
    } else if (ev.kind === 'message') {
      message = (ev.actor || '') + 'の発言：' + String(ev.text || '').slice(0, 200);
    } else if (ev.kind === 'error') {
      message = 'エラー：' + String(ev.text || '').slice(0, 200);
    }
    if (message) { dom.live.textContent = message; }
  }

  function handleEvent(ev) {
    if (!ev || typeof ev.seq !== 'number' || ev.seq <= lastSeq) { return; } // 再接続で重なった分は捨てる
    lastSeq = ev.seq;
    const stick = isNearBottom(); // 一番下を見ているときだけ、自動で下へ送る
    appendEvent(ev);
    if (ev.kind === 'user' && ev.detail && !gotForm) {
      gotForm = true;
      dom.submitted.textContent = ev.detail;
    }
    if (ev.kind === 'status') { setState(ev.text); }
    announce(ev);
    if (stick) { window.scrollTo(0, document.documentElement.scrollHeight); }
  }

  // EventSource が自分では再接続しない閉じ方をしたとき（サーバーが誤りを返したときなど）
  async function probeAndRetry() {
    const controller = new AbortController();
    let status = 0;
    try {
      const res = await fetch(caseBase + '/events?after=' + lastSeq, { signal: controller.signal });
      status = res.status;
    } catch (e) {
      status = 0;
    }
    controller.abort();
    if (finished) { return; }
    if (status === 404) {
      finished = true;
      lost = true;
      setConnection('この案件は、サーバーに残っていません（サーバーが起動し直された可能性があります）。ページを読み込み直して、受付からやり直してください。');
      updateReply();
      return;
    }
    window.setTimeout(connect, RETRY_MS);
  }

  function connect() {
    if (finished) { return; }
    const current = new EventSource(caseBase + '/events' + (lastSeq > 0 ? '?after=' + lastSeq : ''));
    source = current;
    current.onopen = () => { setConnection(''); };
    current.onmessage = (message) => {
      let ev = null;
      try { ev = JSON.parse(message.data); } catch (e) { return; }
      handleEvent(ev);
    };
    current.onerror = () => {
      if (finished || source !== current) { return; }
      setConnection('接続が切れています。再接続しています…');
      if (current.readyState === EventSource.CLOSED) {
        current.close();
        source = null;
        probeAndRetry();
      }
      // CONNECTING のときは、EventSource が Last-Event-ID を付けて自動で再接続する
    };
  }

  function showProgress(base) {
    caseBase = base;
    dom.intake.hidden = true;
    dom.progress.hidden = false;
    setState('running');
    window.scrollTo(0, 0);
    dom.progressTitle.focus();
    connect();
  }

  async function sendReply() {
    if (replying) { return; }
    if (lost) { return; }
    if (state !== 'waiting') {
      setStatus(dom.replyStatus, REPLY_HELP[state] || '', 'warn');
      return;
    }
    const text = dom.replyInput.value.trim();
    if (!text) {
      setStatus(dom.replyStatus, '返信の内容を入力してください。', 'warn');
      dom.replyInput.focus();
      return;
    }
    replying = true;
    updateReply();
    setStatus(dom.replyStatus, '返信を送信しています…');
    try {
      await api(caseBase + '/messages', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: text })
      });
      dom.replyInput.value = '';
      setStatus(dom.replyStatus, '返信を送信しました。', 'ok');
      if (state === 'waiting') { setState('running'); } // 出来事が届くまでの間の二重送信を防ぐ
    } catch (e) {
      setStatus(dom.replyStatus, e.message, 'warn');
    } finally {
      replying = false;
      updateReply();
    }
  }

  // ------------------------------------------------------------ 起動

  function showMode(config) {
    const practice = config.mode === 'practice';
    dom.modeLabel.textContent = practice
      ? 'モード：練習（実際の解析は行いません）'
      : 'モード：解析' + (config.model ? '（モデル：' + config.model + '）' : '');
    dom.practiceBanner.hidden = !practice;
    dom.statePractice.hidden = !practice;
  }

  function showLoadError(message) {
    dom.intake.hidden = true;
    dom.modeLabel.textContent = '';
    dom.loadError.textContent = message + ' サーバーの状態を確認して、ページを読み込み直してください。';
    dom.loadError.hidden = false;
  }

  function bind() {
    dom.form.addEventListener('submit', onSubmit);
    dom.form.addEventListener('keydown', (event) => {
      // 1行の入力欄で Enter を押しても送信しない（変換の確定や押し間違いで送らないため）
      if (event.key === 'Enter' && event.target instanceof HTMLInputElement && event.target.type === 'text') {
        event.preventDefault();
      }
    });
    dom.form.addEventListener('input', onInputChanged);
    dom.form.addEventListener('change', onInputChanged);
    dom.fileInput.addEventListener('change', () => {
      addFiles(dom.fileInput.files);
      dom.fileInput.value = ''; // 同じファイルを選び直せるようにする
    });
    dom.btnIpBack.addEventListener('click', closeIpConfirm);
    dom.btnIpSend.addEventListener('click', () => {
      dom.ipConfirm.hidden = true;
      submitAll();
    });
    dom.ipConfirm.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') { closeIpConfirm(); }
    });
    dom.replyForm.addEventListener('submit', (event) => {
      event.preventDefault();
      sendReply();
    });
    dom.replyInput.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing) {
        event.preventDefault();
        sendReply();
      }
    });
  }

  async function init() {
    let config;
    let loaded;
    try {
      [config, loaded] = await Promise.all([api('/api/config'), api('/api/schema')]);
    } catch (e) {
      showLoadError(e.message);
      return;
    }
    if (!config || !isValidSchema(loaded)) {
      showLoadError('フォームの項目定義を読み込めませんでした。');
      return;
    }
    schema = loaded;
    showMode(config);
    renderForm();
    updateCount();
    updateReply();
    bind();
    dom.btnSubmit.disabled = false;
  }

  init();
})();
