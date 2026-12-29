const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function node() {
    return {
        textContent: "",
        children: [],
        classList: {
            values: new Set(["hidden"]),
            add(value) { this.values.add(value); },
            remove(value) { this.values.delete(value); },
        },
        appendChild(child) { this.children.push(child); },
        replaceChildren() { this.children = []; },
    };
}

function render(summary, requestError) {
    const loading = node();
    const error = node();
    const empty = node();
    const table = node();
    const activities = node();
    const harvests = node();
    const metrics = Object.fromEntries(
        ["farm_count", "crop_cycle_count", "activity_count", "harvest_count", "expense_count", "income_count"]
            .map((key) => [key, node()])
    );
    const elements = {
        "[data-dashboard-loading]": loading,
        "[data-dashboard-error]": error,
        "[data-dashboard-empty]": empty,
        "[data-recent-activity]": table,
        "[data-upcoming-activities]": activities,
        "[data-upcoming-harvests]": harvests,
        ...Object.fromEntries(Object.entries(metrics).map(([key, value]) => [`[data-metric="${key}"]`, value])),
    };
    const script = fs.readFileSync(path.join(__dirname, "../public/js/agritrace.js"), "utf8");
    vm.runInNewContext(script, {
        frappe: {
            ready: (callback) => callback(),
            call: ({ callback, error: onError }) => requestError ? onError(requestError) : callback({ message: summary }),
        },
        document: {
            querySelector: (selector) => elements[selector] || null,
            querySelectorAll: () => [],
            createElement: () => node(),
        },
    });
    return { loading, error, empty, table, activities, harvests, metrics };
}

test("dashboard distinguishes unavailable data and displays harvest fields safely", () => {
    const dashboard = render({
        metrics: { farm_count: 0, income_count: null, expense_count: 2 },
        farms: [],
        recent_activity: [{ name: "<img onerror=alert(1)>", farm: "Farm A", total_quantity: 0, uom: "kg" }],
    });
    assert.equal(dashboard.metrics.farm_count.textContent, 0);
    assert.equal(dashboard.metrics.income_count.textContent, "Unavailable");
    assert.equal(dashboard.metrics.expense_count.textContent, 2);
    assert.equal(dashboard.table.children[0].children[0].textContent, "<img onerror=alert(1)>");
    assert.equal(dashboard.table.children[0].children[3].textContent, "0 kg");
    assert.equal(dashboard.empty.classList.values.has("hidden"), true);
});

test("dashboard does not confuse inaccessible harvests with an empty list", () => {
    const unavailable = render({ metrics: {}, farms: [], recent_activity: null });
    assert.match(unavailable.table.children[0].children[0].textContent, /unavailable/);
    assert.equal(unavailable.empty.classList.values.has("hidden"), true);
    const empty = render({
        metrics: {}, farms: [], recent_activity: [], upcoming_activities: [], upcoming_harvests: [],
    });
    assert.match(empty.table.children[0].children[0].textContent, /No recent/);
    assert.equal(empty.empty.classList.values.has("hidden"), false);
});

test("dashboard displays an error for a missing response", () => {
    const dashboard = render(null);
    assert.equal(dashboard.error.classList.values.has("hidden"), false);
    assert.match(dashboard.error.textContent, /Unable to load/);
    assert.match(dashboard.activities.children[0].textContent, /could not be loaded/);
});

test("upcoming dates render safely even when no recent harvests exist", () => {
    const dashboard = render({
        metrics: {}, farms: [], recent_activity: [],
        upcoming_activities: [{
            name: "A1", activity_title: "<script>bad</script>", activity_date: "2026-06-30",
            farm: "North", select_lplq: "Planned",
        }],
        upcoming_harvests: [{
            name: "C1", crop_cycle_name: "Season 1", crop: "Maize",
            expected_harvest_date: "2026-07-01", farm: "North", status: "Growing",
        }],
    });
    assert.equal(dashboard.activities.children[0].children[0].children[0].textContent, "<script>bad</script>");
    assert.equal(dashboard.activities.children[0].children[1].textContent, "2026-06-30");
    assert.equal(dashboard.harvests.children[0].children[0].children[0].textContent, "Maize");
    assert.equal(dashboard.harvests.children[0].children[1].textContent, "2026-07-01");
    assert.equal(dashboard.empty.classList.values.has("hidden"), true);
});

test("upcoming empty and permission-denied states are distinct", () => {
    const dashboard = render({
        metrics: {}, farms: [], recent_activity: [], upcoming_activities: [], upcoming_harvests: null,
    });
    assert.match(dashboard.activities.children[0].textContent, /No upcoming/);
    assert.match(dashboard.harvests.children[0].textContent, /unavailable/);
    assert.equal(dashboard.empty.classList.values.has("hidden"), true);
});

test("upcoming panels stop loading when the request fails", () => {
    const dashboard = render(null, new Error("Network error"));
    assert.match(dashboard.error.textContent, /Network error/);
    assert.match(dashboard.activities.children[0].textContent, /could not be loaded/);
    assert.match(dashboard.harvests.children[0].textContent, /could not be loaded/);
});
