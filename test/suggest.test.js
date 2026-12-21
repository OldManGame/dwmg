const test = require("node:test");
const assert = require("node:assert");
const DWMGSuggest = require("../web/suggest.js");
const data = require("./fixture.json");

// strings: 0 Skyrim, 1 The Elder Scrolls, 2 PC, 3 PS3, 4 X360, 5 Morrowind, 6 Oblivion, 7 Dishonored, 8 GTA V
const meta = {
  strings: ["The Elder Scrolls V: Skyrim", "The Elder Scrolls", "PC", "PS3", "X360", "The Elder Scrolls III: Morrowind", "The Elder Scrolls IV: Oblivion", "Dishonored", "GTA V"],
  games: [
    [1, 0, 2011, 900, [], [1], [], [2, 3, 4], [4]],
    [2, 5, 2002, 300, [], [1], [], [2], []],
    [3, 6, 2006, 400, [], [1], [], [2, 3], []],
    [4, 7, 2012, 200, [], [], [], [2, 3, 4], []],
  ],
  ours: { 2000: 2, 2001: 3, 2002: 4 },
};
const entries = data.gameVersions.map((version, index) => ({ id: version.id, title: version.title, versionIndexes: [index] }));
const context = DWMGSuggest.buildContext(entries, data, meta);
const titles = (section) => section.entries.map((entry) => entry.title);

test("an unlisted game resolves and suggests its franchise, similar games and origin-platform ports", () => {
  const result = DWMGSuggest.suggest(context, "skyrim");
  assert.strictEqual(result.game.name, "The Elder Scrolls V: Skyrim");
  const byTitle = Object.fromEntries(result.sections.map((section) => [section.title, titles(section)]));
  assert.deepStrictEqual(byTitle["More from The Elder Scrolls"], ["The Elder Scrolls IV: Oblivion", "The Elder Scrolls III: Morrowind"]);
  assert.deepStrictEqual(byTitle["Similar games"], ["Dishonored"]);
  assert.ok(Object.keys(byTitle).some((title) => title.startsWith("Other ps3")));
});

test("entries already shown are not suggested again", () => {
  const shown = new Set(entries.filter((entry) => entry.title.includes("Oblivion")).map((entry) => entry.id));
  const franchise = DWMGSuggest.suggest(context, "skyrim", shown).sections.find((section) => section.title.startsWith("More from"));
  assert.deepStrictEqual(titles(franchise), ["The Elder Scrolls III: Morrowind"]);
});

test("without an IGDB match it falls back to near titles", () => {
  const result = DWMGSuggest.suggest(context, "sonic manai");
  assert.strictEqual(result.game, null);
  assert.deepStrictEqual(titles(result.sections[0]), ["Sonic Mania"]);
});

test("works without metadata", () => {
  const bare = DWMGSuggest.buildContext(entries, data, null);
  const result = DWMGSuggest.suggest(bare, "cave stroy");
  assert.deepStrictEqual(titles(result.sections[0]), ["Cave Story"]);
});
