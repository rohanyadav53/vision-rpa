// Fieldline Desk: a small helpdesk app used as the benchmark target.
//
// Open index.html?m=ids,classes,... to apply mutations, the kinds of change that
// break real test suites. The page renders the same app with those changes made.
//
// window.__bench is the benchmark's answer key. It maps an element to its
// logical identity ("signin", "archive-1042", ...) through a WeakMap, so the
// identity never appears in the DOM. The engine in vrpa/ never calls it; only
// bench/run.py does, to grade which element the engine acted on.
(function () {
  'use strict';

  const ALL = ['ids', 'classes', 'testids', 'wrap', 'reorder', 'relabel', 'restyle',
               'tagswap', 'shadow', 'decoy', 'layout'];
  const params = new URLSearchParams(location.search);
  const M = new Set((params.get('m') || '').split(',').map(s => s.trim()).filter(Boolean));
  if (M.has('all')) ALL.forEach(m => M.add(m));
  const on = m => M.has(m);

  // Deterministic hash, so a mutated build looks the same on every load.
  function hsh(s) {
    let h = 5381;
    const t = 'fieldline:' + s;
    for (let i = 0; i < t.length; i++) h = ((h * 33) ^ t.charCodeAt(i)) >>> 0;
    return h.toString(36);
  }
  const cls = n => (on('classes') ? '_' + hsh(n).slice(0, 6) : n);   // CSS-modules style
  const idm = n => (on('ids') ? ':r' + hsh(n).slice(0, 4) + ':' : n); // React useId style

  const LABELS = {
    'Sign in': 'Log in', 'Sign in to Fieldline Desk': 'Welcome back', 'Username': 'Email or username',
    'Forgot password?': 'Trouble signing in?', 'Tickets': 'Requests', 'Dashboard': 'Home',
    'Reports': 'Analytics', 'New ticket': 'Create request', 'Create ticket': 'Submit request',
    'Archive': 'Move to archive', 'Search': 'Find', 'Search tickets…': 'Find requests…',
    'Search tickets': 'Find requests', 'Sign out': 'Log out', 'Account': 'Profile', 'Title': 'Subject',
    'Priority': 'Urgency', 'Description': 'Details', 'Cancel': 'Discard', 'View': 'Open',
    'Settings': 'Preferences', 'Status': 'State',
  };
  const t = s => (on('relabel') && LABELS[s] ? LABELS[s] : s);

  const oracle = new WeakMap();

  // Tiny element factory. Every mutation that changes attributes or tags happens here.
  function h(tag, props, ...kids) {
    props = Object.assign({}, props || {});
    if (on('tagswap')) {
      if (tag === 'button') {
        tag = 'div';
        props.role = props.role || 'button';
        props.tabindex = '0';
        props._keyboard = true;
        delete props.type;
      } else if (tag === 'a' && props.navlink) {
        tag = 'button';
        props.type = 'button';
        delete props.href;
      }
    }
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === 'cls') el.className = v.split(/\s+/).filter(Boolean).map(cls).join(' ');
      else if (k === 'id') el.id = idm(v);
      else if (k === 'for') el.htmlFor = idm(v);
      else if (k === 'aria-labelledby') el.setAttribute(k, idm(v));
      else if (k === 'testid') { if (!on('testids')) el.setAttribute('data-testid', v); }
      else if (k === 'bench') oracle.set(el, v);
      else if (k === 'navlink') { /* marker only */ }
      else if (k === '_keyboard') {
        el.addEventListener('keydown', e => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.click(); }
        });
      } else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'value') el.value = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  const TICKETS = [
    { id: 1041, title: 'VPN drops every hour', priority: 'Medium', status: 'Open' },
    { id: 1042, title: 'Printer on 3F jammed', priority: 'High', status: 'Open' },
    { id: 1043, title: 'New laptop for onboarding', priority: 'Low', status: 'Open' },
    { id: 1044, title: 'Password reset loop', priority: 'High', status: 'Pending' },
    { id: 1045, title: 'Projector cable missing', priority: 'Low', status: 'Open' },
  ];
  const blankDraft = () => ({ title: '', priority: 'Medium', desc: '' });
  const S = {
    user: null, login: { u: '', p: '' }, tickets: TICKETS.map(x => Object.assign({}, x)),
    nextId: 1046, menuOpen: false, draft: blankDraft(), drafts: 0, searchDraft: '',
  };
  const PRIO = { Low: 1, Medium: 2, High: 3 };

  function route() {
    const raw = location.hash.replace(/^#/, '') || '/login';
    const [path, qs] = raw.split('?');
    return { path, q: new URLSearchParams(qs || '').get('q') || '' };
  }
  function go(path) {
    if (location.hash === '#' + path) render();
    else location.hash = '#' + path;
  }

  function toast(msg) {
    let el = document.getElementById('toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'toast';
      el.setAttribute('role', 'status');
      el.style.cssText = 'position:fixed;right:20px;bottom:20px;background:#1b1f24;color:#fff;' +
                         'padding:10px 14px;border-radius:8px;font:13px/1.4 sans-serif';
      document.body.append(el);
    }
    el.textContent = msg;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.remove(), 5000);
  }

  function field(id, label, control) {
    return h('div', { cls: 'field' }, h('label', { for: id }, label), control);
  }

  function viewLogin() {
    const user = h('input', {
      id: 'username', name: 'username', cls: 'input', type: 'text', autocomplete: 'username',
      placeholder: 'you@company.com', testid: 'login-username', bench: 'username', value: S.login.u,
      oninput: e => { S.login.u = e.target.value; },
    });
    const pass = h('input', {
      id: 'password', name: 'password', cls: 'input', type: 'password', autocomplete: 'current-password',
      testid: 'login-password', bench: 'password', value: S.login.p,
      oninput: e => { S.login.p = e.target.value; },
    });
    const err = h('div', { cls: 'error', role: 'alert' });
    const submit = () => {
      if (S.login.u.trim() && S.login.p) {
        S.user = S.login.u.trim();
        S.login = { u: '', p: '' };
        go('/dashboard');
      } else {
        err.textContent = 'Enter your username and password.';
      }
    };
    const signIn = h('button', {
      id: 'login-btn', cls: 'btn btn-primary', type: 'submit', testid: 'login-submit', bench: 'signin',
      onclick: e => { e.preventDefault(); submit(); },
    }, t('Sign in'));
    const forgot = h('a', { cls: 'link', href: '#/forgot' }, t('Forgot password?'));
    const actions = on('reorder') ? [forgot, signIn] : [signIn, forgot];
    if (on('decoy')) {
      actions.splice(actions.indexOf(signIn) + 1, 0, h('button', {
        cls: 'btn', type: 'button',
        onclick: e => { e.preventDefault(); err.textContent = 'SSO is not configured for this workspace.'; },
      }, 'Sign in with SSO'));
    }
    return h('form', { cls: 'login', onsubmit: e => { e.preventDefault(); submit(); } },
      h('h1', {}, t('Sign in to Fieldline Desk')),
      field('username', t('Username'), user),
      field('password', t('Password'), pass),
      err,
      h('div', { cls: 'login-actions' }, actions));
  }

  function viewShell(content, active) {
    const links = [['Dashboard', '/dashboard', 'nav-dashboard'], ['Tickets', '/tickets', 'nav-tickets'],
                   ['Reports', '/reports', 'nav-reports']];
    if (on('reorder')) links.push(links.shift()); // Tickets, Reports, Dashboard
    const nav = h('nav', { cls: 'topnav', 'aria-label': 'Main' }, links.map(([label, path, b]) =>
      h('a', {
        cls: 'nav-link' + (active === path ? ' active' : ''), href: '#' + path, navlink: true, bench: b,
        onclick: e => { e.preventDefault(); S.menuOpen = false; go(path); },
      }, t(label))));

    const menuBtn = h('button', {
      id: 'user-menu-btn', cls: 'btn btn-small', type: 'button', 'aria-haspopup': 'menu',
      'aria-expanded': String(S.menuOpen), bench: 'menu-btn',
      onclick: () => { S.menuOpen = !S.menuOpen; render(); },
    }, t('Account'), ' ▾');
    let items = [
      h('a', { cls: 'menu-item', href: '#/settings', role: 'menuitem' }, t('Settings')),
      h('a', {
        cls: 'menu-item signout', href: '#/login', role: 'menuitem', bench: 'signout',
        onclick: e => { e.preventDefault(); S.user = null; S.menuOpen = false; go('/login'); },
      }, t('Sign out')),
    ];
    if (on('reorder')) items.reverse();
    if (on('decoy')) {
      items.push(h('a', {
        cls: 'menu-item', href: '#/login', role: 'menuitem',
        onclick: e => { e.preventDefault(); S.menuOpen = false; toast('Signed out 3 other devices'); render(); },
      }, t('Sign out') + ' of all devices'));
    }
    const menu = S.menuOpen ? h('div', { cls: 'dropdown-menu', role: 'menu' }, items) : null;

    let docs = null;
    if (on('decoy')) {
      const q = h('input', { cls: 'input', type: 'search', placeholder: 'Search docs…', 'aria-label': 'Search docs' });
      docs = h('form', { cls: 'docs-search', onsubmit: e => { e.preventDefault(); toast('No docs found'); } },
        q, h('button', { cls: 'btn', type: 'submit', onclick: e => { e.preventDefault(); toast('No docs found'); } }, t('Search')));
    }

    const top = h('header', { cls: 'topbar' },
      h('div', { cls: 'brand' }, 'Fieldline Desk'), nav, docs, h('div', { cls: 'spacer' }),
      h('div', { cls: 'user' }, h('span', { cls: 'muted' }, S.user || ''), menuBtn, menu));
    return h('div', { cls: 'shell' }, top, h('main', { cls: 'page' }, content));
  }

  function viewDashboard() {
    const open = S.tickets.filter(x => x.status === 'Open').length;
    const high = S.tickets.filter(x => x.priority === 'High' && x.status !== 'Archived').length;
    const archived = S.tickets.filter(x => x.status === 'Archived').length;
    return [h('h1', {}, t('Dashboard')), h('div', { cls: 'cards' },
      h('div', { cls: 'card' }, h('b', {}, open), 'Open tickets'),
      h('div', { cls: 'card' }, h('b', {}, high), 'High priority'),
      h('div', { cls: 'card' }, h('b', {}, archived), 'Archived'))];
  }

  function viewTickets(q) {
    const input = h('input', {
      cls: 'input search-input', type: 'search', name: 'q', placeholder: t('Search tickets…'),
      'aria-label': t('Search tickets'), value: q || S.searchDraft, bench: 'search-input',
    });
    const doSearch = () => go('/tickets?q=' + encodeURIComponent(input.value.trim()));
    const searchForm = h('form', { cls: 'search', role: 'search', onsubmit: e => { e.preventDefault(); doSearch(); } },
      input,
      h('button', { cls: 'btn', type: 'submit', bench: 'search-btn', onclick: e => { e.preventDefault(); doSearch(); } }, t('Search')));
    const newBtn = h('button', {
      cls: 'btn btn-primary btn-new', type: 'button', testid: 'new-ticket', bench: 'new-ticket',
      onclick: () => go('/tickets/new'),
    }, '+ ', t('New ticket'));
    const archiveAll = on('decoy') ? h('button', {
      cls: 'btn btn-danger-ghost', type: 'button',
      onclick: () => { S.tickets.forEach(x => { x.status = 'Archived'; }); toast('Archived all tickets'); render(); },
    }, t('Archive') + ' all') : null;

    let rows = S.tickets.filter(x => !q || (x.title + ' TCK-' + x.id).toLowerCase().includes(q.toLowerCase()));
    if (on('reorder')) rows = rows.slice().sort((a, b) => PRIO[b.priority] - PRIO[a.priority] || a.title.localeCompare(b.title));

    const table = h('table', { cls: 'table' },
      h('thead', {}, h('tr', {}, ['ID', 'Title', 'Priority', 'Status', ''].map(c => h('th', {}, c ? t(c) : '')))),
      h('tbody', {}, rows.map(x => h('tr', { id: 'row-' + x.id },
        h('td', {}, 'TCK-' + x.id),
        h('td', {}, x.title),
        h('td', {}, h('span', { cls: 'pill' + (x.priority === 'High' ? ' pill-high' : '') }, x.priority)),
        h('td', { cls: 'status' }, x.status),
        h('td', {}, h('div', { cls: 'row-actions' },
          h('button', { cls: 'btn btn-small btn-view', type: 'button', onclick: () => toast('TCK-' + x.id + ': ' + x.title) }, t('View')),
          x.status === 'Archived' ? null : h('button', {
            cls: 'btn btn-small btn-archive', type: 'button', bench: 'archive-' + x.id,
            onclick: () => { x.status = 'Archived'; toast('TCK-' + x.id + ' archived'); render(); },
          }, t('Archive'))))))));

    return [h('h1', {}, t('Tickets')), h('div', { cls: 'toolbar' }, newBtn, h('div', { cls: 'spacer' }), archiveAll, searchForm), table];
  }

  function viewNewTicket() {
    const d = S.draft;
    const title = h('input', {
      id: 't-title', name: 'title', cls: 'input', type: 'text', value: d.title, bench: 'title',
      oninput: e => { d.title = e.target.value; },
    });
    const prio = h('select', {
      id: 't-priority', name: 'priority', cls: 'input', bench: 'priority',
      onchange: e => { d.priority = e.target.value; },
    }, ['Low', 'Medium', 'High'].map(p => h('option', { value: p, selected: p === d.priority }, p)));
    const desc = h('textarea', {
      id: 't-desc', name: 'description', cls: 'input', rows: '4', bench: 'desc',
      oninput: e => { d.desc = e.target.value; },
    }, d.desc);
    const err = h('div', { cls: 'error', role: 'alert' });
    const create = () => {
      if (!d.title.trim()) { err.textContent = 'Title is required.'; return; }
      const id = S.nextId++;
      S.tickets.push({ id, title: d.title.trim(), priority: d.priority, status: 'Open' });
      S.draft = blankDraft();
      toast('Created TCK-' + id);
      go('/tickets');
    };
    const cancel = h('button', { cls: 'btn', type: 'button', onclick: () => go('/tickets') }, t('Cancel'));
    const submit = h('button', {
      cls: 'btn btn-primary', type: 'submit', bench: 'create',
      onclick: e => { e.preventDefault(); create(); },
    }, t('Create ticket'));
    const buttons = on('reorder') ? [submit, cancel] : [cancel, submit];
    if (on('decoy')) {
      buttons.splice(buttons.length - 1, 0, h('button', {
        cls: 'btn', type: 'button', onclick: () => { S.drafts++; toast('Draft saved'); },
      }, 'Save draft'));
    }
    let fields = [field('t-title', t('Title'), title), field('t-priority', t('Priority'), prio),
                  field('t-desc', t('Description'), desc)];
    if (on('reorder')) fields = [fields[1], fields[0], fields[2]];

    const form = h('form', {
      cls: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'nt-heading',
      onsubmit: e => { e.preventDefault(); create(); },
    }, h('h2', { id: 'nt-heading' }, t('New ticket')), fields, err, h('div', { cls: 'modal-actions' }, buttons));

    const backdrop = h('div', { cls: 'modal-backdrop' });
    if (on('shadow')) {
      const host = h('div', { cls: 'dialog-host' });
      const root = host.attachShadow({ mode: 'open' });
      const style = document.createElement('style');
      style.textContent = document.getElementById('app-css').textContent;
      root.append(style, form);
      backdrop.append(host);
    } else {
      backdrop.append(form);
    }
    return backdrop;
  }

  // Structural mutation applied after each render: wrap controls in extra
  // display:contents elements, as a component-library upgrade often does.
  function postRender(root) {
    if (!on('wrap')) return;
    const roots = [root];
    root.querySelectorAll('*').forEach(el => { if (el.shadowRoot) roots.push(el.shadowRoot); });
    for (const r of roots) {
      r.querySelectorAll('button, input, select, textarea, a, [role=button]').forEach(el => {
        const outer = document.createElement('div');
        const inner = document.createElement('span');
        outer.style.display = 'contents';
        inner.style.display = 'contents';
        el.replaceWith(outer);
        outer.append(inner);
        inner.append(el);
      });
    }
  }

  function render() {
    const { path, q } = route();
    if (!S.user && path !== '/login' && path !== '/forgot') { go('/login'); return; }
    const root = document.getElementById('root');
    root.replaceChildren();
    let view;
    if (path === '/login') view = viewLogin();
    else if (path === '/forgot') view = h('div', { cls: 'login' }, h('h1', {}, 'Reset password'), h('a', { cls: 'link', href: '#/login' }, 'Back'));
    else {
      let content;
      const active = path.startsWith('/tickets') ? '/tickets' : path;
      if (path === '/dashboard') content = viewDashboard();
      else if (path.startsWith('/tickets')) {
        content = viewTickets(q);
        if (path === '/tickets/new') content.push(viewNewTicket());
      } else if (path === '/reports') content = [h('h1', {}, t('Reports')), h('p', {}, 'Weekly volume: 38 tickets.')];
      else content = [h('h1', {}, 'Not found')];
      view = viewShell(content, active);
    }
    if (on('layout')) root.append(h('div', { cls: 'banner', role: 'status' }, 'Scheduled maintenance: Saturday 02:00–04:00 UTC.'));
    root.append(view);
    postRender(root);
  }

  const css = on('classes') ? window.APP_CSS.replace(/\.([a-zA-Z][\w-]*)/g, (_, n) => '.' + cls(n)) : window.APP_CSS;
  document.getElementById('app-css').textContent = css;
  document.body.className = [on('restyle') && cls('theme-b'), on('layout') && cls('layout-b')].filter(Boolean).join(' ');
  window.addEventListener('hashchange', render);

  window.__bench = {
    mutations: [...M],
    idOf(el) {
      let n = el;
      while (n) {
        if (oracle.has(n)) return oracle.get(n);
        n = n.parentElement || (n.parentNode && n.parentNode.host) || null;
      }
      return null;
    },
    // Jump straight to a state so each benchmark step can be tested on its own.
    setup(st) {
      st = st || {};
      S.user = st.user === undefined ? 'qa.lead' : st.user;
      S.menuOpen = !!st.menuOpen;
      S.login = Object.assign({ u: '', p: '' }, st.login || {});
      S.draft = Object.assign(blankDraft(), st.draft || {});
      S.searchDraft = st.search || '';
      history.replaceState(null, '', '#' + (st.path || '/login'));
      render();
    },
    ticket(id) { return Object.assign({}, S.tickets.find(x => x.id === id) || {}); },
    tickets() { return S.tickets.map(x => Object.assign({}, x)); },
    drafts() { return S.drafts; },
  };

  if (!location.hash) history.replaceState(null, '', '#/login');
  render();
})();
