document.addEventListener("click", (event) => {
  const trigger = event.target.closest("[data-open-dialog], [data-close-dialog]");
  if (!trigger) return;

  if (trigger.hasAttribute("data-close-dialog")) {
    trigger.closest("dialog").close();
    return;
  }

  const dialog = document.getElementById(trigger.dataset.openDialog);
  if (dialog && !dialog.open) dialog.showModal();
});
