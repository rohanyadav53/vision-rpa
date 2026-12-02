// Installed into the page by vrpa.agent.PageAgent. Collects candidate elements,
// computes element fingerprints and proposes selectors. It reads only what any
// page exposes (DOM, accessibility attributes, layout); it never calls page code.
(() => {
  if (window.__vrpa && window.__vrpa.version === 1) return;

  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const parentOf = n => n.parentElement || (n.parentNode && n.parentNode.host) || null;
  const clip = (s, n) => (s.length > n ? s.slice(0, n) : s);

  const INTERACTIVE = [
    'a[href]', 'button', 'input:not([type=hidden])', 'select', 'textarea', 'summary',
    '[role=button]', '[role=link]', '[role=menuitem]', '[role=tab]', '[role=checkbox]', '[role=radio]',
    '[role=option]', '[role=combobox]', '[role=textbox]', '[role=searchbox]', '[role=switch]',
    '[tabindex]:not([tabindex="-1"])', '[onclick]', '[contenteditable=""]', '[contenteditable=true]',
  ].join(',');
  const TEXT_INPUT_TYPES = new Set(['', 'text', 'search', 'email', 'password', 'tel', 'url', 'number',
                                     'date', 'datetime-local', 'month', 'time', 'week']);
  const TEST_ID_ATTRS = ['data-testid', 'data-test-id', 'data-test', 'data-qa', 'data-cy'];

  function* allElements(root) {
    for (const el of root.querySelectorAll('*')) {
      yield el;
      if (el.shadowRoot) yield* allElements(el.shadowRoot);
    }
  }

  function isVisible(el) {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const st = getComputedStyle(el);
    return st.visibility !== 'hidden' && st.display !== 'none' && Number(st.opacity) > 0;
  }

  function implicitRole(el) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'button' || tag === 'summary') return 'button';
    if (tag === 'a' && el.hasAttribute('href')) return 'link';
    if (tag === 'select') return el.multiple ? 'listbox' : 'combobox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      if (['button', 'submit', 'reset', 'image'].includes(type)) return 'button';
      if (type === 'checkbox') return 'checkbox';
      if (type === 'radio') return 'radio';
      if (type === 'search') return 'searchbox';
      return 'textbox';
    }
    return '';
  }

  function kindOf(el, role) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'select' || (role === 'combobox' && tag !== 'input') || role === 'listbox') return 'select';
    if (tag === 'input' && (type === 'checkbox' || type === 'radio')) return 'toggle';
    if (tag === 'textarea' || (tag === 'input' && TEXT_INPUT_TYPES.has(type)) || el.isContentEditable ||
        role === 'textbox' || role === 'searchbox') return 'text';
    return 'click';
  }

  function ownText(el) {
    const tag = el.tagName.toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return '';
    return clip(norm(el.innerText !== undefined ? el.innerText : el.textContent), 100);
  }

  function labelText(el) {
    let t = '';
    if (el.labels && el.labels.length) t = [...el.labels].map(l => norm(l.textContent)).join(' ');
    const ids = el.getAttribute('aria-labelledby');
    if (!t && ids) {
      const root = el.getRootNode();
      t = ids.split(/\s+/).map(id => {
        const n = root.getElementById ? root.getElementById(id) : null;
        return n ? norm(n.textContent) : '';
      }).join(' ');
    }
    if (!t) { const l = el.closest('label'); if (l) t = norm(l.textContent); }
    return clip(norm(t), 100);
  }

  function accName(el, text, label) {
    const tag = el.tagName.toLowerCase();
    return norm(el.getAttribute('aria-label')) || label || text ||
      norm(el.getAttribute('placeholder')) || norm(el.getAttribute('title')) || norm(el.getAttribute('alt')) ||
      (tag === 'input' && ['button', 'submit', 'reset'].includes(el.type) ? norm(el.value) : '');
  }

  // Text of the structural container the element sits in (table row, list
  // item, form, nav, menu, dialog). This is what tells the "Archive" button in
  // one row from the same button in the next. Falls back to the nearest
  // ancestor that has more text than the element itself.
  const CONTAINERS = 'tr, li, [role=row], [role=listitem], article, form, fieldset, nav, dialog, [role=dialog], ' +
                     '[role=menu], [role=toolbar], [role=search], [role=group], header, section';
  const textOf = n => norm(n.innerText !== undefined ? n.innerText : n.textContent);
  function contextOf(el, own) {
    let fallback = null;
    let p = parentOf(el);
    for (let depth = 0; p && depth < 12; depth++, p = parentOf(p)) {
      if (p.nodeType !== 1 || !p.matches) continue;
      const t = textOf(p);
      if (t.length <= own.length + 2) continue;
      if (!fallback) fallback = { text: clip(t, 200), tag: p.tagName.toLowerCase() };
      if (p.matches(CONTAINERS)) return { text: clip(t, 200), tag: p.tagName.toLowerCase() };
    }
    return fallback || { text: '', tag: '' };
  }

  function ancestry(el) {
    const out = [];
    let p = parentOf(el);
    while (p && out.length < 5 && p.tagName) {
      const st = getComputedStyle(p);
      if (st.display !== 'contents') out.push(p.tagName.toLowerCase());
      p = parentOf(p);
    }
    return out;
  }

  function testIdOf(el) {
    for (const a of TEST_ID_ATTRS) if (el.hasAttribute(a)) return el.getAttribute(a);
    return '';
  }

  function fingerprint(el) {
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || implicitRole(el);
    const text = ownText(el);
    const label = labelText(el);
    const ctx = contextOf(el, text || label);
    const r = el.getBoundingClientRect();
    const href = el.getAttribute('href') || '';
    return {
      tag, role, kind: kindOf(el, role),
      id: el.id || '',
      classes: [...el.classList],
      testid: testIdOf(el),
      name: el.getAttribute('name') || '',
      type: (el.getAttribute('type') || '').toLowerCase(),
      aria_label: norm(el.getAttribute('aria-label')),
      placeholder: norm(el.getAttribute('placeholder')),
      title: norm(el.getAttribute('title')),
      href,
      text, label,
      acc_name: clip(accName(el, text, label), 100),
      context: ctx.text, context_tag: ctx.tag,
      ancestry: ancestry(el),
      in_shadow: el.getRootNode() instanceof ShadowRoot,
      bbox: { x: r.left, y: r.top, w: r.width, h: r.height },
      viewport: { w: window.innerWidth, h: window.innerHeight },
    };
  }

  function collect(opts) {
    const kinds = (opts && opts.kinds) || null;
    const els = [];
    const fps = [];
    for (const el of allElements(document)) {
      if (!el.matches(INTERACTIVE) || !isVisible(el)) continue;
      const fp = fingerprint(el);
      if (kinds && !kinds.includes(fp.kind)) continue;
      fp.index = els.length;
      els.push(el);
      fps.push(fp);
    }
    window.__vrpa.cands = els;
    return fps;
  }

  const q = v => '"' + String(v).replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"';
  const looksGenerated = id => /^:|[:_-][a-z0-9]{4,}:?$/i.test(id) && /\d/.test(id);

  function cssPath(el) {
    if (el.getRootNode() !== document) return '';
    const parts = [];
    let n = el;
    while (n && n.nodeType === 1 && n !== document.documentElement) {
      const tag = n.tagName.toLowerCase();
      const parent = n.parentElement;
      if (!parent) break;
      const same = [...parent.children].filter(c => c.tagName === n.tagName);
      parts.unshift(same.length > 1 ? `${tag}:nth-of-type(${same.indexOf(n) + 1})` : tag);
      n = parent;
    }
    return parts.join(' > ');
  }

  // Selector proposals, most durable first. Python keeps the first one that
  // matches exactly one element and that element is this one.
  function selectorsFor(el) {
    const fp = fingerprint(el);
    const tag = fp.tag;
    const out = [];
    const add = s => { if (s && !out.includes(s)) out.push(s); };
    if (fp.testid) {
      for (const a of TEST_ID_ATTRS) if (el.hasAttribute(a)) { add(`[${a}=${q(fp.testid)}]`); break; }
    }
    if (fp.name) add(`${tag}[name=${q(fp.name)}]`);
    if (fp.aria_label) add(`${tag}[aria-label=${q(fp.aria_label)}]`);
    if (fp.id && !looksGenerated(fp.id)) add('#' + CSS.escape(fp.id));
    const roleName = fp.acc_name && fp.acc_name.length <= 60 ? fp.acc_name : '';
    if (fp.role && roleName) add(`role=${fp.role}[name=${q(roleName)}]`);
    if (fp.placeholder) add(`${tag}[placeholder=${q(fp.placeholder)}]`);
    if (fp.role && roleName && fp.context_tag) {
      const own = new Set(roleName.toLowerCase().split(/\s+/));
      const words = fp.context.split(/\s+/).filter(w => w.length > 2 && !own.has(w.toLowerCase()));
      const distinct = words.filter(w => /\d/.test(w)).concat(words.filter(w => !/\d/.test(w)));
      for (const w of distinct.slice(0, 4)) add(`${fp.context_tag}:has-text(${q(w)}) >> role=${fp.role}[name=${q(roleName)}]`);
    }
    if (fp.id) add('#' + CSS.escape(fp.id));
    add(cssPath(el));
    return out;
  }

  window.__vrpa = {
    version: 1,
    cands: [],
    acted: null,
    collect,
    fingerprint,
    selectorsFor,
    candidate: i => window.__vrpa.cands[i],
  };
})();
