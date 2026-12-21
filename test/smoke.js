// Local check against the real data: node test/smoke.js "oot" "sm64" ...
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const DWMGSearch = require("../web/search.js");

const source = fs.readFileSync(path.join(__dirname, "../web/data.js"), "utf8");
const sandbox = { window: {} };
vm.runInNewContext(source, sandbox);
const data = sandbox.window.DWMG;
const versionOf = new Map();
data.umbrellas.forEach((umbrella) => umbrella.versions.forEach((index) => versionOf.set(index, umbrella)));
const entries = data.umbrellas.map((umbrella) => ({ id: umbrella.id, title: umbrella.title, versionIndexes: umbrella.versions }));
data.gameVersions.forEach((version, index) => { if (!versionOf.has(index)) entries.push({ id: version.id, title: version.title, versionIndexes: [index] }); });
const metaPath = path.join(__dirname, "../web/igdb_meta.js");
const meta = fs.existsSync(metaPath) ? (vm.runInNewContext(fs.readFileSync(metaPath, "utf8"), sandbox), sandbox.window.DWMG_IGDB) : null;
const extras = meta ? DWMGSearch.extrasFromMeta(entries, data, meta) : {};
console.log(meta ? "IGDB metadata loaded" : "no IGDB metadata");
const index = DWMGSearch.buildIndex(entries, data, extras);
const queries = process.argv.length > 2 ? process.argv.slice(2) : ["oot", "sm64", "zelda", "ffvii", "mario 64", "n64 zelda", "ocarna", "the legend of zelda", "gta 3"];
queries.forEach((query) => {
  const ranked = DWMGSearch.rank(index, query);
  console.log(`${query} -> ${ranked.length} results`);
  ranked.slice(0, 5).forEach(({ entry, score }) => console.log("   ", score.toFixed(0), entry.title));
});
