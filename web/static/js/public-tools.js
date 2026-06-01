/* UzbekMorph — umumiy frontend yordamchilari */
window.UM = window.UM || {};

UM.KIND = {
  prefix:       { bg:'#eef2ff', text:'#4f46e5', border:'#c7d2fe', lbl:'Prefiks' },
  stem:         { bg:'#ecfdf5', text:'#059669', border:'#a7f3d0', lbl:"O'zak" },
  derivational: { bg:'#fffbeb', text:'#d97706', border:'#fde68a', lbl:"So'z yasovchi" },
  plural:       { bg:'#eff6ff', text:'#2563eb', border:'#bfdbfe', lbl:"Ko'plik" },
  possessive:   { bg:'#f5f3ff', text:'#7c3aed', border:'#ddd6fe', lbl:'Egalik' },
  case:         { bg:'#fef2f2', text:'#dc2626', border:'#fecaca', lbl:'Kelishik' },
  other:        { bg:'#f1f5f9', text:'#475569', border:'#e2e8f0', lbl:"Qo'shimcha" },
};

UM.POS = {
  noun: { bg:'#ecfdf5', text:'#059669', border:'#a7f3d0' },
  verb: { bg:'#eef2ff', text:'#4f46e5', border:'#c7d2fe' },
  adj:  { bg:'#fffbeb', text:'#d97706', border:'#fde68a' },
  stem: { bg:'#f1f5f9', text:'#475569', border:'#e2e8f0' },
};

UM.csrf = () => document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1] || '';
UM.pct = v => (v * 100).toFixed(1) + '%';
UM.escapeHtml = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

UM.segBadge = (s) => {
  const c = UM.KIND[s.kind] || UM.KIND.other;
  return `<span class="seg" style="background:${c.bg};border-color:${c.border}">
    <span class="s-lbl" style="color:${c.text}">${s.label || c.lbl}</span>
    <span class="s-txt" style="color:${c.text}">${UM.escapeHtml(s.text)}</span></span>`;
};

UM.renderTokenFlow = (tokens) => tokens.map(t => {
  if (t.type === 'punct') return `<span class="tok punct">${UM.escapeHtml(t.text)}</span>`;
  if (t.type === 'number') return `<span class="tok number">${UM.escapeHtml(t.text)}</span>`;
  const p = UM.POS[t.lex_kind] || UM.POS.stem;
  return `<span class="tok" style="background:${p.bg};color:${p.text};border-color:${p.border}">${UM.escapeHtml(t.text)}</span>`;
}).join('');

UM.statChip = (lbl, val, color) =>
  `<div class="metric-chip"><div class="mc-lbl">${lbl}</div><div class="mc-val"${color?` style="color:${color}"`:''}>${val}</div></div>`;

UM.showLoading = (el) => { el.innerHTML = '<div class="spinner"></div>'; };
UM.showError = (el, msg) => { el.innerHTML = `<div class="result-empty"><i class="bi bi-exclamation-triangle" style="color:#ef4444;opacity:.7"></i>${UM.escapeHtml(msg)}</div>`; };

UM.bindExamples = (selector, input, runFn) => {
  document.querySelectorAll(selector).forEach(p => p.addEventListener('click', () => {
    input.value = p.textContent.trim();
    runFn();
  }));
};

UM.initHeader = () => {
  const header = document.getElementById('siteHeader');
  if (!header) return;
  const syncScroll = () => header.classList.toggle('scrolled', window.scrollY > 8);
  syncScroll();
  window.addEventListener('scroll', syncScroll, { passive: true });
  const toggle = document.getElementById('navToggle');
  const nav = document.getElementById('headerNav');
  if (toggle && nav) {
    toggle.addEventListener('click', () => nav.classList.toggle('open'));
    nav.querySelectorAll('a').forEach(a => a.addEventListener('click', () => nav.classList.remove('open')));
  }
};

document.addEventListener('DOMContentLoaded', UM.initHeader);
