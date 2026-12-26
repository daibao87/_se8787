// 沒有這支程式網站也能用；這裡只加上確認視窗與一些便利功能。
document.addEventListener("submit", (event) => {
  const source = event.submitter?.dataset.confirm ? event.submitter : event.target;
  if (source.dataset.confirm && !window.confirm(source.dataset.confirm)) event.preventDefault();
});

document.addEventListener("change", (event) => {
  if (event.target.matches("[data-autosubmit]")) event.target.form.submit();
});

document.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.account) {
    const form = document.querySelector("form");
    form.elements.account.value = button.dataset.account;
    form.elements.password.value = button.dataset.password;
    form.requestSubmit();
  }
  if ("print" in button.dataset) window.print();
});
