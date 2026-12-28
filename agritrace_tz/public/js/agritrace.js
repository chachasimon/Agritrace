frappe.ready(() => {
  const menuButton = document.querySelector('[data-mobile-menu]');
  const navMenu = document.querySelector('[data-nav-menu]');

  if (menuButton && navMenu) {
    menuButton.addEventListener('click', () => {
      navMenu.classList.toggle('nav-open');
    });
  }

  const yearNode = document.querySelector('[data-current-year]');
  if (yearNode) {
    yearNode.textContent = new Date().getFullYear();
  }

  document.querySelectorAll('.nav-item').forEach((item) => {
    item.addEventListener('click', () => {
      document.querySelectorAll('.nav-item').forEach((nav) => nav.classList.remove('active'));
      item.classList.add('active');
    });
  });

  const dashboardLoading = document.querySelector('[data-dashboard-loading]');
  const dashboardError = document.querySelector('[data-dashboard-error]');
  const dashboardEmpty = document.querySelector('[data-dashboard-empty]');
  const recentActivityTable = document.querySelector('[data-recent-activity]');

  if (dashboardLoading && dashboardError && dashboardEmpty && recentActivityTable) {
    const setMetric = (key, value) => {
      const metric = document.querySelector(`[data-metric="${key}"]`);
      if (metric) {
        metric.textContent = value;
      }
    };

    frappe.call({
      method: 'agritrace_tz.agritrace_tz.api.get_farmer_dashboard_summary',
      callback: (response) => {
        dashboardLoading.classList.add('hidden');

        if (response.exc) {
          dashboardError.textContent = 'Unable to load your farm dashboard. Please log in again.';
          dashboardError.classList.remove('hidden');
          return;
        }

        const summary = response.message;
        if (!summary || !summary.metrics) {
          dashboardError.textContent = 'Unable to load your farm dashboard. Please try again.';
          dashboardError.classList.remove('hidden');
          return;
        }
        const metrics = summary.metrics;
        const farms = summary.farms;
        const recent = summary.recent_activity;

        ['farm_count', 'crop_cycle_count', 'activity_count', 'harvest_count', 'expense_count', 'income_count']
          .forEach((key) => setMetric(key, metrics[key] == null ? 'Unavailable' : metrics[key]));

        if (Array.isArray(farms) && Array.isArray(recent) && !farms.length && !recent.length) {
          dashboardEmpty.classList.remove('hidden');
        }

        recentActivityTable.replaceChildren();
        if (!Array.isArray(recent) || !recent.length) {
          const row = document.createElement('tr');
          const cell = document.createElement('td');
          cell.colSpan = 4;
          cell.textContent = !Array.isArray(recent)
            ? 'Harvest records are unavailable for your account.'
            : 'No recent harvest records are available.';
          row.appendChild(cell);
          recentActivityTable.appendChild(row);
          return;
        }
        recent.forEach((harvest) => {
          const row = document.createElement('tr');
          const quantity = harvest.total_quantity == null
            ? 'Not recorded'
            : `${harvest.total_quantity} ${harvest.uom || '(unit not recorded)'}`;
          [harvest.name || 'Harvest record', harvest.farm || '—', harvest.harvest_date || '—', quantity]
            .forEach((value) => {
              const cell = document.createElement('td');
              cell.textContent = value;
              row.appendChild(cell);
            });
          recentActivityTable.appendChild(row);
        });
      },
      error: (err) => {
        dashboardLoading.classList.add('hidden');
        dashboardError.textContent = err && err.message ? err.message : 'Unable to load your dashboard right now.';
        dashboardError.classList.remove('hidden');
      },
    });
  }
});
