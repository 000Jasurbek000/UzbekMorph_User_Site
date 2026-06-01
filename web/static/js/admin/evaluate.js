function pct(v) { return (v*100).toFixed(1)+'%'; }
function csrfToken() {
  return document.cookie.split(';').map(c=>c.trim()).find(c=>c.startsWith('csrftoken='))?.split('=')[1]||'';
}

async function doEvaluate() {
  const dataPath = document.getElementById('evalDataPath').value.trim();
  document.getElementById('emptyState').classList.add('d-none');
  document.getElementById('metricsResult').classList.add('d-none');
  document.getElementById('evalError').classList.add('d-none');
  document.getElementById('evalLoading').classList.remove('d-none');
  document.getElementById('evalBtn').disabled = true;

  try {
    const resp = await fetch('/api/evaluate/', {
      method:'POST',
      headers:{'Content-Type':'application/json','X-CSRFToken':csrfToken()},
      body:JSON.stringify({data_path:dataPath}),
    });
    const data = await resp.json();
    document.getElementById('evalLoading').classList.add('d-none');
    document.getElementById('evalBtn').disabled = false;

    if (data.error) {
      document.getElementById('evalErrorText').textContent = data.error;
      document.getElementById('evalError').classList.remove('d-none');
      return;
    }

    document.getElementById('mWordAcc').textContent  = pct(data.word_accuracy);
    document.getElementById('mStateAcc').textContent = pct(data.state_accuracy);
    document.getElementById('mBoundF1').textContent  = data.boundary_f1.toFixed(4);
    document.getElementById('mTotal').textContent    = data.total_words.toLocaleString();
    document.getElementById('mPrec').textContent     = pct(data.boundary_precision);
    document.getElementById('mRecall').textContent   = pct(data.boundary_recall);
    document.getElementById('mConf').textContent     = pct(data.average_confidence);

    document.getElementById('barWordAcc').textContent  = pct(data.word_accuracy);
    document.getElementById('barStateAcc').textContent = pct(data.state_accuracy);
    document.getElementById('barBoundF1').textContent  = pct(data.boundary_f1);

    document.getElementById('metricsResult').classList.remove('d-none');

    requestAnimationFrame(() => {
      document.getElementById('progressWordAcc').style.width  = pct(data.word_accuracy);
      document.getElementById('progressStateAcc').style.width = pct(data.state_accuracy);
      document.getElementById('progressBoundF1').style.width  = pct(data.boundary_f1);
    });
  } catch(e) {
    document.getElementById('evalLoading').classList.add('d-none');
    document.getElementById('evalBtn').disabled = false;
    document.getElementById('evalErrorText').textContent = 'Tarmoq xatosi: ' + e.message;
    document.getElementById('evalError').classList.remove('d-none');
  }
}
