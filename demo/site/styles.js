// The stylesheet lives in JS so the "classes" mutation can rewrite class names
// in the CSS and the DOM together, the way CSS Modules or a new build hash would.
window.APP_CSS = `
:root { --accent: #2457d6; --accent-ink: #fff; --bg: #f4f5f7; --card: #fff; --ink: #1b1f24;
        --muted: #5d6670; --line: #d9dde3; --radius: 6px; --pad: 8px 14px; --fs: 14px; }
* { box-sizing: border-box; }
body { margin: 0; font: var(--fs)/1.4 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
       background: var(--bg); color: var(--ink); }
h1 { font-size: 20px; margin: 0 0 16px; }
.btn { display: inline-flex; align-items: center; gap: 6px; padding: var(--pad); border-radius: var(--radius);
       border: 1px solid var(--line); background: var(--card); color: var(--ink); font: inherit; cursor: pointer;
       white-space: nowrap; }
.btn-primary { background: var(--accent); border-color: var(--accent); color: var(--accent-ink); }
.btn-small { padding: 4px 10px; font-size: 12px; }
.btn-danger-ghost { color: #b42318; }
.field { display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; }
.field label { font-weight: 600; font-size: 12px; color: var(--muted); }
.input { padding: 8px 10px; border: 1px solid var(--line); border-radius: var(--radius); font: inherit; background: #fff; }
.error { color: #b42318; font-size: 13px; min-height: 18px; }
.login { max-width: 360px; margin: 80px auto; background: var(--card); padding: 28px; border-radius: 10px;
         border: 1px solid var(--line); }
.login-actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-top: 6px; }
.link { color: var(--accent); text-decoration: none; font-size: 13px; }
.topbar { display: flex; align-items: center; gap: 18px; padding: 10px 20px; background: #fff;
          border-bottom: 1px solid var(--line); }
.brand { font-weight: 700; }
.topnav { display: flex; gap: 4px; }
.nav-link { padding: 6px 10px; border-radius: var(--radius); color: var(--ink); text-decoration: none;
            background: none; border: 0; font: inherit; cursor: pointer; }
.nav-link.active { background: #e8edfb; color: var(--accent); }
.spacer { flex: 1; }
.muted { color: var(--muted); font-size: 13px; }
.user { position: relative; display: flex; align-items: center; gap: 10px; }
.dropdown-menu { position: absolute; right: 0; top: 40px; background: #fff; border: 1px solid var(--line);
                 border-radius: 8px; min-width: 200px; padding: 6px; display: flex; flex-direction: column;
                 box-shadow: 0 6px 24px rgba(0,0,0,.12); z-index: 5; }
.menu-item { padding: 8px 10px; color: var(--ink); text-decoration: none; border-radius: 6px; }
.menu-item:hover { background: var(--bg); }
.page { padding: 20px; max-width: 1000px; }
.toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.search { display: flex; gap: 6px; }
.search-input { width: 220px; }
.docs-search { display: flex; gap: 6px; }
.table { width: 100%; border-collapse: collapse; background: #fff; border: 1px solid var(--line); }
.table th, .table td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); }
.table th { font-size: 12px; color: var(--muted); }
.pill { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: #eef0f3; }
.pill-high { background: #fde8e7; color: #9b1c13; }
.row-actions { display: flex; gap: 6px; }
.modal-backdrop { position: fixed; inset: 0; background: rgba(15,20,30,.35); display: flex;
                  align-items: flex-start; justify-content: center; padding-top: 60px; }
.modal { width: 460px; background: #fff; border-radius: 10px; padding: 22px; }
.modal h2 { margin: 0 0 14px; font-size: 18px; }
.modal-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
.cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.card { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 16px; }
.card b { font-size: 24px; display: block; }
.banner { background: #fff4ce; padding: 10px 20px; border-bottom: 1px solid #f0d878; font-size: 13px; }
.theme-b { --accent: #0f7b5f; --radius: 14px; --pad: 10px 18px; --fs: 15px; }
.theme-b .btn { text-transform: uppercase; letter-spacing: .04em; font-weight: 600; }
.layout-b .shell { display: grid; grid-template-columns: 220px 1fr; }
.layout-b .topbar { flex-direction: column; align-items: stretch; min-height: 100vh; border-right: 1px solid var(--line);
                    border-bottom: 0; }
.layout-b .topnav { flex-direction: column; }
.layout-b .docs-search { flex-direction: column; }
.layout-b .user { flex-direction: column; align-items: flex-start; }
.layout-b .dropdown-menu { left: 0; right: auto; }
`;
