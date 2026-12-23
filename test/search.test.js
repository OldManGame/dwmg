const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const DWMGSearch = require("../web/search.js");
const data = require("./fixture.json");

const entries = data.gameVersions.map((version, index) => ({ id: version.id, title: version.title, versionIndexes: [index] }));
const index = DWMGSearch.buildIndex(entries, data);
const titlesFor = (query) => DWMGSearch.rank(index, query).map(({ entry }) => entry.title);

const cases = [
  ["oot", "The Legend of Zelda: Ocarina of Time"],
  ["botw", "The Legend of Zelda: Breath of the Wild"],
  ["sm64", "Super Mario 64"],
  ["ff7", "Final Fantasy VII"],
  ["ffvii", "Final Fantasy VII"],
  ["final fantasy 7", "Final Fantasy VII"],
  ["the legend of zelda ocarina", "The Legend of Zelda: Ocarina of Time"],
  ["ocarna", "The Legend of Zelda: Ocarina of Time"],
  ["sonic manai", "Sonic Mania"],
  ["majoras mask", "The Legend of Zelda: Majora's Mask"],
  ["gta 3", "Grand Theft Auto III"],
  ["cave", "Cave Story"],
  ["knights old republic", "Star Wars: Knights of the Old Republic"],
];
cases.forEach(([query, expectedFirst]) => test(`"${query}" ranks ${expectedFirst} first`, () => assert.strictEqual(titlesFor(query)[0], expectedFirst)));

test("mario 64 finds both Mario 64 games", () => {
  assert.deepStrictEqual(titlesFor("mario 64").sort(), ["Paper Mario 64", "Super Mario 64"]);
});

test("platform words filter instead of match titles", () => {
  const results = titlesFor("n64 zelda");
  assert.deepStrictEqual(results.sort(), ["The Legend of Zelda: Majora's Mask", "The Legend of Zelda: Ocarina of Time"]);
});

test("a platform alone lists that platform's games", () => {
  assert.deepStrictEqual(titlesFor("playstation").sort(), ["Final Fantasy VII", "Final Fantasy VIII"]);
});

test("garbage matches nothing and empty query returns everything", () => {
  assert.strictEqual(titlesFor("zzzzqq").length, 0);
  assert.strictEqual(titlesFor("").length, entries.length);
});

test("exact title beats longer titles that contain it", () => {
  assert.strictEqual(titlesFor("final fantasy vii")[0], "Final Fantasy VII");
});

test("IGDB alternative names and franchise words reach matching", () => {
  const meta = { strings: ["Grand Theft Auto V", "GTAV", "Rockstar Series"], games: [[7, 0, 2013, 100, [1], [2], [], [], []]], ours: { "1009": 7 } };
  const extras = DWMGSearch.extrasFromMeta(entries, data, meta);
  const withMeta = DWMGSearch.buildIndex(entries, data, extras);
  const titles = (query) => DWMGSearch.rank(withMeta, query).map(({ entry }) => entry.title);
  assert.strictEqual(titles("gtav")[0], "GTA V");
  assert.strictEqual(titles("rockstar")[0], "GTA V");
});

test("an app that plays several games is found by its own name", () => {
  const classics = { gameVersions: [{ id: "1", title: "Sonic CD", platform: "pc", repos: ["a/sonic123-mobile"] }], repos: { "a/sonic123-mobile": { name: "a/sonic123-mobile", tier: "A", app: "Sonic Classics" } } };
  const found = DWMGSearch.rank(DWMGSearch.buildIndex([{ id: "1", title: "Sonic CD", versionIndexes: [0] }], classics), "sonic classics");
  assert.deepStrictEqual(found.map(({ entry }) => entry.title), ["Sonic CD"]);
});
