// ── Quick inline analyze ────────────────────────────────────────────────
const KIND_COLORS = {
  prefix:       { bg:'rgba(99,102,241,.12)',  text:'#4338ca', border:'rgba(99,102,241,.35)' },
  stem:         { bg:'rgba(16,185,129,.12)',  text:'#047857', border:'rgba(16,185,129,.35)' },
  derivational: { bg:'rgba(245,158,11,.12)', text:'#b45309', border:'rgba(245,158,11,.35)' },
  plural:       { bg:'rgba(59,130,246,.12)',  text:'#1d4ed8', border:'rgba(59,130,246,.35)' },
  possessive:   { bg:'rgba(139,92,246,.12)', text:'#6d28d9', border:'rgba(139,92,246,.35)' },
  case:         { bg:'rgba(239,68,68,.12)',   text:'#b91c1c', border:'rgba(239,68,68,.35)' },
  other:        { bg:'rgba(107,114,128,.12)',text:'#374151', border:'rgba(107,114,128,.35)' },
};

function csrfToken() {
  return document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1]||'';
}

function fillQuick(word) {
  event.preventDefault();
  document.getElementById('quickWord').value = word;
  doQuickAnalyze();
}

async function doQuickAnalyze() {
  const word = document.getElementById('quickWord').value.trim();
  if (!word) return;

  const panel    = document.getElementById('quickResult');
  const loading  = document.getElementById('qrLoading');
  const errBox   = document.getElementById('qrError');
  const body     = document.getElementById('qrBody');

  panel.style.display = 'block';
  loading.style.display = 'block';
  errBox.style.display  = 'none';
  body.style.display    = 'none';

  panel.scrollIntoView({ behavior:'smooth', block:'nearest' });

  try {
    const resp = await fetch('/api/analyze/', {
      method: 'POST',
      headers: { 'Content-Type':'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify({ word }),
    });
    const data = await resp.json();
    loading.style.display = 'none';

    if (data.error) {
      document.getElementById('qrErrorText').textContent = data.error;
      errBox.style.display = 'block';
      return;
    }

    document.getElementById('qrWord').textContent = data.word;
    document.getElementById('qrSegmented').textContent = data.segmented;
    document.getElementById('qrConf').textContent  = (data.confidence * 100).toFixed(1) + '%';
    document.getElementById('qrCount').textContent = data.segments.length;
    document.getElementById('qrFullLink').href = '/admin/analyze/?word=' + encodeURIComponent(data.word);

    document.getElementById('qrBadges').innerHTML = (data.segment_info || []).map(s => {
      const c = KIND_COLORS[s.kind] || KIND_COLORS.other;
      return `<span class="seg-badge" style="background:${c.bg};border-color:${c.border};">
        <span class="seg-label" style="color:${c.text};opacity:.85;">${s.label}</span>
        <span class="seg-text" style="color:${c.text};">${s.text}</span>
      </span>`;
    }).join('');

    document.getElementById('qrTable').innerHTML = '<tbody>' +
      (data.segment_info || []).map((s, i) => {
        const c = KIND_COLORS[s.kind] || KIND_COLORS.other;
        return `<tr style="border-bottom:1px solid #e2e8f0;">
          <td style="padding:8px 10px;color:#64748b;font-size:.8rem;">${i+1}</td>
          <td style="padding:8px 10px;font-family:'JetBrains Mono',monospace;font-weight:700;color:${c.text};">${s.text}</td>
          <td style="padding:8px 10px;"><span style="background:${c.bg};border:1px solid ${c.border};color:${c.text};padding:2px 9px;border-radius:20px;font-size:.72rem;font-weight:600;">${s.label}</span></td>
        </tr>`;
      }).join('') + '</tbody>';

    body.style.display = 'block';
  } catch(e) {
    loading.style.display = 'none';
    document.getElementById('qrErrorText').textContent = 'Tarmoq xatosi: ' + e.message;
    errBox.style.display = 'block';
  }
}

document.getElementById('quickWord').addEventListener('keydown', e => {
  if (e.key === 'Enter') doQuickAnalyze();
});
document.getElementById('quickBtn').addEventListener('click', doQuickAnalyze);

// ── Pie chart (real API) ────────────────────────────────────────────────
(async function(){
  const ctx = document.getElementById('affixPie');
  if (!ctx) return;
  const lg = document.getElementById('pieLegend');
  try {
    const resp = await fetch('/api/affix-stats/');
    const data = await resp.json();
    if (data.error) throw new Error(data.error);
    const cats = (data.categories || []).filter(c => c.count > 0).slice(0, 6);
    const labels = cats.map(c => c.label);
    const vals = cats.map(c => c.pct);
    const colors = cats.map(c => c.color);
    new Chart(ctx.getContext('2d'), {
      type:'doughnut',
      data:{ labels, datasets:[{ data:vals, backgroundColor:colors, borderWidth:2, borderColor:'#fff', hoverOffset:5 }] },
      options:{ responsive:true, maintainAspectRatio:false, cutout:'62%',
        plugins:{ legend:{display:false}, tooltip:{callbacks:{label:c=>` ${c.label}: ${c.raw}%`}} } }
    });
    labels.forEach((l,i)=>{
      const row = document.createElement('div');
      row.style.cssText='display:flex;align-items:center;justify-content:space-between;font-size:.75rem;padding:2px 0;';
      row.innerHTML=`<span style="display:flex;align-items:center;gap:6px;">
        <span style="width:8px;height:8px;border-radius:3px;background:${colors[i]};display:inline-block;flex-shrink:0;"></span>
        <span style="color:#334155;">${l}</span></span>
        <span style="font-weight:700;color:#0f172a;">${vals[i]}%</span>`;
      lg.appendChild(row);
    });
  } catch(e) {
    lg.innerHTML = `<div style="font-size:.78rem;color:#64748b;">Statistika yuklanmadi</div>`;
  }
})();

// ── Activity chart (real API) ───────────────────────────────────────────
(async function(){
  const ctx = document.getElementById('activityChart');
  if (!ctx) return;
  const months=['Yan','Feb','Mar','Apr','May','Iyn','Iyl','Avg','Sen','Okt','Noy','Dek'];
  try {
    const resp = await fetch('/api/activity-data/');
    const data = await resp.json();
    const days = data.days || [];
    const labels = days.map((d,i) => {
      const dt = new Date(d.date);
      return i % 7 === 0 ? `${dt.getDate()} ${months[dt.getMonth()]}` : '';
    });
    const vals = days.map(d => d.total);
    new Chart(ctx.getContext('2d'),{
      type:'line',
      data:{ labels, datasets:[{ data:vals, borderColor:'#10b981',
        backgroundColor:'rgba(16,185,129,.08)', borderWidth:2,
        fill:true, tension:.4, pointRadius:2, pointHoverRadius:5, pointBackgroundColor:'#10b981' }] },
      options:{ responsive:true, maintainAspectRatio:false,
        plugins:{legend:{display:false}},
        scales:{
          x:{ grid:{display:false}, ticks:{font:{size:9},color:'#64748b'} },
          y:{ grid:{color:'rgba(15,23,42,.06)'}, ticks:{font:{size:9},color:'#64748b'} }
        }
      }
    });
  } catch(e) {
    /* silent */
  }
})();
