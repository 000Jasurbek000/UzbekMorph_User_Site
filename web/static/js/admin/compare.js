const KIND_COLORS = {
  prefix:      { bg:'rgba(99,102,241,.15)',  text:'#a5b4fc', border:'rgba(99,102,241,.3)' },
  stem:        { bg:'rgba(16,185,129,.15)',  text:'#6ee7b7', border:'rgba(16,185,129,.3)' },
  derivational:{ bg:'rgba(245,158,11,.15)', text:'#fcd34d', border:'rgba(245,158,11,.3)' },
  plural:      { bg:'rgba(59,130,246,.15)',  text:'#93c5fd', border:'rgba(59,130,246,.3)' },
  possessive:  { bg:'rgba(139,92,246,.15)', text:'#c4b5fd', border:'rgba(139,92,246,.3)' },
  case:        { bg:'rgba(239,68,68,.15)',   text:'#fca5a5', border:'rgba(239,68,68,.3)' },
  other:       { bg:'rgba(107,114,128,.15)',text:'#d1d5db', border:'rgba(107,114,128,.3)' },
};

function buildBadges(list) {
  return list.map(s => {
    const c = KIND_COLORS[s.kind] || KIND_COLORS.other;
    return `<span class="seg-badge" style="background:${c.bg};border-color:${c.border};">
      <span class="seg-label" style="color:${c.text};opacity:.8;">${s.label}</span>
      <span class="seg-text" style="color:${c.text};">${s.text}</span>
    </span>`;
  }).join('');
}

function pct(v) { return (v*100).toFixed(1)+'%'; }
function csrfToken() {
  return document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1]||'';
}

function fillAndCompare(w) {
  document.getElementById('compareInput').value = w;
  doCompare();
}

async function doCompare() {
  const word = document.getElementById('compareInput').value.trim();
  if (!word) return;

  document.getElementById('emptyState').classList.add('d-none');
  document.getElementById('compareResult').classList.add('d-none');
  document.getElementById('compareError').classList.add('d-none');
  document.getElementById('compareLoading').classList.remove('d-none');

  try {
    const resp = await fetch('/api/compare/', {
      method:'POST',
      headers:{'Content-Type':'application/json','X-CSRFToken':csrfToken()},
      body:JSON.stringify({word}),
    });
    const data = await resp.json();
    document.getElementById('compareLoading').classList.add('d-none');

    if (data.error) {
      document.getElementById('compareErrorText').textContent = data.error;
      document.getElementById('compareError').classList.remove('d-none');
      return;
    }

    document.getElementById('compareWord').textContent = data.word;
    document.getElementById('fsmSegmented').textContent = data.model.segmented;
    document.getElementById('fsmBadges').innerHTML = buildBadges(data.model.info);
    document.getElementById('fsmConf').textContent = pct(data.model.confidence);
    document.getElementById('lexSegmented').textContent = data.lexicon.segmented;
    document.getElementById('lexBadges').innerHTML = buildBadges(data.lexicon.info);

    const fsmCard = document.getElementById('fsmCard');
    const lexCard = document.getElementById('lexCard');
    const verdict = document.getElementById('compareVerdict');

    if (data.same) {
      fsmCard.style.borderTop = '3px solid var(--brand-primary)';
      lexCard.style.borderTop = '3px solid var(--brand-primary)';
      verdict.style.cssText = 'background:rgba(16,185,129,.08);border:1px solid rgba(16,185,129,.2);border-radius:14px;padding:1rem 1.5rem;text-align:center;';
      verdict.innerHTML = `<div style="font-size:1.1rem;font-weight:700;color:#6ee7b7;margin-bottom:6px;">
        <i class="bi bi-check-circle-fill me-2"></i>Ikkala usul bir xil natija berdi</div>
        <div style="font-size:.88rem;color:#4b7c62;">Tensor FSM va Suffix Lexicon: <code style="color:var(--brand-primary);">${data.model.segmented}</code></div>`;
    } else {
      fsmCard.style.borderTop = '3px solid var(--brand-primary)';
      lexCard.style.borderTop = '3px solid #f59e0b';
      verdict.style.cssText = 'background:rgba(245,158,11,.08);border:1px solid rgba(245,158,11,.2);border-radius:14px;padding:1rem 1.5rem;text-align:center;';
      verdict.innerHTML = `<div style="font-size:1.1rem;font-weight:700;color:#fcd34d;margin-bottom:6px;">
        <i class="bi bi-info-circle-fill me-2"></i>Natijalar farq qildi</div>
        <div style="font-size:.88rem;color:#78624a;">
          FSM: <code style="color:var(--brand-primary);">${data.model.segmented}</code> &nbsp;|&nbsp;
          Lexicon: <code style="color:#f59e0b;">${data.lexicon.segmented}</code>
        </div>`;
    }
    document.getElementById('compareResult').classList.remove('d-none');
  } catch(e) {
    document.getElementById('compareLoading').classList.add('d-none');
    document.getElementById('compareErrorText').textContent = 'Tarmoq xatosi: ' + e.message;
    document.getElementById('compareError').classList.remove('d-none');
  }
}

document.getElementById('compareInput').addEventListener('keydown', e => {
  if (e.key === 'Enter') doCompare();
});
