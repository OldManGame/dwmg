const test = require("node:test");
const assert = require("node:assert");
const DWMGSort = require("../web/sort.js");

test("newest first, ties by the next date, missing dates last, otherwise the given order", () => {
  const items = [
    { name: "none", dates: ["", ""] },
    { name: "older", dates: ["2026-12-17", "2026-10-01"] },
    { name: "old", dates: ["2026-12-17", "2026-11-01"] },
    { name: "new", dates: ["2026-12-23", ""] },
    { name: "new too", dates: ["2026-12-23", ""] },
  ];
  assert.deepStrictEqual(DWMGSort.newestFirst(items).map((item) => item.name), ["new", "new too", "old", "older", "none"]);
});

test("a game was added when its first platform was", () => {
  assert.strictEqual(DWMGSort.addedDate([{ added: "2026-12-23" }, { added: "2026-12-17" }]), "2026-12-17");
  assert.strictEqual(DWMGSort.catalogDate([{}, { catalogDate: "2026-11-02" }]), "2026-11-02");
});

test("the newest APK counts, except from apps for many games and options that are switched off", () => {
  const bigApp = { repo: "Big/App", kind: "port" };
  const others = Array.from({ length: 11 }, () => ({ repos: [], options: [bigApp] }));
  const version = { repos: ["a/one", "b/two", "c/none"], options: [bigApp, { repo: "Small/App", kind: "companion" }] };
  const data = {
    gameVersions: [version, ...others],
    repos: { "a/one": { apk: ["v1", "2026-12-01"] }, "b/two": { apk: ["v2", "2026-12-10"] }, "c/none": {} },
    apps: { "big/app": { apk: ["v9", "2026-12-22"] }, "small/app": { apk: ["v3", "2026-12-15"] } },
  };
  const releaseOf = DWMGSort.buildReleaseLookup(data);
  assert.strictEqual(releaseOf(version, () => true), "2026-12-15");
  assert.strictEqual(releaseOf(version, (option) => option.kind === "port"), "2026-12-10");
  assert.strictEqual(releaseOf(others[0], () => true), "");
  data.repos["b/two"].games = 11;
  assert.strictEqual(releaseOf(version, (option) => option.kind === "port"), "2026-12-01");
});
