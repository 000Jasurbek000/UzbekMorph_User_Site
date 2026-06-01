const MONTHS  = ['Yan','Feb','Mar','Apr','May','Iyn','Iyl','Avg','Sen','Okt','Noy','Dek'];
const DAYS_UZ = ['Yak','Dush','Sesh','Chor','Pay','Jum','Shan'];

function fmt(n) { return n.toLocaleString('ru-RU').replace(/\u00a0/g,' '); }

let DAY_DATA = [];
let MAX_VAL = 1, TOTAL_30 = 0, AVG = 0, PEAK = null, MIN_DAY = null;

async function loadAndRender() {
  let raw = [];
  try {
    const resp = await fetch('/api/activity-data/');
    const json = await resp.json();
    raw = json.days || [];
  } catch(e) {
    console.warn('Faollik ma\'lumotlarini yuklashda xato:', e);
  }

  DAY_DATA = raw.map(r => {
    const dt = new Date(r.date + 'T00:00:00');
    return {
      date: dt,
      dateStr: r.date,
      label: `${dt.getDate()} ${MONTHS[dt.getMonth()]}`,
      dayName: DAYS_UZ[dt.getDay()],
      val: r.total,
      analyze: r.analyze,
      compare: r.compare,
      batch: r.batch,
      dow: dt.getDay(),
    };
  });

  TOTAL_30 = DAY_DATA.reduce((s,d) => s + d.val, 0);
  MAX_VAL  = Math.max(...DAY_DATA.map(d => d.val), 1);
  AVG      = Math.round(TOTAL_30 / 30);
  PEAK     = DAY_DATA.reduce((a,b) => a.val >= b.val ? a : b, DAY_DATA[0]);
  MIN_DAY  = DAY_DATA.reduce((a,b) => a.val <= b.val ? a : b, DAY_DATA[0]);

  const isEmpty = TOTAL_30 === 0;

  document.getElementById('heroTotal').textContent = isEmpty ? '0' : fmt(TOTAL_30);
  document.getElementById('sc-total').textContent  = isEmpty ? '0' : fmt(TOTAL_30);
  document.getElementById('sc-avg').textContent    = isEmpty ? '0' : fmt(AVG);
  document.getElementById('sc-peak').textContent   = PEAK ? fmt(PEAK.val) : '—';
  document.getElementById('sc-peak-day').textContent  = PEAK ? PEAK.label : '—';
  document.getElementById('sc-min').textContent    = MIN_DAY ? fmt(MIN_DAY.val) : '—';
  document.getElementById('sc-min-day').textContent   = MIN_DAY ? MIN_DAY.label : '—';
  document.getElementById('tableRange').textContent =
    DAY_DATA.length ? DAY_DATA[0].label + ' — ' + DAY_DATA[DAY_DATA.length-1].label : '—';

  if (isEmpty) {
    document.getElementById('emptyNotice').style.display = 'block';
  }

  buildChart(30);
  buildHeatmap();
  buildTopDays();
  buildTable();
}

// ── Line chart ───────────────────────────────────────────────────────────────
let chartInstance = null;
function buildChart(days) {
  const subset = DAY_DATA.slice(DAY_DATA.length - days);
  if (chartInstance) chartInstance.destroy();
  const ctx = document.getElementById('activityBigChart').getContext('2d');
  chartInstance = new Chart(ctx, {
    type: 'line',
    data: {
      labels: subset.map(d => d.label),
      datasets: [{
        data: subset.map(d => d.val),
        borderColor: '#10b981',
        backgroundColor: (context) => {
          const chart = context.chart;
          const { ctx: c, chartArea } = chart;
          if (!chartArea) return 'transparent';
          const gradient = c.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
          gradient.addColorStop(0, 'rgba(16,185,129,.18)');
          gradient.addColorStop(1, 'rgba(16,185,129,.0)');
          return gradient;
        },
        borderWidth: 2.5,
        fill: true,
        tension: .4,
        pointRadius: days > 14 ? 2 : 4,
        pointHoverRadius: 6,
        pointBackgroundColor: '#10b981',
        pointBorderColor: '#fff',
        pointBorderWidth: 2,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#fff',
          borderColor: '#e2e8f0',
          borderWidth: 1,
          titleColor: '#64748b',
          bodyColor: '#0f172a',
          callbacks: { label: c => ` ${c.raw.toLocaleString('ru-RU').replace(/\u00a0/g,' ')} so'rov` }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { font: { size: 10 }, color: '#64748b', maxRotation: 0,
                   callback: (v, i, ticks) => days > 14 ? (i % 5 === 0 ? ticks[i].label : '') : ticks[i].label }
        },
        y: {
          grid: { color: '#e2e8f0' },
          ticks: { font: { size: 10 }, color: '#64748b' }
        }
      }
    }
  });
}

function setRange(days, btn) {
  document.querySelectorAll('.act-tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  buildChart(days);
}

// ── Heatmap ──────────────────────────────────────────────────────────────────
function buildHeatmap() {
  const wrap = document.getElementById('heatmapWrap');
  wrap.innerHTML = '';
  if (!DAY_DATA.length) return;

  const firstDow = DAY_DATA[0].date.getDay();
  const padded = [];
  for (let p = 0; p < firstDow; p++) padded.push(null);
  DAY_DATA.forEach(d => padded.push(d));
  while (padded.length < 35) padded.push(null);

  const rows = 7;
  const cols = Math.ceil(padded.length / 7);

  const monthRow = document.createElement('div');
  monthRow.className = 'week-month-row';
  for (let c = 0; c < cols; c++) {
    const idx = c * 7;
    const d = padded[idx];
    const lbl = document.createElement('div');
    lbl.className = 'week-month-lbl';
    lbl.style.width = (18 * 1 + 4) + 'px';
    lbl.textContent = (d && d.date.getDate() <= 7) ? MONTHS[d.date.getMonth()] : '';
    monthRow.appendChild(lbl);
  }
  wrap.appendChild(monthRow);

  const grid = document.createElement('div');
  grid.className = 'week-grid';
  for (let r = 0; r < rows; r++) {
    const row = document.createElement('div');
    row.className = 'week-row';
    const lbl = document.createElement('div');
    lbl.className = 'week-day-lbl';
    lbl.textContent = r % 2 === 1 ? DAYS_UZ[r] : '';
    row.appendChild(lbl);
    for (let c = 0; c < cols; c++) {
      const d = padded[c * 7 + r];
      const cell = document.createElement('div');
      cell.className = 'hm-cell';
      if (d) {
        const intensity = d.val / MAX_VAL;
        const alpha = 0.07 + intensity * 0.93;
        cell.style.background = `rgba(16,185,129,${alpha.toFixed(2)})`;
        cell.title = `${d.label} (${d.dayName}): ${fmt(d.val)} so'rov`;
      } else {
        cell.style.background = 'rgba(255,255,255,.03)';
      }
      row.appendChild(cell);
    }
    grid.appendChild(row);
  }
  wrap.appendChild(grid);
}

// ── Top 5 days ────────────────────────────────────────────────────────────────
function buildTopDays() {
  const sorted = [...DAY_DATA].sort((a,b) => b.val - a.val).slice(0,5);
  const list = document.getElementById('topDaysList');
  list.innerHTML = '';
  const medals = ['🥇','🥈','🥉','4️⃣','5️⃣'];
  sorted.forEach((d, i) => {
    const pct = Math.round(d.val / MAX_VAL * 100);
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid rgba(255,255,255,.04);';
    row.innerHTML = `
      <span style="font-size:1rem;width:22px;text-align:center;">${medals[i]}</span>
      <div style="flex:1;">
        <div style="font-size:.83rem;font-weight:600;color:#e2e8f0;">${d.label} — ${d.dayName}</div>
        <div style="height:5px;background:rgba(255,255,255,.06);border-radius:99px;margin-top:5px;overflow:hidden;">
          <div style="width:${pct}%;height:100%;background:#10b981;border-radius:99px;"></div>
        </div>
      </div>
      <span style="font-size:.85rem;font-weight:700;color:#10b981;">${fmt(d.val)}</span>
    `;
    list.appendChild(row);
  });
  if (!sorted.length) list.innerHTML = '<div style="color:#334155;font-size:.82rem;padding:10px 0;">Hali ma\'lumot yo\'q</div>';
}

// ── Daily table ───────────────────────────────────────────────────────────────
function buildTable() {
  const tbody = document.getElementById('actTableBody');
  tbody.innerHTML = '';
  [...DAY_DATA].reverse().forEach((d, i) => {
    const pct = MAX_VAL > 0 ? Math.round(d.val / MAX_VAL * 100) : 0;
    const isWeekend = d.dow === 0 || d.dow === 6;
    const avgPct = AVG > 0 ? (d.val / AVG * 100).toFixed(0) : '—';
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="color:#334155;">${i+1}</td>
      <td>
        <div style="display:flex;align-items:center;gap:8px;">
          <span class="day-badge" style="${isWeekend?'background:rgba(245,158,11,.1);color:#f59e0b;':''}">${d.date.getDate()}</span>
          <span style="color:#94a3b8;">${d.label}</span>
        </div>
      </td>
      <td><span style="color:${isWeekend?'#f59e0b':'#64748b'};font-size:.78rem;">${d.dayName}</span></td>
      <td style="font-weight:700;">${fmt(d.val)}</td>
      <td style="color:#475569;font-size:.78rem;">${avgPct}%</td>
      <td>
        <div class="bar-cell">
          <div class="mini-bar"><div class="mini-bar-fill" style="width:${pct}%;"></div></div>
          <span style="font-size:.72rem;color:#334155;min-width:28px;">${pct}%</span>
        </div>
      </td>
    `;
    tbody.appendChild(tr);
  });
  if (!DAY_DATA.length) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#334155;padding:24px;">Hali ma\'lumot yo\'q</td></tr>';
  }
}

loadAndRender();
