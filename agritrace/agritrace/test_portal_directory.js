const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function createDirectory(singular, plural, records, filterNames) {
    const controls = { hidden: true };
    const count = {};
    const noResults = {};
    const search = input();
    const clear = input();
    const filters = filterNames.map((name) => ({ ...input(), dataset: { directoryFilter: name } }));
    const cards = records.map((record) => ({
        textContent: record.text,
        hidden: false,
        getAttribute: (name) => record[name],
        querySelector: () => record.searchText ? { textContent: record.searchText } : null,
    }));
    const directory = {
        dataset: { directorySingular: singular, directoryPlural: plural },
        querySelector: (selector) => ({
            "[data-directory-controls]": controls,
            "[data-directory-search]": search,
            "[data-directory-count]": count,
            "[data-directory-no-results]": noResults,
            "[data-directory-clear]": clear,
        })[selector],
        querySelectorAll: (selector) => selector === "[data-directory-filter]" ? filters : cards,
    };
    return { directory, controls, search, clear, filters, cards, count, noResults };
}

function input() {
    return {
        value: "",
        handlers: {},
        addEventListener(event, handler) { this.handlers[event] = handler; },
        focus() { this.focused = true; },
    };
}

function loadDirectories(...directories) {
    const script = fs.readFileSync(path.join(__dirname, "../public/js/directory-filters.js"), "utf8");
    vm.runInNewContext(script, {
        frappe: { ready: (callback) => callback() },
        document: { querySelectorAll: () => directories.map((item) => item.directory) },
    });
}

test("crop cycles combine search, farm and status filters", () => {
    const cycles = createDirectory("crop cycle", "crop cycles", [
        { text: "Maize Farm A", "data-filter-farm": "Farm A", "data-filter-status": "Growing" },
        { text: "Rice Farm B", "data-filter-farm": "Farm B", "data-filter-status": "Planned" },
    ], ["farm", "status"]);
    loadDirectories(cycles);
    assert.equal(cycles.controls.hidden, false);
    cycles.search.value = "maize";
    cycles.search.handlers.input();
    assert.deepEqual(cycles.cards.map((card) => card.hidden), [false, true]);
    assert.equal(cycles.count.textContent, "1 crop cycle");
    cycles.filters[0].value = "Farm B";
    cycles.filters[0].handlers.change();
    assert.equal(cycles.noResults.hidden, false);
    assert.equal(cycles.count.textContent, "0 crop cycles");
    cycles.search.value = "";
    cycles.search.handlers.input();
    cycles.filters[1].value = "Planned";
    cycles.filters[1].handlers.change();
    assert.deepEqual(cycles.cards.map((card) => card.hidden), [true, false]);
    assert.equal(cycles.noResults.hidden, true);
});

test("My Farms retains status filtering and counts", () => {
    const farms = createDirectory("farm", "farms", [
        { text: "North Farm", "data-filter-status": "Active" },
        { text: "South Farm", "data-filter-status": "Inactive" },
    ], ["status"]);
    loadDirectories(farms);
    farms.filters[0].value = "Active";
    farms.filters[0].handlers.change();
    assert.deepEqual(farms.cards.map((card) => card.hidden), [false, true]);
    assert.equal(farms.count.textContent, "1 farm");
    farms.filters[0].value = "";
    farms.filters[0].handlers.change();
    assert.equal(farms.count.textContent, "2 farms");
});

test("farm search excludes edit form labels and options", () => {
    const farms = createDirectory("farm", "farms", [
        { text: "North Active Edit farm Inactive", searchText: "North Active", "data-filter-status": "Active" },
    ], ["status"]);
    loadDirectories(farms);
    farms.search.value = "Inactive";
    farms.search.handlers.input();
    assert.equal(farms.cards[0].hidden, true);
    farms.search.value = "North";
    farms.search.handlers.input();
    assert.equal(farms.cards[0].hidden, false);
});

test("crop cycle search excludes edit form labels and options", () => {
    const cycles = createDirectory("crop cycle", "crop cycles", [
        { text: "Maize Planned Edit Completed", searchText: "Maize Planned", "data-filter-status": "Planned" },
    ], ["status"]);
    loadDirectories(cycles);
    cycles.search.value = "Completed";
    cycles.search.handlers.input();
    assert.equal(cycles.cards[0].hidden, true);
    cycles.search.value = "Maize";
    cycles.search.handlers.input();
    assert.equal(cycles.cards[0].hidden, false);
});

test("activity search excludes draft edit form fields", () => {
    const activities = createDirectory("activity", "activities", [
        { text: "Planting Planned Edit Completed", searchText: "Planting Planned", "data-filter-status": "Planned" },
    ], ["status"]);
    loadDirectories(activities);
    activities.search.value = "Completed";
    activities.search.handlers.input();
    assert.equal(activities.cards[0].hidden, true);
    activities.search.value = "Planting";
    activities.search.handlers.input();
    assert.equal(activities.cards[0].hidden, false);
});

test("assignment search includes work details but excludes edit form fields", () => {
    const assignments = createDirectory("assignment", "assignments", [
        { text: "Worker A Weeding Cancelled", searchText: "Worker A Weeding", "data-filter-status": "Active" },
    ], ["status"]);
    loadDirectories(assignments);
    assignments.search.value = "Weeding";
    assignments.search.handlers.input();
    assert.equal(assignments.cards[0].hidden, false);
    assignments.search.value = "Cancelled";
    assignments.search.handlers.input();
    assert.equal(assignments.cards[0].hidden, true);
});

test("workers combine search, status and payment type filters", () => {
    const workers = createDirectory("worker", "workers", [
        { text: "Amina Daily", "data-filter-status": "Active", "data-filter-payment": "Daily" },
        { text: "Amani Monthly", "data-filter-status": "Inactive", "data-filter-payment": "Monthly" },
        { text: "Juma Monthly", "data-filter-status": "Active", "data-filter-payment": "Monthly" },
    ], ["status", "payment"]);
    loadDirectories(workers);
    workers.search.value = "am";
    workers.search.handlers.input();
    workers.filters[0].value = "Inactive";
    workers.filters[0].handlers.change();
    workers.filters[1].value = "Monthly";
    workers.filters[1].handlers.change();
    assert.deepEqual(workers.cards.map((card) => card.hidden), [true, false, true]);
    assert.equal(workers.count.textContent, "1 worker");
    workers.filters[1].value = "Daily";
    workers.filters[1].handlers.change();
    assert.equal(workers.noResults.hidden, false);
});

test("financial records combine farm, type and search filters", () => {
    const records = createDirectory("record", "records", [
        { text: "Crop Sales Farm A", "data-filter-farm": "Farm A", "data-filter-type": "Income" },
        { text: "Seeds Farm A", "data-filter-farm": "Farm A", "data-filter-type": "Expense" },
        { text: "Seeds Farm B", "data-filter-farm": "Farm B", "data-filter-type": "Expense" },
    ], ["farm", "type"]);
    loadDirectories(records);
    records.search.value = "seeds";
    records.search.handlers.input();
    records.filters[0].value = "Farm A";
    records.filters[0].handlers.change();
    records.filters[1].value = "Expense";
    records.filters[1].handlers.change();
    assert.deepEqual(records.cards.map((card) => card.hidden), [true, false, true]);
    assert.equal(records.count.textContent, "1 record");
    records.filters[1].value = "Income";
    records.filters[1].handlers.change();
    assert.equal(records.noResults.hidden, false);
    assert.equal(records.count.textContent, "0 records");
});

test("inventory search and farm filters work together", () => {
    const stock = createDirectory("stock record", "stock records", [
        { text: "Maize Seed Store A", "data-filter-farm": "Farm A" },
        { text: "Maize Seed Store B", "data-filter-farm": "Farm B" },
        { text: "Fertilizer Store A", "data-filter-farm": "Farm A" },
    ], ["farm"]);
    loadDirectories(stock);
    stock.search.value = "maize";
    stock.search.handlers.input();
    stock.filters[0].value = "Farm A";
    stock.filters[0].handlers.change();
    assert.deepEqual(stock.cards.map((card) => card.hidden), [false, true, true]);
    assert.equal(stock.count.textContent, "1 stock record");
    stock.search.value = "rice";
    stock.search.handlers.input();
    assert.equal(stock.noResults.hidden, false);
});

test("clearing a no-results search restores that directory without changing another", () => {
    const activities = createDirectory("activity", "activities", [
        { text: "Plant Farm A", "data-filter-farm": "Farm A" },
        { text: "Water Farm B", "data-filter-farm": "Farm B" },
    ], ["farm"]);
    const assignments = createDirectory("assignment", "assignments", [
        { text: "Worker Farm A", "data-filter-farm": "Farm A" },
    ], ["farm"]);
    loadDirectories(activities, assignments);
    activities.search.value = "plant";
    activities.filters[0].value = "Farm B";
    activities.search.handlers.input();
    assignments.search.value = "worker";
    assignments.search.handlers.input();
    assert.equal(activities.noResults.hidden, false);

    activities.clear.handlers.click();
    assert.equal(activities.search.value, "");
    assert.equal(activities.filters[0].value, "");
    assert.deepEqual(activities.cards.map((card) => card.hidden), [false, false]);
    assert.equal(activities.count.textContent, "2 activities");
    assert.equal(activities.noResults.hidden, true);
    assert.equal(activities.search.focused, true);
    assert.equal(assignments.search.value, "worker");
});

test("each portal directory includes its own no-results clear control", () => {
    for (const page of ["my-farms", "crop-planning", "operations", "workers", "financials", "inventory"]) {
        const html = fs.readFileSync(path.join(__dirname, `../www/${page}.html`), "utf8");
        const directories = html.match(/\bdata-directory\s+data-directory-singular/g) || [];
        const clearStates = html.match(/data-directory-no-results hidden>[^]*?data-directory-clear[^]*?<\/div>/g) || [];
        assert.ok(directories.length > 0, `${page} should have a directory`);
        assert.equal(clearStates.length, directories.length, `${page} should have one clear control per directory`);
    }
});
