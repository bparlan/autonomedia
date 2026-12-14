let returnFocus = null;

export function confirmAction({
    title,
    message,
    confirmLabel = 'Confirm',
    cancelLabel = 'Cancel',
    danger = false,
    focus = 'cancel',
} = {}) {
    const dialog = document.getElementById('action-dialog');
    if (!dialog) return Promise.resolve(window.confirm(message || title || 'Continue?'));

    const titleNode = document.getElementById('action-dialog-title');
    const messageNode = document.getElementById('action-dialog-message');
    const cancelButton = document.getElementById('action-dialog-cancel');
    const confirmButton = document.getElementById('action-dialog-confirm');

    titleNode.textContent = title || 'Confirm action';
    messageNode.textContent = message || '';
    cancelButton.textContent = cancelLabel;
    confirmButton.textContent = confirmLabel;
    confirmButton.classList.toggle('danger', danger);
    confirmButton.classList.toggle('primary', !danger);

    returnFocus = document.activeElement;
    if (dialog.open) dialog.close('cancel');
    dialog.returnValue = '';

    return new Promise((resolve) => {
        const close = () => {
            dialog.removeEventListener('close', close);
            if (returnFocus && typeof returnFocus.focus === 'function') {
                returnFocus.focus();
            }
            returnFocus = null;
            resolve(dialog.returnValue === 'confirm');
        };

        dialog.addEventListener('close', close, { once: true });
        dialog.showModal();
        (focus === 'confirm' ? confirmButton : cancelButton).focus();
    });
}
