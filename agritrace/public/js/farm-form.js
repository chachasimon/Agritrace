frappe.ready(() => {
  document.querySelectorAll('[data-farm-form]').forEach((form) => {
    form.hidden = false;
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const button = form.querySelector('button[type="submit"]');
      const message = form.querySelector('[role="status"]');
      const values = Object.fromEntries(new FormData(form).entries());
      const isEdit = Boolean(form.dataset.farmName);
      button.disabled = true;
      message.textContent = 'Saving farm...';
      frappe.call({
        method: isEdit
          ? 'agritrace.agritrace.api.update_portal_farm'
          : 'agritrace.agritrace.api.create_portal_farm',
        type: 'POST',
        args: {
          ...(isEdit ? { name: form.dataset.farmName, modified: form.dataset.modified } : {}),
          values: JSON.stringify(values),
        },
        callback: (response) => {
          if (!response.message || !response.message.name) {
            message.textContent = 'Save could not be confirmed. Refresh the page before trying again.';
            return;
          }
          message.textContent = 'Saved. Refreshing...';
          window.location.reload();
        },
        error: () => {
          message.textContent = 'Save failed or could not be confirmed. Review the error and refresh before retrying.';
          button.disabled = false;
        },
        always: () => {
          if (message.textContent === 'Saving farm...') {
            message.textContent = 'Save could not be confirmed. Refresh the page before trying again.';
          }
        },
      });
    });
  });
});
