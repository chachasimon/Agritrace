frappe.ready(() => {
  document.querySelectorAll('[data-work-approval]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const date = form.dataset.workDate;
      if (!window.confirm(`Approve the completed tasks for ${date}? This records or submits Present attendance for the worker.`)) {
        return;
      }

      const button = form.querySelector('button');
      const message = form.querySelector('[role="status"]');
      button.disabled = true;
      message.textContent = 'Submitting approval...';
      frappe.call({
        method: 'agritrace.agritrace.worker_payroll.approve_daily_work_date',
        type: 'POST',
        args: { assignment_name: form.dataset.assignment, work_date: date },
        callback: (response) => {
          if (!response.message || !response.message.attendance) {
            message.textContent = 'Unable to confirm the result. Refresh the page before trying again.';
            return;
          }
          message.textContent = `Approved ${response.message.approved_tasks} task(s). Attendance ${response.message.attendance} recorded.`;
        },
        error: () => {
          message.textContent = 'Approval was not confirmed. Review the error and refresh before trying again.';
        },
        always: () => {
          if (message.textContent === 'Submitting approval...') {
            message.textContent = 'Approval was not confirmed. Review the error and refresh before trying again.';
          }
        },
      });
    });
    form.hidden = false;
  });
  document.querySelectorAll('[data-work-delete]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (!window.confirm('Remove this unapproved work task? This cannot be undone.')) return;
      const button = form.querySelector('button');
      const message = form.querySelector('[role="status"]');
      button.disabled = true;
      message.textContent = 'Removing work...';
      frappe.call({
        method: 'agritrace.agritrace.api.delete_portal_daily_work',
        type: 'POST',
        args: { name: form.dataset.assignment, task_name: form.dataset.taskName, modified: form.dataset.modified },
        callback: (response) => {
          if (!response.message || !response.message.name) {
            message.textContent = 'Removal could not be confirmed. Refresh the page before trying again.';
            return;
          }
          message.textContent = 'Removed. Refreshing...';
          window.location.reload();
        },
        error: () => {
          message.textContent = 'Removal failed or could not be confirmed. Review the error and refresh before retrying.';
          button.disabled = false;
        },
        always: () => {
          if (message.textContent === 'Removing work...') {
            message.textContent = 'Removal could not be confirmed. Refresh the page before trying again.';
          }
        },
      });
    });
    form.hidden = false;
  });
});
