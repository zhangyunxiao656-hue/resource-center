/* 免费资源中心 - 纯原生 JS, 无框架, 无外部引用.
   数据: /data/*.json (静态 JSON, 部署时由 data/ 提供)
   论坛: /api/threads (FastAPI 后端)
   安全: 用户内容一律用 textContent / createElement 渲染, 绝不用 innerHTML 插用户内容.
*/
(function () {
  'use strict';

  var SERVER_CATEGORIES = ['免费VPS', '免费容器/托管', '免费AI算力', '免费Shell', '抽奖/活动', '其他'];
  var FORUM_CATEGORIES = ['新人必看', '免费云服务器', '免费AI', '免费工具', '资源分享', '求助问答'];

  /* ---------- 小工具 ---------- */
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function linkEl(href, text) {
    var a = document.createElement('a');
    a.href = href; a.target = '_blank'; a.rel = 'noopener';
    a.textContent = text;
    return a;
  }
  function fmtTime(ts) {
    if (!ts) return '';
    var d = new Date(typeof ts === 'number' ? ts * 1000 : ts);
    if (isNaN(d.getTime())) return String(ts);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
  }
  function freeText(v) {
    if (v === true) return '免费';
    if (v === false) return null;
    if (typeof v === 'string' && v) return v;
    return null;
  }
  function statusBadge(status) {
    var b = el('span', 'badge', status || '待核实');
    if (status === '可用' || status === '在用') b.classList.add('badge-green');
    else if (status === '名额已满' || status === '待审核' || status === '待核实') b.classList.add('badge-yellow');
    else b.classList.add('badge-gray'); // 已停用 / 已下架
    return b;
  }
  function metaLine(text) { return el('p', 'meta', text); }
  function emptyMsg(container, text) {
    container.textContent = '';
    container.appendChild(el('p', 'empty', text));
  }
  function fetchJson(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status + ' ' + url);
      return r.json();
    });
  }
  function getToken() { try { return localStorage.getItem('rp_token') || ''; } catch (e) { return ''; } }
  function getUser() { try { return JSON.parse(localStorage.getItem('rp_user') || 'null'); } catch (e) { return null; } }
  function authHeaders(extra) {
    var h = { 'Content-Type': 'application/json' };
    var t = getToken();
    if (t) h['Authorization'] = 'Bearer ' + t;
    if (extra) Object.keys(extra).forEach(function (k) { h[k] = extra[k]; });
    return h;
  }
  function apiFetch(url, opts) {
    opts = opts || {};
    opts.headers = authHeaders(opts.headers);
    return fetch(url, opts).then(function (r) {
      if (!r.ok) return r.json().catch(function () { return {}; }).then(function (j) {
        throw new Error(j.detail || ('HTTP ' + r.status));
      });
      return r.json();
    });
  }
  function getAdminToken() { try { return sessionStorage.getItem('rp_admin_token') || ''; } catch (e) { return ''; } }
  function adminHeaders() {
    return { 'Content-Type': 'application/json', 'X-Admin-Token': getAdminToken() };
  }
  function apiAdmin(url, opts) {
    opts = opts || {};
    opts.headers = adminHeaders();
    return fetch(url, opts).then(function (r) {
      if (!r.ok) return r.json().catch(function () { return {}; }).then(function (j) {
        throw new Error(j.detail || ('HTTP ' + r.status));
      });
      return r.json();
    });
  }

  /* ---------- 标签页切换 ---------- */
  function showTab(name) {
    document.querySelectorAll('nav button').forEach(function (b) {
      b.classList.toggle('active', b.dataset.tab === name);
    });
    document.querySelectorAll('section.tab').forEach(function (s) {
      s.classList.toggle('active', s.id === 'tab-' + name);
    });
    if (name === 'forum') loadForumList();
    window.scrollTo(0, 0);
  }
  document.querySelectorAll('nav button').forEach(function (b) {
    b.addEventListener('click', function () { showTab(b.dataset.tab); });
  });
  document.querySelectorAll('[data-goto]').forEach(function (a) {
    a.addEventListener('click', function (e) { e.preventDefault(); showTab(a.dataset.goto); });
  });

  /* ---------- 卡片渲染 (全部用 DOM API, 不拼 HTML 字符串) ---------- */
  function serverCard(s) {
    var card = el('div', 'card');
    var h = el('h3', null, s.name || '未命名');
    card.appendChild(h);
    var tags = el('p');
    if (s.category) tags.appendChild(el('span', 'tag', s.category));
    tags.appendChild(statusBadge(s.status));
    card.appendChild(tags);
    if (s.specs) card.appendChild(el('p', null, '配置: ' + s.specs));
    var sFree = freeText(s.free);
    if (sFree) card.appendChild(el('p', null, '免费额度: ' + sFree));
    if (s.card) card.appendChild(el('p', null, '绑卡: ' + s.card));
    if (s.notes) card.appendChild(el('p', null, s.notes));
    var meta = el('p', 'meta');
    if (s.updated) meta.appendChild(document.createTextNode('更新: ' + s.updated + '  '));
    if (s.link) meta.appendChild(linkEl(s.link, '官网 / 详情 →'));
    card.appendChild(meta);
    return card;
  }

  function modelCard(m) {
    var card = el('div', 'card');
    card.appendChild(el('h3', null, m.name || '未命名'));
    var tags = el('p');
    if (m.provider) tags.appendChild(el('span', 'tag', m.provider));
    tags.appendChild(statusBadge(m.status));
    card.appendChild(tags);
    if (m.notes) card.appendChild(el('p', null, m.notes));
    var meta = el('p', 'meta');
    if (m.updated) meta.appendChild(document.createTextNode('更新: ' + m.updated + '  '));
    if (m.link) meta.appendChild(linkEl(m.link, '官网 / 详情 →'));
    card.appendChild(meta);
    return card;
  }

  function toolCard(t) {
    var card = el('div', 'card');
    card.appendChild(el('h3', null, t.name || '未命名'));
    var tags = el('p');
    if (t.category) tags.appendChild(el('span', 'tag', t.category));
    if (t.status) tags.appendChild(statusBadge(t.status));
    card.appendChild(tags);
    if (t.desc) card.appendChild(el('p', null, t.desc));
    var tFree = freeText(t.free);
    if (tFree) card.appendChild(el('p', null, '免费额度: ' + tFree));
    var meta = el('p', 'meta');
    if (t.updated) meta.appendChild(document.createTextNode('更新: ' + t.updated + '  '));
    if (t.link) meta.appendChild(linkEl(t.link, '官网 / 详情 →'));
    card.appendChild(meta);
    return card;
  }

  function tutorialCard(t) {
    var card = el('div', 'card');
    card.appendChild(el('h3', null, t.title || '未命名'));
    if (t.platform) card.appendChild(el('p', null, '平台: ' + t.platform));
    if (t.desc) card.appendChild(el('p', null, t.desc));
    var meta = el('p', 'meta');
    if (t.updated) meta.appendChild(document.createTextNode('更新: ' + t.updated + '  '));
    var url = t.url || (t.bv ? 'https://www.bilibili.com/video/' + t.bv + '/' : null);
    if (url) meta.appendChild(linkEl(url, '查看教程 →'));
    card.appendChild(meta);
    return card;
  }

  /* ---------- 首页: 站长推荐 (置顶 3-4 条) ---------- */
  function loadFeatured(servers) {
    var box = document.getElementById('featured');
    box.textContent = '';
    var picks = (servers || []).filter(function (s) { return s.status === '可用'; }).slice(0, 4);
    if (!picks.length) picks = (servers || []).slice(0, 4);
    if (!picks.length) { emptyMsg(box, '暂无推荐, 数据文件尚未放入 /data/。'); return; }
    picks.forEach(function (s) { box.appendChild(serverCard(s)); });
  }

  /* ---------- 免费云服务器 ---------- */
  var allServers = [];
  function renderServers() {
    var q = (document.getElementById('server-search').value || '').toLowerCase();
    var cat = document.getElementById('server-category').value;
    var st = document.getElementById('server-status').value;
    var box = document.getElementById('server-list');
    box.textContent = '';
    var list = allServers.filter(function (s) {
      if (cat && s.category !== cat) return false;
      if (st && s.status !== st) return false;
      if (q) {
        var hay = [s.name, s.category, s.specs, s.free, s.notes].join(' ').toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
    if (!list.length) { emptyMsg(box, '没有符合条件的服务器。'); return; }
    list.forEach(function (s) { box.appendChild(serverCard(s)); });
  }
  function fillSelect(selectId, values) {
    var sel = document.getElementById(selectId);
    values.forEach(function (v) {
      var o = document.createElement('option'); o.value = v; o.textContent = v; sel.appendChild(o);
    });
  }

  /* ---------- 免费AI模型 ---------- */
  var allModels = [];
  function renderModels() {
    var q = (document.getElementById('model-search').value || '').toLowerCase();
    var active = document.getElementById('model-active');
    var retired = document.getElementById('model-retired');
    active.textContent = ''; retired.textContent = '';
    var list = allModels.filter(function (m) {
      if (!q) return true;
      return [m.name, m.provider, m.notes].join(' ').toLowerCase().indexOf(q) !== -1;
    });
    var a = list.filter(function (m) { return m.status === '在用'; });
    var r = list.filter(function (m) { return m.status !== '在用'; });
    if (!a.length) emptyMsg(active, '暂无在用的模型。');
    a.forEach(function (m) { active.appendChild(modelCard(m)); });
    if (!r.length) emptyMsg(retired, '暂无已下架的模型。');
    r.forEach(function (m) { retired.appendChild(modelCard(m)); });
  }

  /* ---------- 免费工具 ---------- */
  var allTools = [];
  function renderTools() {
    var q = (document.getElementById('tool-search').value || '').toLowerCase();
    var cat = document.getElementById('tool-category').value;
    var box = document.getElementById('tool-list');
    box.textContent = '';
    var list = allTools.filter(function (t) {
      if (cat && t.category !== cat) return false;
      if (q && [t.name, t.category, t.desc].join(' ').toLowerCase().indexOf(q) === -1) return false;
      return true;
    });
    if (!list.length) { emptyMsg(box, '没有符合条件的工具。'); return; }
    list.forEach(function (t) { box.appendChild(toolCard(t)); });
  }

  /* ---------- 教程 ---------- */
  function loadTutorials() {
    var box = document.getElementById('tutorial-list');
    fetchJson('/data/tutorials.json').then(function (data) {
      box.textContent = '';
      if (!data.length) { emptyMsg(box, '暂无教程。'); return; }
      data.forEach(function (t) { box.appendChild(tutorialCard(t)); });
    }).catch(function () { emptyMsg(box, '教程数据加载失败, 请确认 /data/tutorials.json 已部署。'); });
  }

  /* ---------- 论坛 ---------- */
  var currentThreadId = null;
  function loadForumList() {
    var cat = document.getElementById('forum-category').value;
    var listBox = document.getElementById('forum-list');
    var detailBox = document.getElementById('forum-detail');
    detailBox.hidden = true; detailBox.textContent = '';
    document.getElementById('forum-reply-form').hidden = true;
    document.getElementById('forum-new-form').hidden = false;
    document.getElementById('forum-back').hidden = true;
    currentThreadId = null;
    listBox.textContent = '';
    listBox.appendChild(el('p', 'muted', '加载中……'));
    var url = '/api/threads' + (cat ? '?category=' + encodeURIComponent(cat) : '');
    fetchJson(url).then(function (threads) {
      listBox.textContent = '';
      if (!threads.length) { emptyMsg(listBox, '这个分类下暂无帖子, 来发第一帖吧。'); return; }
      // 按 category 分组显示
      var groups = {};
      threads.forEach(function (t) {
        (groups[t.category] = groups[t.category] || []).push(t);
      });
      Object.keys(groups).forEach(function (c) {
        listBox.appendChild(el('h3', null, c));
        groups[c].forEach(function (t) {
          var item = el('div', 'thread-item');
          item.appendChild(el('h3', null, t.title));
          item.appendChild(metaLine(t.author + ' · ' + fmtTime(t.created_at) + ' · ' + t.reply_count + ' 条回复'));
          item.addEventListener('click', function () { openThread(t.id); });
          listBox.appendChild(item);
        });
      });
    }).catch(function () { emptyMsg(listBox, '论坛加载失败, 请确认后端 /api/health 正常。'); });
  }
  function openThread(id) {
    currentThreadId = id;
    var listBox = document.getElementById('forum-list');
    var detailBox = document.getElementById('forum-detail');
    listBox.textContent = '';
    detailBox.hidden = false; detailBox.textContent = '';
    detailBox.appendChild(el('p', 'muted', '加载中……'));
    document.getElementById('forum-new-form').hidden = true;
    document.getElementById('forum-reply-form').hidden = false;
    document.getElementById('forum-back').hidden = false;
    fetchJson('/api/threads/' + id).then(function (t) {
      detailBox.textContent = '';
      var wrap = el('div', 'thread-detail');
      wrap.appendChild(el('h3', null, t.title));
      wrap.appendChild(metaLine(t.category + ' · ' + t.author + ' · ' + fmtTime(t.created_at)));
      wrap.appendChild(el('p', null, t.content));
      (t.replies || []).forEach(function (r) {
        var rep = el('div', 'reply');
        rep.appendChild(metaLine(r.author + ' · ' + fmtTime(r.created_at)));
        rep.appendChild(el('p', null, r.content));
        wrap.appendChild(rep);
      });
      if (!(t.replies || []).length) wrap.appendChild(el('p', 'muted', '暂无回复。'));
      detailBox.appendChild(wrap);
    }).catch(function () { emptyMsg(detailBox, '帖子加载失败。'); });
  }
  document.getElementById('forum-category').addEventListener('change', loadForumList);
  document.getElementById('forum-back').addEventListener('click', loadForumList);

  function showFormError(id, msg) {
    var p = document.getElementById(id);
    p.hidden = false; p.textContent = msg;
  }
  function hideFormError(id) { document.getElementById(id).hidden = true; }

  document.getElementById('forum-new-form').addEventListener('submit', function (e) {
    e.preventDefault();
    hideFormError('new-error');
    if (!getToken()) { showFormError('new-error', '请先登录后再发帖。'); return; }
    var payload = {
      category: document.getElementById('new-category').value,
      title: document.getElementById('new-title').value.trim(),
      content: document.getElementById('new-content').value.trim()
    };
    apiFetch('/api/threads', {
      method: 'POST', body: JSON.stringify(payload)
    }).then(function () {
      document.getElementById('new-title').value = '';
      document.getElementById('new-content').value = '';
      loadForumList();
    }).catch(function (err) { showFormError('new-error', '发布失败: ' + err.message); });
  });

  document.getElementById('forum-reply-form').addEventListener('submit', function (e) {
    e.preventDefault();
    if (!currentThreadId) return;
    hideFormError('reply-error');
    if (!getToken()) { showFormError('reply-error', '请先登录后再回帖。'); return; }
    var payload = {
      content: document.getElementById('reply-content').value.trim()
    };
    apiFetch('/api/threads/' + currentThreadId + '/replies', {
      method: 'POST', body: JSON.stringify(payload)
    }).then(function () {
      document.getElementById('reply-content').value = '';
      openThread(currentThreadId);
    }).catch(function (err) { showFormError('reply-error', '回复失败: ' + err.message); });
  });

  /* ---------- 注册 / 登录 / 邮箱验证 ---------- */
  function refreshAuthUI() {
    var u = getUser();
    var loggedIn = !!getToken() && !!u;
    document.getElementById('auth-logged-out').hidden = loggedIn;
    document.getElementById('auth-logged-in').hidden = !loggedIn;
    document.getElementById('auth-status').textContent = loggedIn ? '已登录: ' + u.username : '未登录';
    document.getElementById('auth-username').textContent = loggedIn ? u.username : '';
    var hint1 = document.getElementById('new-login-hint');
    var hint2 = document.getElementById('reply-login-hint');
    if (hint1) hint1.hidden = loggedIn;
    if (hint2) hint2.hidden = loggedIn;
  }
  function showAuth(which) {
    var box = document.getElementById('auth-forms');
    box.hidden = false;
    ['auth-register-form', 'auth-verify-form', 'auth-login-form'].forEach(function (id) {
      document.getElementById(id).hidden = (id !== which);
    });
    showTab('forum');
    box.scrollIntoView();
  }
  document.getElementById('btn-show-login').addEventListener('click', function () { showAuth('auth-login-form'); });
  document.getElementById('btn-show-register').addEventListener('click', function () { showAuth('auth-register-form'); });
  document.getElementById('btn-show-admin').addEventListener('click', function () {
    showTab('forum');
    document.getElementById('admin-panel').hidden = false;
    document.getElementById('admin-panel').scrollIntoView();
  });
  document.getElementById('btn-logout').addEventListener('click', function () {
    var t = getToken();
    if (t) fetch('/api/auth/logout', { method: 'POST', headers: { 'Authorization': 'Bearer ' + t } }).catch(function () {});
    try { localStorage.removeItem('rp_token'); localStorage.removeItem('rp_user'); } catch (e) {}
    refreshAuthUI();
  });
  document.getElementById('auth-register-form').addEventListener('submit', function (e) {
    e.preventDefault();
    hideFormError('reg-error');
    var email = document.getElementById('reg-email').value.trim();
    apiFetch('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        username: document.getElementById('reg-username').value.trim(),
        email: email,
        password: document.getElementById('reg-password').value
      })
    }).then(function (j) {
      var note = document.getElementById('reg-note');
      note.hidden = false;
      note.textContent = j.detail || '';
      document.getElementById('verify-email').value = email;
      showAuth('auth-verify-form');
    }).catch(function (err) { showFormError('reg-error', '注册失败: ' + err.message); });
  });
  document.getElementById('auth-verify-form').addEventListener('submit', function (e) {
    e.preventDefault();
    hideFormError('verify-error');
    apiFetch('/api/auth/verify', {
      method: 'POST',
      body: JSON.stringify({
        email: document.getElementById('verify-email').value.trim(),
        code: document.getElementById('verify-code').value.trim()
      })
    }).then(function () {
      document.getElementById('auth-forms').hidden = true;
      showAuth('auth-login-form');
    }).catch(function (err) { showFormError('verify-error', '验证失败: ' + err.message); });
  });
  document.getElementById('auth-login-form').addEventListener('submit', function (e) {
    e.preventDefault();
    hideFormError('login-error');
    var username = document.getElementById('login-username').value.trim();
    apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username: username, password: document.getElementById('login-password').value })
    }).then(function (j) {
      try {
        localStorage.setItem('rp_token', j.token);
        localStorage.setItem('rp_user', JSON.stringify({ username: j.username }));
      } catch (e) {}
      document.getElementById('auth-forms').hidden = true;
      refreshAuthUI();
    }).catch(function (err) { showFormError('login-error', '登录失败: ' + err.message); });
  });

  /* ---------- 管理后台 ---------- */
  function renderKV(box, obj) {
    box.textContent = '';
    var tbl = el('table', 'admin-table');
    Object.keys(obj).forEach(function (k) {
      var tr = document.createElement('tr');
      tr.appendChild(el('td', null, k));
      var v = obj[k];
      tr.appendChild(el('td', null, v === null || v === undefined ? '' : String(v)));
      tbl.appendChild(tr);
    });
    box.appendChild(tbl);
  }
  function renderUsers(users) {
    var box = document.getElementById('admin-users');
    box.textContent = '';
    if (!users.length) { emptyMsg(box, '没有符合条件的用户。'); return; }
    users.forEach(function (u) {
      var card = el('div', 'card admin-user');
      card.appendChild(el('h3', null, u.username + (u.is_banned ? ' [已封禁]' : '') + (u.is_verified ? '' : ' [未验证]')));
      renderKV(card, {
        id: u.id, 邮箱: u.email, 注册IP: (u.register_ip || '') + (u.register_xff ? ' (XFF ' + u.register_xff + ')' : ''),
        最近登录IP: (u.last_login_ip || '') + (u.last_login_xff ? ' (XFF ' + u.last_login_xff + ')' : ''),
        发帖: u.thread_count + ' / 回帖: ' + u.reply_count,
        注册时间: fmtTime(u.created_at)
      });
      var bar = el('div', 'toolbar');
      var bBan = el('button', 'ghost', u.is_banned ? '解封' : '封禁');
      bBan.addEventListener('click', function () {
        apiAdmin('/api/admin/users/' + u.id + (u.is_banned ? '/unban' : '/ban'), { method: 'POST' })
          .then(function () { loadAdminUsers(); })
          .catch(function (err) { showFormError('admin-error', err.message); });
      });
      bar.appendChild(bBan);
      if (!u.is_verified) {
        var bVer = el('button', 'ghost', '管理员核验邮箱');
        bVer.addEventListener('click', function () {
          apiAdmin('/api/admin/users/' + u.id + '/verify', { method: 'POST' })
            .then(function () { loadAdminUsers(); })
            .catch(function (err) { showFormError('admin-error', err.message); });
        });
        bar.appendChild(bVer);
      }
      var bDetail = el('button', 'ghost', '详情 (登录记录/发帖)');
      bDetail.addEventListener('click', function () {
        apiAdmin('/api/admin/users/' + u.id).then(function (d) {
          var pre = el('pre', 'admin-pre', JSON.stringify(d, null, 2));
          card.appendChild(pre);
        }).catch(function (err) { showFormError('admin-error', err.message); });
      });
      bar.appendChild(bDetail);
      card.appendChild(bar);
      box.appendChild(card);
    });
  }
  function loadAdminUsers() {
    hideFormError('admin-error');
    var q = document.getElementById('admin-user-search').value.trim();
    apiAdmin('/api/admin/users' + (q ? '?search=' + encodeURIComponent(q) : ''))
      .then(renderUsers)
      .catch(function (err) { showFormError('admin-error', '管理接口失败: ' + err.message); });
  }
  document.getElementById('admin-enter').addEventListener('click', function () {
    try { sessionStorage.setItem('rp_admin_token', document.getElementById('admin-token').value); } catch (e) {}
    document.getElementById('admin-body').hidden = false;
    loadAdminUsers();
  });
  document.getElementById('admin-exit').addEventListener('click', function () {
    try { sessionStorage.removeItem('rp_admin_token'); } catch (e) {}
    document.getElementById('admin-token').value = '';
    document.getElementById('admin-body').hidden = true;
    document.getElementById('admin-panel').hidden = true;
  });
  document.getElementById('admin-user-search-btn').addEventListener('click', loadAdminUsers);
  document.getElementById('admin-ip-btn').addEventListener('click', function () {
    hideFormError('admin-error');
    var ip = document.getElementById('admin-ip').value.trim();
    if (!ip) { showFormError('admin-error', '请先输入 IP。'); return; }
    apiAdmin('/api/admin/by-ip?ip=' + encodeURIComponent(ip)).then(function (d) {
      var box = document.getElementById('admin-ip-result');
      box.textContent = '';
      box.appendChild(el('pre', 'admin-pre', JSON.stringify(d, null, 2)));
    }).catch(function (err) { showFormError('admin-error', err.message); });
  });
  document.getElementById('admin-crawler-btn').addEventListener('click', function () {
    hideFormError('admin-error');
    apiAdmin('/api/admin/crawler-logs?limit=100').then(function (rows) {
      var box = document.getElementById('admin-crawlers');
      box.textContent = '';
      if (!rows.length) { emptyMsg(box, '暂无 AI 爬虫访问记录。'); return; }
      box.appendChild(el('pre', 'admin-pre', JSON.stringify(rows, null, 2)));
    }).catch(function (err) { showFormError('admin-error', err.message); });
  });
  document.getElementById('admin-log-btn').addEventListener('click', function () {
    hideFormError('admin-error');
    var ip = document.getElementById('admin-log-ip').value.trim();
    apiAdmin('/api/admin/access-logs?limit=100' + (ip ? '&ip=' + encodeURIComponent(ip) : '')).then(function (rows) {
      var box = document.getElementById('admin-logs');
      box.textContent = '';
      if (!rows.length) { emptyMsg(box, '暂无访问记录。'); return; }
      box.appendChild(el('pre', 'admin-pre', JSON.stringify(rows, null, 2)));
    }).catch(function (err) { showFormError('admin-error', err.message); });
  });

  /* ---------- 启动加载 ---------- */
  document.getElementById('server-search').addEventListener('input', renderServers);
  document.getElementById('server-category').addEventListener('change', renderServers);
  document.getElementById('server-status').addEventListener('change', renderServers);
  document.getElementById('model-search').addEventListener('input', renderModels);
  document.getElementById('tool-search').addEventListener('input', renderTools);
  document.getElementById('tool-category').addEventListener('change', renderTools);

  fillSelect('server-category', SERVER_CATEGORIES);

  fetchJson('/data/servers.json').then(function (data) {
    allServers = Array.isArray(data) ? data : [];
    loadFeatured(allServers);
    renderServers();
  }).catch(function () {
    emptyMsg(document.getElementById('featured'), '服务器数据加载失败, 请确认 /data/servers.json 已部署。');
    emptyMsg(document.getElementById('server-list'), '服务器数据加载失败, 请确认 /data/servers.json 已部署。');
  });

  fetchJson('/data/models.json').then(function (data) {
    allModels = Array.isArray(data) ? data : [];
    renderModels();
  }).catch(function () { emptyMsg(document.getElementById('model-active'), '模型数据加载失败, 请确认 /data/models.json 已部署。'); });

  fetchJson('/data/tools.json').then(function (data) {
    allTools = Array.isArray(data) ? data : [];
    var cats = [];
    allTools.forEach(function (t) { if (t.category && cats.indexOf(t.category) === -1) cats.push(t.category); });
    fillSelect('tool-category', cats);
    renderTools();
  }).catch(function () { emptyMsg(document.getElementById('tool-list'), '工具数据加载失败, 请确认 /data/tools.json 已部署。'); });

  loadTutorials();
  refreshAuthUI();
  // 启动时校验存量会话, 失效就清掉 (不阻塞页面)
  if (getToken()) {
    apiFetch('/api/auth/me').then(function (u) {
      try { localStorage.setItem('rp_user', JSON.stringify({ username: u.username })); } catch (e) {}
      refreshAuthUI();
    }).catch(function () {
      try { localStorage.removeItem('rp_token'); localStorage.removeItem('rp_user'); } catch (e) {}
      refreshAuthUI();
    });
  }
})();
