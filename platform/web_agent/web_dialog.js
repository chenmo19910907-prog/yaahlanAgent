/**
 * 全站 H5 确认/提示/输入框，替代 window.alert / confirm / prompt。
 */
(function webAgentDialogModule(global) {
  let dialogFinish = null;
  let keyHandler = null;

  function refs() {
    return {
      modal: document.getElementById('web-app-dialog-modal'),
      title: document.getElementById('web-app-dialog-title'),
      message: document.getElementById('web-app-dialog-message'),
      input: document.getElementById('web-app-dialog-input'),
      cancel: document.getElementById('web-app-dialog-cancel'),
      submit: document.getElementById('web-app-dialog-submit'),
    };
  }

  function finishDialog(value) {
    const finish = dialogFinish;
    dialogFinish = null;
    const r = refs();
    if (keyHandler) {
      document.removeEventListener('keydown', keyHandler);
      keyHandler = null;
    }
    if (r.modal) {
      r.modal.classList.remove('open');
      global.setTimeout(() => {
        if (r.modal) r.modal.hidden = true;
      }, 200);
    }
    if (finish) finish(value);
  }

  function openShell() {
    const r = refs();
    if (!r.modal) return false;
    r.modal.hidden = false;
    requestAnimationFrame(() => r.modal.classList.add('open'));
    return true;
  }

  function confirm(message, options) {
    const opts = options || {};
    const r = refs();
    if (!r.modal) return Promise.resolve(global.confirm(message));
    const title = opts.title != null ? String(opts.title) : '请确认';
    return new Promise((resolve) => {
      dialogFinish = (value) => resolve(!!value);
      r.title.textContent = title;
      r.message.hidden = false;
      r.message.textContent = String(message || '');
      r.input.hidden = true;
      r.cancel.hidden = false;
      r.cancel.textContent = opts.cancelLabel || '取消';
      r.submit.textContent = opts.confirmLabel || '确定';
      r.cancel.onclick = () => finishDialog(false);
      r.submit.onclick = () => finishDialog(true);
      r.modal.onclick = (event) => {
        if (event.target === r.modal) finishDialog(false);
      };
      keyHandler = (event) => {
        if (event.key === 'Escape') finishDialog(false);
      };
      document.addEventListener('keydown', keyHandler);
      openShell();
      r.submit.focus();
    });
  }

  function alert(message, options) {
    const opts = options || {};
    const r = refs();
    if (!r.modal) {
      global.alert(message);
      return Promise.resolve();
    }
    const title = opts.title != null ? String(opts.title) : '提示';
    return new Promise((resolve) => {
      dialogFinish = () => resolve();
      r.title.textContent = title;
      r.message.hidden = false;
      r.message.textContent = String(message || '');
      r.input.hidden = true;
      r.cancel.hidden = true;
      r.submit.textContent = opts.confirmLabel || '好';
      r.submit.onclick = () => finishDialog();
      r.modal.onclick = (event) => {
        if (event.target === r.modal) finishDialog();
      };
      keyHandler = (event) => {
        if (event.key === 'Escape' || event.key === 'Enter') finishDialog();
      };
      document.addEventListener('keydown', keyHandler);
      openShell();
      r.submit.focus();
    });
  }

  function prompt(title, defaultValue, options) {
    const opts = options || {};
    const r = refs();
    const promptTitle = title != null ? String(title) : '请输入';
    if (!r.modal) return Promise.resolve(global.prompt(promptTitle, defaultValue || ''));
    return new Promise((resolve) => {
      dialogFinish = resolve;
      r.title.textContent = opts.dialogTitle || promptTitle;
      r.message.hidden = opts.message ? false : true;
      r.message.textContent = opts.message ? String(opts.message) : '';
      r.input.hidden = false;
      r.input.value = defaultValue != null ? String(defaultValue) : '';
      r.cancel.hidden = false;
      r.cancel.textContent = opts.cancelLabel || '取消';
      r.submit.textContent = opts.confirmLabel || '确定';
      r.cancel.onclick = () => finishDialog(null);
      r.submit.onclick = () => finishDialog(r.input.value);
      r.modal.onclick = (event) => {
        if (event.target === r.modal) finishDialog(null);
      };
      keyHandler = (event) => {
        if (event.key === 'Escape') finishDialog(null);
        if (event.key === 'Enter' && !r.input.hidden) {
          event.preventDefault();
          finishDialog(r.input.value);
        }
      };
      document.addEventListener('keydown', keyHandler);
      openShell();
      r.input.focus();
      r.input.select();
    });
  }

  global.WebAgentDialog = { confirm, alert, prompt };
})(window);