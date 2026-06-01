function csrfToken() {
  return document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1]||'';
}

function setBatchInfo(type, html) {
  const el = document.getElementById('batchInfo');
  const colors = {
    loading: 'background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1);color:#94a3b8;',
    success: 'background:rgba(16,185,129,.1);border:1px solid rgba(16,185,129,.25);color:#6ee7b7;',
    error: 'background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.25);color:#fca5a5;'
  };
  el.style.cssText = colors[type] || colors.loading;
  el.innerHTML = html;
  el.classList.remove('d-none');
}

async function doBatchSegment() {
  const input = document.getElementById('batchFileInput');
  const file = input.files[0];
  if (!file) {
    setBatchInfo('error', '<i class="bi bi-x-circle me-1"></i>Avval .txt yoki .tsv fayl tanlang.');
    return;
  }

  document.getElementById('batchError').classList.add('d-none');
  document.getElementById('batchEmpty').classList.add('d-none');
  document.getElementById('batchResult').classList.add('d-none');
  document.getElementById('batchLoading').classList.remove('d-none');
  document.getElementById('batchBtn').disabled = true;
  setBatchInfo('loading', '<i class="bi bi-hourglass-split me-1"></i>Tokenlar model bilan ajratilmoqda...');

  const threshold = document.getElementById('thresholdSlider').value;
  const formData = new FormData();
  formData.append('file', file);
  formData.append('threshold', threshold);

  try {
    const resp = await fetch('/api/batch/segment/', {
      method: 'POST',
      headers: {'X-CSRFToken': csrfToken()},
      body: formData,
    });
    const data = await resp.json();
    document.getElementById('batchLoading').classList.add('d-none');
    document.getElementById('batchBtn').disabled = false;

    if (data.error) {
      document.getElementById('batchErrorText').textContent = data.error;
      document.getElementById('batchError').classList.remove('d-none');
      setBatchInfo('error', '<i class="bi bi-x-circle me-1"></i>' + data.error);
      return;
    }

    document.getElementById('batchTotal').textContent = data.total_tokens.toLocaleString();
    document.getElementById('batchKeep').textContent = data.keep_tokens.toLocaleString();
    document.getElementById('batchDelete').textContent = data.delete_tokens.toLocaleString();
    document.getElementById('batchPath').textContent = data.path;
    document.getElementById('batchDownloadLink').href = data.download_url;
    const isDel = r => r.action === 'DELETE';
    document.getElementById('batchPreview').innerHTML = data.preview.map(row => `
      <tr style="border-bottom:1px solid rgba(255,255,255,.05);${isDel(row) ? 'background:rgba(239,68,68,.04);' : ''}">
        <td style="padding:7px 10px;font-family:'JetBrains Mono',monospace;white-space:nowrap;color:#f8fafc;">${row.word}</td>
        <td style="padding:7px 10px;">
          <span style="font-size:.7rem;font-weight:700;padding:3px 9px;border-radius:999px;white-space:nowrap;
            ${isDel(row) ? 'background:rgba(239,68,68,.14);color:#fca5a5;border:1px solid rgba(239,68,68,.3);'
                         : 'background:rgba(16,185,129,.12);color:#6ee7b7;border:1px solid rgba(16,185,129,.3);'}">
            ${row.action}
          </span>
        </td>
        <td style="padding:7px 10px;color:#e2e8f0;">${row.segments || '—'}</td>
        <td style="padding:7px 10px;color:#a5b4fc;">${row.tags || '—'}</td>
        <td style="padding:7px 10px;color:#94a3b8;">${row.subtypes || '—'}</td>
        <td style="padding:7px 10px;color:#6ee7b7;font-family:'JetBrains Mono',monospace;">${row.codes || '—'}</td>
        <td style="padding:7px 10px;color:${isDel(row) ? '#fca5a5' : '#64748b'};">${row.comment}</td>
      </tr>
    `).join('');
    document.getElementById('previewCount').textContent = `${data.preview.length} ta qator ko'rsatildi`;
    document.getElementById('batchResult').classList.remove('d-none');
    setBatchInfo('success', `<i class="bi bi-check-circle me-1"></i>${data.name} tayyorlandi — ${data.total_tokens.toLocaleString()} token, ${data.delete_tokens.toLocaleString()} ta DELETE.`);
  } catch (e) {
    document.getElementById('batchLoading').classList.add('d-none');
    document.getElementById('batchBtn').disabled = false;
    document.getElementById('batchErrorText').textContent = 'Tarmoq xatosi: ' + e.message;
    document.getElementById('batchError').classList.remove('d-none');
    setBatchInfo('error', '<i class="bi bi-x-circle me-1"></i>Tarmoq xatosi: ' + e.message);
  }
}
