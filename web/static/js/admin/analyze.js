const KIND_COLORS = {
  prefix:      { bg:'rgba(99,102,241,.15)',  text:'#a5b4fc', border:'rgba(99,102,241,.3)' },
  stem:        { bg:'rgba(16,185,129,.15)',  text:'#6ee7b7', border:'rgba(16,185,129,.3)' },
  derivational:{ bg:'rgba(245,158,11,.15)', text:'#fcd34d', border:'rgba(245,158,11,.3)' },
  plural:      { bg:'rgba(59,130,246,.15)',  text:'#93c5fd', border:'rgba(59,130,246,.3)' },
  possessive:  { bg:'rgba(139,92,246,.15)', text:'#c4b5fd', border:'rgba(139,92,246,.3)' },
  case:        { bg:'rgba(239,68,68,.15)',   text:'#fca5a5', border:'rgba(239,68,68,.3)' },
  other:       { bg:'rgba(107,114,128,.15)',text:'#d1d5db', border:'rgba(107,114,128,.3)' },
};

function buildBadges(segInfoList) {
  return segInfoList.map(s => {
    const c = KIND_COLORS[s.kind] || KIND_COLORS.other;
    return `<span class="seg-badge" style="background:${c.bg};border-color:${c.border};">
      <span class="seg-label" style="color:${c.text};opacity:.8;">${s.label}</span>
      <span class="seg-text" style="color:${c.text};">${s.text}</span>
    </span>`;
  }).join('');
}

function buildTable(segInfoList) {
  const rows = segInfoList.map((s, i) => {
    const c = KIND_COLORS[s.kind] || KIND_COLORS.other;
    return `<tr class="breakdown-row">
      <td style="color:#475569;font-weight:600;">${i + 1}</td>
      <td style="font-family:'JetBrains Mono',monospace;font-size:1rem;font-weight:700;color:${c.text};">${s.text}</td>
      <td><span style="background:${c.bg};border:1px solid ${c.border};color:${c.text};padding:3px 10px;border-radius:20px;font-size:.75rem;font-weight:600;">${s.label}</span></td>
      <td style="color:#64748b;font-size:.82rem;">Morfema ${i === 0 ? '(asosiy)' : ''}</td>
    </tr>`;
  }).join('');
  return `<tbody>${rows}</tbody>`;
}

function pct(v) { return (v * 100).toFixed(1) + '%'; }
function csrfToken() {
  return document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1] || '';
}

function fillAndAnalyze(word) {
  document.getElementById('analyzeInput').value = word;
  doAnalyze();
}

async function doAnalyze() {
  const word = document.getElementById('analyzeInput').value.trim();
  if (!word) return;

  document.getElementById('emptyState').classList.add('d-none');
  document.getElementById('analyzeResult').classList.add('d-none');
  document.getElementById('analyzeError').classList.add('d-none');
  document.getElementById('analyzeLoading').classList.remove('d-none');
  document.getElementById('analyzeBtn').disabled = true;

  try {
    const resp = await fetch('/api/analyze/', {
      method: 'POST',
      headers: { 'Content-Type':'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify({ word }),
    });
    const data = await resp.json();
    document.getElementById('analyzeLoading').classList.add('d-none');
    document.getElementById('analyzeBtn').disabled = false;

    if (data.error) {
      document.getElementById('analyzeErrorText').textContent = data.error;
      document.getElementById('analyzeError').classList.remove('d-none');
      return;
    }

    document.getElementById('resultWord').textContent = data.word;
    document.getElementById('resultSegmented').textContent = data.segmented;
    document.getElementById('resultConf').textContent = pct(data.confidence);
    document.getElementById('resultCov').textContent = pct(data.coverage);
    document.getElementById('resultCount').textContent = data.segments.length;
    document.getElementById('segmentBadges').innerHTML = buildBadges(data.segment_info);
    document.getElementById('breakdownTable').innerHTML = buildTable(data.segment_info);
    document.getElementById('analyzeResult').classList.remove('d-none');
  } catch(e) {
    document.getElementById('analyzeLoading').classList.add('d-none');
    document.getElementById('analyzeBtn').disabled = false;
    document.getElementById('analyzeErrorText').textContent = 'Tarmoq xatosi: ' + e.message;
    document.getElementById('analyzeError').classList.remove('d-none');
  }
}

document.getElementById('analyzeInput').addEventListener('keydown', e => {
  if (e.key === 'Enter') doAnalyze();
});

// Legend colors
document.querySelectorAll('.legend-pill').forEach(el => {
  const c = KIND_COLORS[el.dataset.kind] || KIND_COLORS.other;
  el.style.cssText = `display:inline-block;background:${c.bg};border:1px solid ${c.border};color:${c.text};font-size:.72rem;font-weight:600;padding:2px 10px;border-radius:20px;margin:2px;`;
});
