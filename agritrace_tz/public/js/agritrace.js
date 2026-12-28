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
  const upcomingActivities = document.querySelector('[data-upcoming-activities]');
  const upcomingHarvests = document.querySelector('[data-upcoming-harvests]');

  if (dashboardLoading && dashboardError && dashboardEmpty && recentActivityTable) {
    const setMetric = (key, value) => {
      const metric = document.querySelector(`[data-metric="${key}"]`);
      if (metric) {
        metric.textContent = value;
      }
    };

    const showUpcoming = (list, records, emptyMessage, unavailableMessage, describe) => {
      if (!list) return;
      list.replaceChildren();
      if (!Array.isArray(records) || !records.length) {
        const item = document.createElement('li');
        item.textContent = Array.isArray(records) ? emptyMessage : unavailableMessage;
        list.appendChild(item);
        return;
      }
      records.forEach((record) => {
        const [title, details, date] = describe(record);
        const item = document.createElement('li');
        const description = document.createElement('div');
        const heading = document.createElement('strong');
        const detail = document.createElement('small');
        const badge = document.createElement('span');
        heading.textContent = title;
        detail.textContent = details;
        badge.className = 'meta-badge';
        badge.textContent = date;
        description.appendChild(heading);
        description.appendChild(detail);
        item.appendChild(description);
        item.appendChild(badge);
        list.appendChild(item);
      });
    };

    const showUpcomingError = () => {
      showUpcoming(upcomingActivities, null, '', 'Activities could not be loaded.', () => []);
      showUpcoming(upcomingHarvests, null, '', 'Harvest dates could not be loaded.', () => []);
    };

    frappe.call({
      method: 'agritrace_tz.agritrace_tz.api.get_farmer_dashboard_summary',
      callback: (response) => {
        dashboardLoading.classList.add('hidden');

        if (response.exc) {
          dashboardError.textContent = 'Unable to load your farm dashboard. Please log in again.';
          dashboardError.classList.remove('hidden');
          showUpcomingError();
          return;
        }

        const summary = response.message;
        if (!summary || !summary.metrics) {
          dashboardError.textContent = 'Unable to load your farm dashboard. Please try again.';
          dashboardError.classList.remove('hidden');
          showUpcomingError();
          return;
        }
        const metrics = summary.metrics;
        const farms = summary.farms;
        const recent = summary.recent_activity;
        const activities = summary.upcoming_activities;
        const harvests = summary.upcoming_harvests;

        ['farm_count', 'crop_cycle_count', 'activity_count', 'harvest_count', 'expense_count', 'income_count']
          .forEach((key) => setMetric(key, metrics[key] == null ? 'Unavailable' : metrics[key]));

        if ([farms, recent, activities, harvests].every((rows) => Array.isArray(rows) && !rows.length)) {
          dashboardEmpty.classList.remove('hidden');
        }

        showUpcoming(upcomingActivities, activities, 'No upcoming activities are available.',
          'Activities are unavailable for your account.', (activity) => [
            activity.activity_title || activity.activity_type || activity.name,
            `${activity.farm || 'Farm not recorded'} · ${activity.select_lplq}`,
            activity.activity_date,
          ]);
        showUpcoming(upcomingHarvests, harvests, 'No upcoming expected harvest dates are available.',
          'Harvest dates are unavailable for your account.', (cycle) => [
            cycle.crop || cycle.crop_cycle_name || cycle.name,
            `${cycle.crop_cycle_name || cycle.name} · ${cycle.farm || 'Farm not recorded'} · ${cycle.status}`,
            cycle.expected_harvest_date,
          ]);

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
        showUpcomingError();
      },
    });
  }
});
