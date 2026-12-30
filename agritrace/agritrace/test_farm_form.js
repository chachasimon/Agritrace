const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function setup(dataset = {}) {
    let submit;
    let request;
    let reloaded = false;
    const button = { disabled: false };
    const message = { textContent: "" };
    const form = {
        hidden: true,
        dataset,
        fields: [["farm_code", "F1"], ["location", "North"]],
        hasAttribute: (name) => (name === "data-cycle-form" && Boolean(dataset.isCycle))
            || (name === "data-activity-form" && Boolean(dataset.isActivity))
            || (name === "data-assignment-form" && Boolean(dataset.isAssignment))
            || (name === "data-daily-work-form" && Boolean(dataset.isDailyWork)),
        querySelector: (selector) => ({
            'button[type="submit"]': button, '[role="status"]': message,
        })[selector] || null,
        addEventListener: (_event, handler) => { submit = handler; },
    };
    const script = fs.readFileSync(path.join(__dirname, "../public/js/farm-form.js"), "utf8");
    vm.runInNewContext(script, {
        frappe: { ready: (callback) => callback(), call: (options) => { request = options; } },
        document: { querySelectorAll: () => [form] },
        FormData: class { constructor(element) { this.fields = element.fields; } entries() { return this.fields; } },
        window: { location: { reload: () => { reloaded = true; } } },
    });
    return {
        form, button, message, submit: () => submit({ preventDefault() {} }),
        request: () => request, reloaded: () => reloaded,
    };
}

test("create sends form values using POST and reloads after confirmation", () => {
    const page = setup();
    assert.equal(page.form.hidden, false);
    page.submit();
    const request = page.request();
    assert.equal(request.method, "agritrace.agritrace.api.create_portal_farm");
    assert.equal(request.type, "POST");
    assert.deepEqual(JSON.parse(request.args.values), { farm_code: "F1", location: "North" });
    assert.equal(page.button.disabled, true);
    request.callback({ message: { name: "Farm 1" } });
    assert.equal(page.reloaded(), true);
});

test("edit sends the record version and errors remain visible", () => {
    const page = setup({ farmName: "Farm 1", modified: "2026-01-01 10:00:00" });
    page.submit();
    const request = page.request();
    assert.equal(request.method, "agritrace.agritrace.api.update_portal_farm");
    assert.equal(request.args.name, "Farm 1");
    assert.equal(request.args.modified, "2026-01-01 10:00:00");
    request.error();
    assert.match(page.message.textContent, /refresh/i);
    assert.equal(page.button.disabled, false);
    assert.equal(page.reloaded(), false);
});

test("an unconfirmed response does not imply a successful save", () => {
    const page = setup();
    page.submit();
    page.request().callback({});
    assert.match(page.message.textContent, /could not be confirmed/i);
    assert.equal(page.reloaded(), false);
});

test("crop cycle edits submit the record version through the cycle endpoint", () => {
    const page = setup({ isCycle: true, cycleName: "Cycle 1", modified: "2026-01-01 10:00:00" });
    page.submit();
    assert.equal(page.request().method, "agritrace.agritrace.api.update_portal_crop_cycle");
    assert.equal(page.request().args.name, "Cycle 1");
    assert.equal(page.request().args.modified, "2026-01-01 10:00:00");
    assert.equal(page.request().type, "POST");
});

test("crop cycle creation filters plot options by selected farm", () => {
    const options = [
        { value: "", dataset: {} },
        { value: "Plot A", dataset: { farm: "Farm A" } },
        { value: "Plot B", dataset: { farm: "Farm B" } },
    ];
    const farm = { value: "", addEventListener(_event, handler) { this.change = handler; } };
    const plot = { value: "", options, get selectedOptions() { return [options.find((o) => o.value === this.value)]; } };
    const message = {};
    let submit;
    let request;
    const form = {
        hidden: true, dataset: {},
        hasAttribute: (name) => name === "data-cycle-form",
        querySelector: (selector) => ({
            "[data-cycle-farm]": farm, "[data-cycle-plot]": plot,
            "[data-cycle-plot-message]": message,
            'button[type="submit"]': {}, '[role="status"]': {},
        })[selector],
        addEventListener(_event, handler) { submit = handler; },
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js/farm-form.js"), "utf8"), {
        frappe: { ready: (callback) => callback(), call: (options) => { request = options; } },
        document: { querySelectorAll: () => [form] },
        FormData: class { entries() { return []; } },
        window: { location: { reload() {} } },
    });

    assert.equal(options[1].disabled, true);
    farm.value = "Farm A";
    farm.change();
    assert.equal(options[1].disabled, false);
    assert.equal(options[2].disabled, true);
    plot.value = "Plot A";
    farm.value = "Farm B";
    farm.change();
    assert.equal(plot.value, "");
    assert.equal(options[2].disabled, false);
    farm.value = "Farm C";
    farm.change();
    assert.match(message.textContent, /no accessible active plots/i);
    submit({ preventDefault() {} });
    assert.equal(request.method, "agritrace.agritrace.api.create_portal_crop_cycle");
});

test("activity forms use POST and include the version when editing", () => {
    const create = setup({ isActivity: true });
    create.submit();
    assert.equal(create.request().method, "agritrace.agritrace.api.create_portal_activity");
    assert.equal(create.request().type, "POST");
    const edit = setup({ isActivity: true, activityName: "ACT-1", modified: "2026-01-01 10:00:00" });
    edit.submit();
    assert.equal(edit.request().method, "agritrace.agritrace.api.update_portal_activity");
    assert.equal(edit.request().args.name, "ACT-1");
    assert.equal(edit.request().args.modified, "2026-01-01 10:00:00");
    edit.request().error();
    assert.match(edit.message.textContent, /refresh/i);
    assert.equal(edit.reloaded(), false);
});

test("assignment forms send POST requests with the correct record version", () => {
    const create = setup({ isAssignment: true });
    create.submit();
    assert.equal(create.request().method, "agritrace.agritrace.api.create_portal_assignment");
    assert.equal(create.request().type, "POST");
    const edit = setup({ isAssignment: true, assignmentName: "A1", modified: "2026-01-01 10:00:00" });
    edit.submit();
    assert.equal(edit.request().method, "agritrace.agritrace.api.update_portal_assignment");
    assert.equal(edit.request().args.name, "A1");
    assert.equal(edit.request().args.modified, "2026-01-01 10:00:00");
    edit.request().error();
    assert.match(edit.message.textContent, /refresh/i);
});

test("daily work forms post the assignment version and handle unconfirmed results", () => {
    const page = setup({ isDailyWork: true, assignmentName: "A1", modified: "2026-01-01 10:00:00" });
    page.form.fields = [["activity_type", "Weeding"], ["work_date", "2026-01-01"], ["quantity_worked", "1.5"]];
    page.submit();
    const request = page.request();
    assert.equal(request.method, "agritrace.agritrace.api.create_portal_daily_work");
    assert.equal(request.type, "POST");
    assert.equal(request.args.name, "A1");
    assert.equal(request.args.modified, "2026-01-01 10:00:00");
    assert.equal(JSON.parse(request.args.values).quantity_worked, "1.5");
    request.callback({});
    assert.match(page.message.textContent, /could not be confirmed/i);
    assert.equal(page.reloaded(), false);
});

test("daily work correction submits the selected task and assignment version", () => {
    const page = setup({ isDailyWork: true, assignmentName: "A1", taskName: "T1", modified: "version" });
    page.form.fields = [["activity_type", "Weeding"], ["work_date", "2026-01-01"], ["quantity_worked", "2"]];
    page.submit();
    assert.equal(page.request().method, "agritrace.agritrace.api.update_portal_daily_work");
    assert.equal(page.request().args.name, "A1");
    assert.equal(page.request().args.task_name, "T1");
    assert.equal(page.request().args.modified, "version");
    page.request().callback({ message: { name: "A1" } });
    assert.equal(page.reloaded(), true);
});

test("assignment plot and cycle choices follow the selected farm and plot", () => {
    function select(options) {
        return {
            value: "", options,
            handlers: {},
            addEventListener(event, handler) { this.handlers[event] = handler; },
            get selectedOptions() { return [this.options.find((option) => option.value === this.value)]; },
        };
    }
    const farm = select([]);
    const plot = select([
        { value: "", dataset: {} }, { value: "P1", dataset: { farm: "F1" } },
        { value: "P2", dataset: { farm: "F2" } },
    ]);
    const cycle = select([
        { value: "", dataset: {} }, { value: "C1", dataset: { farm: "F1", plot: "P1" } },
        { value: "C2", dataset: { farm: "F2", plot: "P2" } },
    ]);
    const choiceMessage = {};
    const form = {
        dataset: {}, hasAttribute: (name) => name === "data-assignment-form",
        querySelector: (selector) => ({
            "[data-assignment-farm]": farm, "[data-assignment-plot]": plot,
            "[data-assignment-cycle]": cycle, "[data-assignment-choice-message]": choiceMessage,
        })[selector] || null,
        addEventListener() {},
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js/farm-form.js"), "utf8"), {
        frappe: { ready: (callback) => callback() },
        document: { querySelectorAll: () => [form] },
    });
    farm.value = "F1";
    farm.handlers.change();
    assert.equal(plot.options[1].disabled, false);
    assert.equal(plot.options[2].disabled, true);
    assert.equal(cycle.options[1].disabled, false);
    plot.value = "P1";
    cycle.value = "C1";
    farm.value = "F2";
    farm.handlers.change();
    assert.equal(plot.value, "");
    assert.equal(cycle.value, "");
    assert.equal(cycle.options[2].disabled, false);
    plot.value = "P2";
    plot.handlers.change();
    assert.equal(cycle.options[1].disabled, true);
    farm.value = "F3";
    farm.handlers.change();
    assert.match(choiceMessage.textContent, /no accessible plots or crop cycles/i);
});
