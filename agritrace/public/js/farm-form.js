frappe.ready(() => {
  document.querySelectorAll('[data-farm-form], [data-cycle-form], [data-activity-form]').forEach((form) => {
    const isCycle = form.hasAttribute('data-cycle-form');
    const isActivity = form.hasAttribute('data-activity-form');
    const label = isActivity ? 'activity' : isCycle ? 'crop cycle' : 'farm';
    const recordName = isActivity ? form.dataset.activityName : isCycle ? form.dataset.cycleName : form.dataset.farmName;
    const farm = form.querySelector('[data-cycle-farm]');
    const plot = form.querySelector('[data-cycle-plot]');
    if (farm && plot) {
      const plotMessage = form.querySelector('[data-cycle-plot-message]');
      const filterPlots = () => {
        let available = 0;
        Array.from(plot.options).forEach((option) => {
          if (!option.value) return;
          const matches = Boolean(farm.value) && option.dataset.farm === farm.value;
          option.hidden = !matches;
          option.disabled = !matches;
          if (matches) available += 1;
        });
        if (plot.selectedOptions[0] && plot.selectedOptions[0].disabled) plot.value = '';
        plotMessage.textContent = farm.value && !available ? 'No accessible active plots for this farm.' : '';
      };
      farm.addEventListener('change', filterPlots);
      filterPlots();
    }
    form.hidden = false;
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const button = form.querySelector('button[type="submit"]');
      const message = form.querySelector('[role="status"]');
      const values = Object.fromEntries(new FormData(form).entries());
      const isEdit = Boolean(recordName);
      button.disabled = true;
      message.textContent = `Saving ${label}...`;
      frappe.call({
        method: `agritrace.agritrace.api.${isEdit ? 'update' : 'create'}_portal_${isActivity ? 'activity' : isCycle ? 'crop_cycle' : 'farm'}`,
        type: 'POST',
        args: {
          ...(isEdit ? { name: recordName, modified: form.dataset.modified } : {}),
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
          if (message.textContent === `Saving ${label}...`) {
            message.textContent = 'Save could not be confirmed. Refresh the page before trying again.';
          }
        },
      });
    });
  });
});
