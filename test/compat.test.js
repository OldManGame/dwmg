const test = require("node:test");
const assert = require("node:assert");
const DWMGCompat = require("../web/compat.js");

const THOR = 0;
const reported = (all, mine) => ({ reports: { all, by: mine ? { [THOR]: mine } : {} } });

test("device names land on one key", () => {
  assert.equal(DWMGCompat.deviceKey("AYN Thor MAX"), "aynthor");
  assert.equal(DWMGCompat.deviceKey("Ayn Odin3"), DWMGCompat.deviceKey("AYN Odin 3"));
  assert.equal(DWMGCompat.deviceKey("Moorechip Retroid Pocket 6"), "retroidpocket6");
  assert.notEqual(DWMGCompat.deviceKey("AYN Thor Lite"), "aynthor");
});

test("your device and all devices can disagree", () => {
  const [mine, all] = DWMGCompat.evidence(reported([28, 3], [0, 2, "2026-11-26", 1]), null, THOR);
  assert.deepEqual([mine.who, mine.state, mine.text], ["Your device", "bad", "2 of 2 say it's broken"]);
  assert.deepEqual([all.who, all.state, all.text], ["All devices", "good", "28 of 31 say it works"]);
});

test("a project's own claim is not shown as a player report", () => {
  const [mine, all] = DWMGCompat.evidence(null, { devices: { [THOR]: "Tested" } }, THOR);
  assert.equal(mine.state, "claim");
  assert.equal(all.text, "No reports");
});

test("no device known: only the all-devices line", () => {
  assert.deepEqual(DWMGCompat.evidence(reported([1, 0]), null, null).map((line) => [line.who, line.text]), [["All devices", "1 of 1 says it works"]]);
});

test("order: working on your device, project claim, unknown, broken on your device", () => {
  const broken = { id: "broken", repo: reported([28, 3], [0, 2, "", 1]) };
  const unknown = { id: "unknown", repo: {} };
  const claimed = { id: "claimed", app: { devices: { [THOR]: "Tested" } } };
  const works = { id: "works", repo: reported([5, 5], [3, 0, "", 1]) };
  assert.deepEqual(DWMGCompat.order([broken, unknown, claimed, works], THOR).map((choice) => choice.id), ["works", "claimed", "unknown", "broken"]);
});

test("between equal evidence, a released APK comes first", () => {
  assert.deepEqual(DWMGCompat.order([{ id: "none", repo: {} }, { id: "apk", repo: { apk: ["v1", "2026-12-18"] } }], THOR).map((choice) => choice.id), ["apk", "none"]);
});

test("only a choice with enough good reports leads", () => {
  const two = { repo: reported([9, 0], [2, 0, "", 1]) };
  const three = { repo: reported([9, 0], [3, 0, "", 1]) };
  assert.equal(DWMGCompat.leadsForDevice([two, {}], THOR), false);
  assert.equal(DWMGCompat.leadsForDevice([three, {}], THOR), true);
  assert.equal(DWMGCompat.leadsForDevice([three], THOR), false);
});
