// 「複製 LINE 訊息」等複製按鈕：<button data-copy-target="元素 id">，複製該元素的文字（原樣保留換行與空白）。
// 按鈕裡有 [data-copy-label] 時，成功後暫時改成「已複製」。
document.addEventListener('click', async function (e) {
  var btn = e.target.closest('[data-copy-target]');
  if (!btn) return;
  var source = document.getElementById(btn.dataset.copyTarget);
  if (!source) return;
  var text = source.textContent;
  var ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch (err) {
    // 舊瀏覽器或非 https：退回暫時的 textarea ＋ execCommand
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    // 放在按鈕所在的小視窗裡：Bootstrap modal 會把焦點拉回視窗內，放在 body 會讓選取失效、複製到空字串
    var host = btn.closest('.modal') || document.body;
    host.appendChild(ta);
    ta.select();
    try { ok = document.execCommand('copy'); } catch (err2) { ok = false; }
    host.removeChild(ta);
  }
  var label = btn.querySelector('[data-copy-label]');
  if (!label) return;
  var original = label.dataset.original || label.textContent;
  label.dataset.original = original;
  label.textContent = ok ? '已複製' : '複製失敗，請手動選取預覽文字';
  setTimeout(function () { label.textContent = original; }, 2000);
});

// 「複製…訊息」按鈕的懸停說明（Bootstrap tooltip，data-bs-toggle="tooltip"）
document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
  if (window.bootstrap) new bootstrap.Tooltip(el);
});

// 「預覽」按鈕（data-copy-preview="來源 id"）：把內容填進共用小視窗（#copy-line-modal）再打開，
// 視窗裡的「複製」改指向同一個來源
document.addEventListener('click', function (e) {
  var btn = e.target.closest('[data-copy-preview]');
  var modalEl = document.getElementById('copy-line-modal');
  if (!btn || !modalEl || !window.bootstrap) return;
  var source = document.getElementById(btn.dataset.copyPreview);
  if (!source) return;
  modalEl.querySelector('.modal-title').textContent = btn.dataset.previewTitle || '預覽';
  modalEl.querySelector('[data-copy-modal-text]').textContent = source.textContent;
  modalEl.querySelector('.modal-footer [data-copy-target]').dataset.copyTarget = source.id;
  bootstrap.Modal.getOrCreateInstance(modalEl).show();
});
