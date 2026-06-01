// ── Static meta (tavsif, misol qo'shimchalar) — real raqamlar API dan keladi
const AFFIX_META = {
  kelishik:  {
    desc: "Ot so'z turkumining grammatik holati — kim, nima, kimga, nimaga, kimni va boshqalar.",
    examples: ['-ning', '-ga', '-ni', '-dan', '-da', '-gacha'],
    suffixes: ['-ning (gen)', '-ga (dat)', '-ni (acc)', '-da (loc)', '-dan (abl)', '-gacha (ter)'],
  },
  egalik: {
    desc: "Otning qaysi shaxsga tegishli ekanligini ko'rsatuvchi qo'shimchalar.",
    examples: ['-m', '-ng', '-si', '-miz', '-ngiz', '-lari'],
    suffixes: ['-m (1-sh.)', '-ng (2-sh.)', '-i/-si (3-sh.)', '-miz (1-ko\'p)', '-ngiz (2-ko\'p)', '-lari (3-ko\'p)'],
  },
  koplik: {
    desc: "Otlarni ko'plik shaklga o'tkazuvchi qo'shimcha.",
    examples: ['-lar', '-larni', '-lardan', '-larga', '-larda'],
    suffixes: ['-lar (asosiy)', '-lardan (abl)', '-larga (dat)', '-larni (acc)', '-larda (loc)'],
  },
  yasalish: {
    desc: "Yangi so'z yasovchi qo'shimchalar — mavhum ot, kasb, joy va boshqalar.",
    examples: ['-chi', '-lik', '-dosh', '-kor', '-bon', '-zor'],
    suffixes: ['-chi (kasb)', '-lik (mavhum)', '-dosh (hamkorlik)', '-kor (ish.)', '-zor (joy)'],
  },
  boshqa: {
    desc: "Fe'l shakllari — nisbat (qaytim, birgalik, majhul), bo'lishsizlik, qo'shimcha fe'l shakllari.",
    examples: ['-il', '-in', '-ish', '-tir', '-dir', '-ma'],
    suffixes: ['-il (majhul)', '-in (qaytim)', '-ish (birgalik)', '-tir (orttirma)', '-ma (bo\'lishsiz)'],
  },
  shaxs_son: {
    desc: "Fe'lning shaxs va sonini belgilovchi qo'shimchalar (1-, 2-, 3-shaxs, birlik/ko'plik).",
    examples: ['-man', '-san', '-di', '-miz', '-siz'],
    suffixes: ['-man (1-sh.bir.)', '-san (2-sh.bir.)', '-(a)di (3-sh.)', '-miz (1-ko\'p)', '-siz (2-ko\'p)'],
  },
  prefiks: {
    desc: "So'z boshiga qo'shiladigan old qo'shimchalar (asosan arabcha, forscha, ruscha o'zlashmalar).",
    examples: ['be-', 'no-', 'ba-', 'ham-', 'ser-'],
    suffixes: ['be- (bo\'lishsiz)', 'no- (inkor)', 'ba- (ega)', 'ser- (ko\'p)', 'ham- (birga)'],
  },
};

function fmt(n) { return (+n).toLocaleString('ru-RU').replace(/\u00a0/g, ' '); }

let pieChart = null;

async function loadAndRender() {
  let categories = [], total = 0;
  try {
    const resp = await fetch('/api/affix-stats/');
    const data = await resp.json();
    if (data.error) throw new Error(data.error);
    categories = data.categories;
    total      = data.total;
  } catch(e) {
    document.getElementById('affixError').textContent = 'Ma\'lumot yuklanmadi: ' + e.message;
    document.getElementById('affixError').style.display = 'block';
    return;
  }

  document.getElementById('totalCount').textContent = fmt(total);

  // ── Big Pie ───────────────────────────────────────────────────────────────
  if (pieChart) pieChart.destroy();
  const ctx = document.getElementById('bigAffixPie').getContext('2d');
  pieChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: categories.map(d => d.label),
      datasets: [{
        data: categories.map(d => d.pct),
        backgroundColor: categories.map(d => d.color),
        borderWidth: 3,
        borderColor: '#fff',
        hoverOffset: 8,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '65%',
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: c => ` ${c.label}: ${c.raw}%  (${fmt(categories[c.dataIndex].count)})` } }
      }
    }
  });

  // ── Legend ─────────────────────────────────────────────────────────────────
  const lg = document.getElementById('affixLegend');
  lg.innerHTML = '';
  categories.forEach(d => {
    const row = document.createElement('div');
    row.className = 'aff-legend-row';
    row.innerHTML = `
      <div class="aff-legend-dot" style="background:${d.color};"></div>
      <div class="aff-legend-name">${d.label}</div>
      <div class="aff-legend-bar-wrap"><div class="aff-legend-bar" style="width:${d.pct}%;background:${d.color};"></div></div>
      <div class="aff-legend-pct">${d.pct}%</div>
      <div class="aff-legend-count">${fmt(d.count)}</div>
    `;
    lg.appendChild(row);
  });

  // ── Detail cards ──────────────────────────────────────────────────────────
  const grid = document.getElementById('affCardsGrid');
  grid.innerHTML = '';
  categories.forEach(d => {
    const meta = AFFIX_META[d.key] || { desc: '', examples: [], suffixes: [] };
    const card = document.createElement('div');
    card.className = 'aff-card';
    card.innerHTML = `
      <div class="aff-card-header">
        <div class="aff-card-dot" style="background:${d.color};"></div>
        <div class="aff-card-name">${d.label}</div>
        <div class="aff-card-pct" style="color:${d.color};">${d.pct}%</div>
      </div>
      <div style="font-size:.72rem;font-weight:700;color:${d.color};margin-bottom:6px;">${fmt(d.count)} ta</div>
      <div class="aff-card-desc">${meta.desc}</div>
      <div class="aff-examples">
        ${(meta.examples||[]).map(ex => `<span class="aff-ex-badge" style="background:${d.color}18;border-color:${d.color}40;color:${d.color};">${ex}</span>`).join('')}
      </div>
    `;
    grid.appendChild(card);
  });

  // ── Table ──────────────────────────────────────────────────────────────────
  const tbody = document.getElementById('affTableBody');
  tbody.innerHTML = '';
  const rankColors = ['#f59e0b','#94a3b8','#cd7c54','#475569','#475569','#334155','#334155'];
  categories.forEach((d, i) => {
    const meta = AFFIX_META[d.key] || { suffixes: [] };
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td><span class="rank-badge" style="background:${rankColors[i]||'#334155'}22;color:${rankColors[i]||'#475569'};">${i+1}</span></td>
      <td>
        <div style="display:flex;align-items:center;gap:8px;">
          <div style="width:8px;height:8px;border-radius:3px;background:${d.color};flex-shrink:0;"></div>
          <span style="font-weight:600;">${d.label}</span>
        </div>
      </td>
      <td><span style="color:${d.color};font-weight:700;">${d.pct}%</span></td>
      <td style="color:#475569;font-weight:600;">${fmt(d.count)}</td>
      <td>
        <div style="width:160px;height:6px;background:rgba(255,255,255,.06);border-radius:99px;overflow:hidden;">
          <div style="width:${d.pct}%;height:100%;background:${d.color};border-radius:99px;"></div>
        </div>
      </td>
      <td style="font-size:.75rem;color:#64748b;">${(meta.suffixes||[]).slice(0,3).join(', ')}</td>
    `;
    tbody.appendChild(tr);
  });
}

loadAndRender();
