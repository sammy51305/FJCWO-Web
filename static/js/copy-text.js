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
    document.body.appendChild(ta);
    ta.select();
    try { ok = document.execCommand('copy'); } catch (err2) { ok = false; }
    document.body.removeChild(ta);
  }
  var label = btn.querySelector('[data-copy-label]');
  if (!label) return;
  var original = label.dataset.original || label.textContent;
  label.dataset.original = original;
  label.textContent = ok ? '已複製' : '複製失敗，請手動選取預覽文字';
  setTimeout(function () { label.textContent = original; }, 2000);
});
