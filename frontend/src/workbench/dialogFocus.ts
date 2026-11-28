export function dismissDialog(dialog: HTMLDialogElement | null, trigger: HTMLButtonElement, onClose: () => void) {
  // Release the native modal's focus trap before returning focus to the opener.
  dialog?.close();
  if (trigger.isConnected && trigger.getClientRects().length > 0 && getComputedStyle(trigger).visibility === 'visible') {
    trigger.focus();
  }
  onClose();
}
