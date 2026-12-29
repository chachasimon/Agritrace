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
        querySelector: (selector) => selector === 'button[type="submit"]' ? button : message,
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
