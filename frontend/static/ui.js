let returnFocus = null;

function actionDialogNodes() {
    return {
        dialog: document.getElementById('action-dialog'),
        title: document.getElementById('action-dialog-title'),
        message: document.getElementById('action-dialog-message'),
        field: document.getElementById('action-dialog-field'),
        label: document.getElementById('action-dialog-label'),
        input: document.getElementById('action-dialog-input'),
        cancel: document.getElementById('action-dialog-cancel'),
        confirm: document.getElementById('action-dialog-confirm'),
    };
}

function runActionDialog({
    mode,
    title,
    message,
    label = 'Value',
    value = '',
    confirmLabel,
    cancelLabel = 'Cancel',
    danger = false,
    focus,
}) {
    const nodes = actionDialogNodes();
    if (!nodes.dialog) {
        if (mode === 'prompt') return Promise.resolve(window.prompt(message || title || '', value));
        if (mode === 'confirm') return Promise.resolve(window.confirm(message || title || 'Continue?'));
        window.alert(message || title || '');
        return Promise.resolve();
    }

    nodes.title.textContent = title || 'Confirm action';
    nodes.message.textContent = message || '';
    nodes.message.hidden = !message;
    nodes.field.hidden = mode !== 'prompt';
    nodes.label.textContent = label;
    nodes.input.value = mode === 'prompt' ? value : '';
    nodes.cancel.textContent = cancelLabel;
    nodes.cancel.hidden = mode === 'notice';
    nodes.confirm.textContent = confirmLabel || (mode === 'notice' ? 'OK' : 'Confirm');
    nodes.confirm.classList.toggle('danger', danger);
    nodes.confirm.classList.toggle('primary', !danger);

    returnFocus = document.activeElement;
    if (nodes.dialog.open) nodes.dialog.close('cancel');
    nodes.dialog.returnValue = '';

    return new Promise((resolve) => {
        const onKeydown = (event) => {
            if (event.key !== 'Enter' || mode !== 'prompt') return;
            event.preventDefault();
            nodes.dialog.close('confirm');
        };
        const close = () => {
            nodes.dialog.removeEventListener('close', close);
            nodes.input.removeEventListener('keydown', onKeydown);
            if (returnFocus && typeof returnFocus.focus === 'function') {
                returnFocus.focus();
            }
            returnFocus = null;
            const confirmed = nodes.dialog.returnValue === 'confirm';
            if (mode === 'prompt') resolve(confirmed ? nodes.input.value : null);
            else if (mode === 'confirm') resolve(confirmed);
            else resolve();
        };

        nodes.dialog.addEventListener('close', close, { once: true });
        nodes.input.addEventListener('keydown', onKeydown);
        nodes.dialog.showModal();
        if (mode === 'prompt') {
            nodes.input.focus();
            nodes.input.select();
        } else {
            const target = focus === 'confirm' || mode === 'notice' ? nodes.confirm : nodes.cancel;
            target.focus();
        }
    });
}

export function confirmAction({
    title,
    message,
    confirmLabel = 'Confirm',
    cancelLabel = 'Cancel',
    danger = false,
    focus = 'cancel',
} = {}) {
    return runActionDialog({
        mode: 'confirm',
        title,
        message,
        confirmLabel,
        cancelLabel,
        danger,
        focus,
    });
}

export function noticeAction({
    title = 'Notice',
    message = '',
    confirmLabel = 'OK',
} = {}) {
    return runActionDialog({ mode: 'notice', title, message, confirmLabel });
}

export function promptAction({
    title = 'Enter a value',
    message = '',
    label = 'Value',
    value = '',
    confirmLabel = 'Save',
    danger = false,
} = {}) {
    return runActionDialog({
        mode: 'prompt',
        title,
        message,
        label,
        value,
        confirmLabel,
        danger,
    });
}
