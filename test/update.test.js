const test = require("node:test");
const assert = require("node:assert");
const DWMGUpdate = require("../web/update.js");

const release = (version, summary = "Live data") => ({ app: { version, summary }, appTooOld: false });

test("versions compare number by number", () => {
  assert.strictEqual(DWMGUpdate.isNewer("0.10", "0.9"), true);
  assert.strictEqual(DWMGUpdate.isNewer("1.0.1", "1.0"), true);
  assert.strictEqual(DWMGUpdate.isNewer("0.2", "0.2"), false);
  assert.strictEqual(DWMGUpdate.isNewer("0.2.0", "0.2"), false);
  assert.strictEqual(DWMGUpdate.isNewer("0.1", "0.2"), false);
});

test("anything that is not a version number is ignored", () => {
  ["nightly", "1.0-beta", "v2", "", "2.", undefined, null, 3].forEach((nonsense) => {
    assert.strictEqual(DWMGUpdate.isNewer(nonsense, "0.1"), false, String(nonsense));
    assert.strictEqual(DWMGUpdate.releaseUrl(nonsense), null, String(nonsense));
  });
});

test("Not now hides one version and the next one shows", () => {
  assert.deepStrictEqual(DWMGUpdate.notice(release("0.2"), "0.1", ""), { text: "DWMG 0.2 is available: Live data", version: "0.2" });
  assert.strictEqual(DWMGUpdate.notice(release("0.2"), "0.1", "0.2"), null);
  assert.strictEqual(DWMGUpdate.notice(release("0.3", ""), "0.1", "0.2").text, "DWMG 0.3 is available");
});

test("no line without a newer release", () => {
  assert.strictEqual(DWMGUpdate.notice({ appTooOld: false }, "0.1", ""), null);
  assert.strictEqual(DWMGUpdate.notice(release("0.1"), "0.1", ""), null);
});

test("an app too old for the lists says so even after Not now, until dismissed", () => {
  const tooOld = { ...release("0.2"), appTooOld: true };
  assert.deepStrictEqual(DWMGUpdate.notice(tooOld, "0.1", "0.2", false), { text: "Update to DWMG 0.2 to get newer game lists.", version: "0.2" });
  assert.strictEqual(DWMGUpdate.notice(tooOld, "0.1", "", true), null);
  assert.deepStrictEqual(DWMGUpdate.notice({ appTooOld: true }, "0.1", "", false), { text: "Update the app to get newer game lists.", version: null });
});

test("a tampered manifest cannot change where Get it goes", () => {
  assert.strictEqual(DWMGUpdate.releaseUrl("0.2"), "https://github.com/OldManGame/dwmg-app/releases/tag/v0.2");
  ["0.2/../../../evil", "0.2?next=https://example.com", "0.2\n", "javascript:alert(1)"].forEach((tampered) => {
    assert.strictEqual(DWMGUpdate.releaseUrl(tampered), null);
    assert.strictEqual(DWMGUpdate.notice(release(tampered), "0.1", ""), null);
  });
});

test("a list is old after 14 days", () => {
  const now = new Date("2026-12-25T12:00");
  assert.strictEqual(DWMGUpdate.isOldList("2026-12-11", now), false);
  assert.strictEqual(DWMGUpdate.isOldList("2026-12-10", now), true);
});
