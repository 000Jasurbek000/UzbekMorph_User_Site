let pendingDatasetSession = null;

function updateAlpha(v) {
  document.getElementById('alphaVal').textContent = parseFloat(v).toFixed(2);
}

function csrfToken() {
  return document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1]||'';
}

function triggerUpload(inputId) {
  document.getElementById(inputId).click();
}

function selectedTrainMode() {
  return document.querySelector('input[name="trainMode"]:checked')?.value || 'replace';
}

function updateTrainMode() {
  const mode = selectedTrainMode();
  document.getElementById('modeReplaceOption').classList.toggle('active', mode === 'replace');
  document.getElementById('modeMergeOption').classList.toggle('active', mode === 'merge');
  document.getElementById('trainModeHint').textContent = mode === 'merge'
    ? "Faol dataset bilan yangi datasetni birlashtiradi, exact duplicate qatorlarni tashlab yuboradi."
    : "Faqat kiritilgan dataset bilan noldan qayta o'rgatadi.";
}

function formatSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024*1024) return (bytes/1024).toFixed(1) + ' KB';
  return (bytes/(1024*1024)).toFixed(1) + ' MB';
}

function hideConflictBox() {
  document.getElementById('datasetConflictBox').classList.add('d-none');
  document.getElementById('datasetConflictSummary').textContent = '';
  document.getElementById('datasetConflictPreview').innerHTML = '';
  pendingDatasetSession = null;
}

function renderConflictBox(conflicts) {
  const box = document.getElementById('datasetConflictBox');
  const summary = document.getElementById('datasetConflictSummary');
  const preview = document.getElementById('datasetConflictPreview');
  summary.textContent = `${conflicts.count.toLocaleString()} ta so'zda ziddiyat topildi, ${conflicts.rows.toLocaleString()} ta qator ta'sirlangan.`;
  preview.innerHTML = conflicts.preview.map(item => `
    <div style="background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.06);border-radius:10px;padding:10px 12px;">
      <div class="d-flex justify-content-between gap-3 align-items-start mb-2">
        <div style="font-family:'JetBrains Mono',monospace;color:#f8fafc;font-size:.82rem;">${item.word}</div>
        <div style="font-size:.72rem;color:#94a3b8;">tavsiya: ${item.recommended_mode === 'reference_first' ? 'oldingi dataset' : 'ko\'p uchragan'}</div>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;">
        ${item.variants.map(variant => `
          <span style="background:${variant.is_recommended ? 'rgba(16,185,129,.12)' : 'rgba(148,163,184,.08)'};border:1px solid ${variant.is_recommended ? 'rgba(16,185,129,.35)' : 'rgba(148,163,184,.18)'};color:${variant.is_recommended ? '#6ee7b7' : '#cbd5e1'};padding:6px 8px;border-radius:999px;font-size:.73rem;">
            ${variant.segments} · ${variant.count}x${variant.is_reference ? ' · ref' : ''}
          </span>
        `).join('')}
      </div>
    </div>
  `).join('');
  box.classList.remove('d-none');
}

async function uploadDataset(input) {
  const file = input.files[0];
  if (!file) return;
  const infoEl = document.getElementById('datasetUploadInfo');
  hideConflictBox();
  infoEl.className = 'upload-info loading';
  infoEl.innerHTML = '<i class="bi bi-hourglass-split me-1"></i>Yuklanmoqda...';
  infoEl.classList.remove('d-none');

  const formData = new FormData();
  formData.append('file', file);

  try {
    const resp = await fetch('/api/upload/dataset/', {
      method: 'POST',
      headers: { 'X-CSRFToken': csrfToken() },
      body: formData,
    });
    const data = await resp.json();
    if (data.error) {
      infoEl.className = 'upload-info error';
      infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>' + data.error;
    } else if (data.needs_resolution) {
      pendingDatasetSession = data.session_id;
      infoEl.className = 'upload-info warning';
      infoEl.innerHTML = '<i class="bi bi-exclamation-triangle me-1"></i>Dataset yuklandi, lekin ziddiyatlar topildi. Pastdagi usullardan birini tanlang.';
      renderConflictBox(data.conflicts);
    } else {
      document.getElementById('trainDataPath').value = data.path;
      infoEl.className = 'upload-info success';
      if (data.cleaned && data.stats) {
        const s = data.stats;
        infoEl.innerHTML =
          '<i class="bi bi-magic me-1"></i><strong>Admin CSV avtomatik tozalandi:</strong> ' +
          `${s.total.toLocaleString()} qator → ` +
          `<span style="color:#fca5a5;">−${s.deleted} DELETE</span>, ` +
          (s.empty_word ? `<span style="color:#fcd34d;">−${s.empty_word} bo'sh</span>, ` : '') +
          `<span style="color:#6ee7b7;">${s.kept.toLocaleString()} qator saqlandi</span> · ` +
          `<code style="color:#94a3b8;">${data.name}</code>`;
      } else {
        infoEl.innerHTML = '<i class="bi bi-check-circle me-1"></i>' + data.name + ' — ' + formatSize(data.size) + ' yuklandi';
      }
    }
  } catch(e) {
    infoEl.className = 'upload-info error';
    infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>Tarmoq xatosi: ' + e.message;
  }
  input.value = '';
}

async function resolveDatasetConflicts(mode) {
  if (!pendingDatasetSession) return;
  const infoEl = document.getElementById('datasetUploadInfo');
  infoEl.className = 'upload-info loading';
  infoEl.innerHTML = '<i class="bi bi-arrow-repeat me-1"></i>Ziddiyatlar hal qilinmoqda...';

  try {
    const resp = await fetch('/api/upload/dataset/resolve/', {
      method: 'POST',
      headers: {'Content-Type':'application/json','X-CSRFToken':csrfToken()},
      body: JSON.stringify({session_id: pendingDatasetSession, mode}),
    });
    const data = await resp.json();
    if (data.error) {
      infoEl.className = 'upload-info error';
      infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>' + data.error;
      return;
    }

    document.getElementById('trainDataPath').value = data.path;
    hideConflictBox();
    let note = '';
    if (mode === 'remove_conflicts') note = `${data.resolution.removed_rows} qator o'chirildi`;
    if (mode === 'majority_vote') note = `${data.resolution.removed_rows} qator chiqarildi, eng ko'p variant saqlandi`;
    if (mode === 'reference_first') note = `${data.resolution.resolved_by_reference} ta so'z oldingi dataset bo'yicha tanlandi`;
    infoEl.className = 'upload-info success';
    infoEl.innerHTML = `<i class="bi bi-check-circle me-1"></i>${data.name} tayyorlandi — ${note}`;
  } catch(e) {
    infoEl.className = 'upload-info error';
    infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>Tarmoq xatosi: ' + e.message;
  }
}

async function uploadModel(input) {
  const file = input.files[0];
  if (!file) return;
  const infoEl = document.getElementById('modelUploadInfo');
  infoEl.className = 'upload-info loading';
  infoEl.innerHTML = '<i class="bi bi-hourglass-split me-1"></i>Yuklanmoqda...';
  infoEl.classList.remove('d-none');

  const formData = new FormData();
  formData.append('file', file);

  try {
    const resp = await fetch('/api/upload/model/', {
      method: 'POST',
      headers: { 'X-CSRFToken': csrfToken() },
      body: formData,
    });
    const data = await resp.json();
    if (data.error) {
      infoEl.className = 'upload-info error';
      infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>' + data.error;
    } else {
      document.getElementById('trainModelPath').value = data.path;
      infoEl.className = 'upload-info success';
      infoEl.innerHTML = '<i class="bi bi-check-circle me-1"></i>' + data.name + ' — ' + formatSize(data.size) + ' yuklandi';
    }
  } catch(e) {
    infoEl.className = 'upload-info error';
    infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>Tarmoq xatosi: ' + e.message;
  }
  input.value = '';
}

async function doLoadModel() {
  const modelPath = document.getElementById('trainModelPath').value.trim();
  if (!modelPath) { alert("Model yo'lini kiriting!"); return; }
  const infoEl = document.getElementById('modelUploadInfo');
  infoEl.className = 'upload-info loading';
  infoEl.innerHTML = '<i class="bi bi-hourglass-split me-1"></i>Model yuklanmoqda...';
  infoEl.classList.remove('d-none');

  try {
    const resp = await fetch('/api/load-model/', {
      method: 'POST',
      headers: {'Content-Type':'application/json','X-CSRFToken':csrfToken()},
      body: JSON.stringify({model_path: modelPath}),
    });
    const data = await resp.json();
    if (data.error) {
      infoEl.className = 'upload-info error';
      infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>' + data.error;
    } else {
      infoEl.className = 'upload-info success';
      infoEl.innerHTML = '<i class="bi bi-check-circle me-1"></i>Model muvaffaqiyatli xotiraga yuklandi!';
      const ms = document.getElementById('modelStatus');
      if (ms) { ms.classList.remove('offline'); document.getElementById('modelStatusText').textContent = 'Model faol'; }
    }
  } catch(e) {
    infoEl.className = 'upload-info error';
    infoEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>Tarmoq xatosi: ' + e.message;
  }
}

async function doTrain() {
  const dataPath  = document.getElementById('trainDataPath').value.trim();
  const modelPath = document.getElementById('trainModelPath').value.trim();
  const alpha     = parseFloat(document.getElementById('trainAlpha').value) || 0.1;
  const trainMode = selectedTrainMode();

  if (pendingDatasetSession) {
    document.getElementById('trainErrorText').textContent = "Avval datasetdagi ziddiyatlarni hal qiling.";
    document.getElementById('trainError').classList.remove('d-none');
    return;
  }

  document.getElementById('trainSuccess').classList.add('d-none');
  document.getElementById('trainError').classList.add('d-none');
  document.getElementById('trainLoading').classList.remove('d-none');
  document.getElementById('trainBtn').disabled = true;

  try {
    const resp = await fetch('/api/train/', {
      method:'POST',
      headers:{'Content-Type':'application/json','X-CSRFToken':csrfToken()},
      body:JSON.stringify({data_path:dataPath, model_path:modelPath, alpha, train_mode: trainMode}),
    });
    const data = await resp.json();
    document.getElementById('trainLoading').classList.add('d-none');
    document.getElementById('trainBtn').disabled = false;

    if (data.error) {
      document.getElementById('trainErrorText').textContent = data.error;
      document.getElementById('trainError').classList.remove('d-none');
      return;
    }

    const mergeNote = data.train_mode === 'merge' && data.merge_stats
      ? ` · merge: ${data.merge_stats.base_rows}+${data.merge_stats.extra_rows} → ${data.merge_stats.merged_rows} (${data.merge_stats.duplicate_rows} duplicate olib tashlandi)`
      : '';
    document.getElementById('trainDataPath').value = data.data_path || dataPath;
    document.getElementById('trainSuccessText').textContent =
      `${data.sample_count.toLocaleString()} ta misol → ${data.model_path}` +
      ` · dataset: ${data.data_path || dataPath}` +
      mergeNote +
      (data.fallback_rows ? ` · fallback: ${data.fallback_rows} ta qator (${data.fallback_log_path})` : '');
    document.getElementById('trainSuccess').classList.remove('d-none');

    const ms = document.getElementById('modelStatus');
    if (ms) { ms.classList.remove('offline'); document.getElementById('modelStatusText').textContent = 'Model faol'; }
  } catch(e) {
    document.getElementById('trainLoading').classList.add('d-none');
    document.getElementById('trainBtn').disabled = false;
    document.getElementById('trainErrorText').textContent = 'Tarmoq xatosi: ' + e.message;
    document.getElementById('trainError').classList.remove('d-none');
  }
}

updateTrainMode();
