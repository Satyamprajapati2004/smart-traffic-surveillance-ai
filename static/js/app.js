(function(){
  const $ = (s, r=document) => r.querySelector(s);
  // sidebar toggle (mobile)
  const tg = $('#sidebarToggle'); if (tg) tg.addEventListener('click', () => $('.sidebar').classList.toggle('open'));
  // loading indicator on form submit / long actions
  document.addEventListener('submit', e => {
    const f = e.target; const b = f.querySelector('[type=submit][data-loading]');
    if (b && f.checkValidity()) { b.disabled = true; b.dataset.old = b.innerHTML; b.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>' + (b.dataset.loading || 'Working...'); }
  });
  window.csrfToken = () => (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value;
  window.postJSON = async (url, body) => {
    const r = await fetch(url, {method:'POST', headers:{'X-CSRFToken': window.csrfToken(), 'X-Requested-With':'XMLHttpRequest', 'Content-Type':'application/x-www-form-urlencoded'}, body: new URLSearchParams(body || {})});
    let j = {}; try { j = await r.json(); } catch(e) {} j._status = r.status; return j;
  };
  window.toast = (msg, kind='info') => {
    let box = $('#toasts'); if (!box) { box = document.createElement('div'); box.id = 'toasts'; document.body.appendChild(box); }
    const el = document.createElement('div'); el.className = `toast align-items-center text-bg-${kind} border-0 show mb-2`;
    el.innerHTML = `<div class="d-flex"><div class="toast-body">${msg}</div><button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
    box.appendChild(el); setTimeout(() => el.remove(), 7000);
  };
  // chart defaults
  if (window.Chart) { Chart.defaults.color = '#8da2d0'; Chart.defaults.borderColor = '#1e3266'; Chart.defaults.maintainAspectRatio = false; }
  window.mkChart = (id, cfg) => { const c = document.getElementById(id); return c && window.Chart ? new Chart(c, cfg) : null; };
  window.PALETTE = ['#2f7cf6','#22d3ee','#22c55e','#f59e0b','#a78bfa','#ef4444'];
  // violation notifications
  const bell = $('#notifBadge'); let since = null;
  async function pollNotif() {
    try {
      const r = await fetch('/api/notifications/' + (since ? '?since=' + since : '')); if (!r.ok) return; const j = await r.json();
      if (bell) { bell.textContent = j.pending; bell.classList.toggle('d-none', !j.pending); }
      if (since !== null) j.new.forEach(v => toast(`<b>${v.type}</b> detected${v.camera ? ' on ' + v.camera : ''}${v.plate ? ' - ' + v.plate : ''}. <a class="text-white" href="/violations/">Review</a>`, 'warning'));
      since = j.latest_id;
    } catch (e) {}
  }
  if (bell) { pollNotif(); setInterval(pollNotif, 15000); }
})();
