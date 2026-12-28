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

function render(summary) {
    const loading = node();
    const error = node();
    const empty = node();
    const table = node();
    const metrics = Object.fromEntries(
        ["farm_count", "crop_cycle_count", "activity_count", "harvest_count", "expense_count", "income_count"]
            .map((key) => [key, node()])
    );
    const elements = {
        "[data-dashboard-loading]": loading,
        "[data-dashboard-error]": error,
        "[data-dashboard-empty]": empty,
        "[data-recent-activity]": table,
        ...Object.fromEntries(Object.entries(metrics).map(([key, value]) => [`[data-metric="${key}"]`, value])),
    };
    const script = fs.readFileSync(path.join(__dirname, "../public/js/agritrace.js"), "utf8");
    vm.runInNewContext(script, {
        frappe: { ready: (callback) => callback(), call: ({ callback }) => callback({ message: summary }) },
        document: {
            querySelector: (selector) => elements[selector] || null,
            querySelectorAll: () => [],
            createElement: () => node(),
        },
    });
    return { loading, error, empty, table, metrics };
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
    const empty = render({ metrics: {}, farms: [], recent_activity: [] });
    assert.match(empty.table.children[0].children[0].textContent, /No recent/);
    assert.equal(empty.empty.classList.values.has("hidden"), false);
});

test("dashboard displays an error for a missing response", () => {
    const dashboard = render(null);
    assert.equal(dashboard.error.classList.values.has("hidden"), false);
    assert.match(dashboard.error.textContent, /Unable to load/);
});
