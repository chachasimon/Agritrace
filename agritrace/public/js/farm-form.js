frappe.ready(() => {
  document.querySelectorAll('[data-farm-form], [data-cycle-form], [data-activity-form], [data-assignment-form], [data-daily-work-form]').forEach((form) => {
    const isCycle = form.hasAttribute('data-cycle-form');
    const isActivity = form.hasAttribute('data-activity-form');
    const isAssignment = form.hasAttribute('data-assignment-form');
    const isDailyWork = form.hasAttribute('data-daily-work-form');
    const label = isDailyWork ? 'daily work' : isAssignment ? 'assignment' : isActivity ? 'activity' : isCycle ? 'crop cycle' : 'farm';
    const recordName = isDailyWork || isAssignment ? form.dataset.assignmentName : isActivity ? form.dataset.activityName
      : isCycle ? form.dataset.cycleName : form.dataset.farmName;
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
    const assignmentFarm = form.querySelector('[data-assignment-farm]');
    const assignmentPlot = form.querySelector('[data-assignment-plot]');
    const assignmentCycle = form.querySelector('[data-assignment-cycle]');
    if (assignmentFarm && assignmentPlot && assignmentCycle) {
      const choiceMessage = form.querySelector('[data-assignment-choice-message]');
      const filterChoices = () => {
        let plotCount = 0;
        let cycleCount = 0;
        Array.from(assignmentPlot.options).forEach((option) => {
          if (!option.value) return;
          const matches = Boolean(assignmentFarm.value) && option.dataset.farm === assignmentFarm.value;
          option.hidden = !matches;
          option.disabled = !matches;
          if (matches) plotCount += 1;
        });
        if (assignmentPlot.selectedOptions[0] && assignmentPlot.selectedOptions[0].disabled) assignmentPlot.value = '';
        Array.from(assignmentCycle.options).forEach((option) => {
          if (!option.value) return;
          const matches = Boolean(assignmentFarm.value) && option.dataset.farm === assignmentFarm.value
            && (!assignmentPlot.value || option.dataset.plot === assignmentPlot.value);
          option.hidden = !matches;
          option.disabled = !matches;
          if (matches) cycleCount += 1;
        });
        if (assignmentCycle.selectedOptions[0] && assignmentCycle.selectedOptions[0].disabled) assignmentCycle.value = '';
        const missing = [];
        if (assignmentFarm.value && !plotCount) missing.push('plots');
        if (assignmentFarm.value && !cycleCount) missing.push('crop cycles');
        choiceMessage.textContent = missing.length ? `No accessible ${missing.join(' or ')} for this selection.` : '';
      };
      assignmentFarm.addEventListener('change', filterChoices);
      assignmentPlot.addEventListener('change', filterChoices);
      filterChoices();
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
        method: `agritrace.agritrace.api.${isDailyWork ? (form.dataset.taskName ? 'update' : 'create') : isEdit ? 'update' : 'create'}_portal_${isDailyWork ? 'daily_work' : isAssignment ? 'assignment' : isActivity ? 'activity' : isCycle ? 'crop_cycle' : 'farm'}`,
        type: 'POST',
        args: {
          ...(isEdit ? { name: recordName, modified: form.dataset.modified } : {}),
          ...(isDailyWork && form.dataset.taskName ? { task_name: form.dataset.taskName } : {}),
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
