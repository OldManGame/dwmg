const test = require("node:test");
const assert = require("node:assert");
const DWMGInstalled = require("../web/installed.js");

const data = {
  gameVersions: [
    { id: "1", repos: ["a/solo"] },
    { id: "2", repos: ["b/fork", "c/fork"] },
    { id: "3", repos: ["d/sdl"] },
    { id: "4", repos: ["e/sdl", "f/none"] },
    { id: "5", repos: ["g/multi"] },
    { id: "6", repos: ["g/multi"] },
  ],
  repos: {
    "a/solo": { name: "A/Solo", packages: { "com.solo": ["s1"], "com.solo.old": [] } },
    "b/fork": { name: "B/Fork", packages: { "com.shared": ["s2"] } },
    "c/fork": { name: "C/Fork", packages: { "com.shared": ["s3"] } },
    "d/sdl": { name: "D/Sdl", packages: { "org.libsdl.app": ["s4"] } },
    "e/sdl": { name: "E/Sdl", packages: { "org.libsdl.app": ["s5"] } },
    "f/none": { name: "F/None" },
    "g/multi": { name: "G/Multi", games: 2, packages: { "com.multi": ["s6"], "com.multi.old": [] } },
  },
};
const index = DWMGInstalled.buildIndex(data);
const matchOne = (id, signers = [], installer = null) => DWMGInstalled.match(index, [{ id, signers, installer }]);

test("a package id used by one repo names the version, repo and installing tool", () => {
  assert.deepStrictEqual(matchOne("com.solo", ["s1"], "io.github.kalasyan.recompa"), [{ id: "1", via: "Recompa", repo: "A/Solo" }]);
});

test("without a known signer in the catalog, a unique id still names the repo", () => {
  assert.deepStrictEqual(matchOne("com.solo.old", ["x"]), [{ id: "1", via: null, repo: "A/Solo" }]);
});

test("a different signer matches the game but not the repo", () => {
  assert.deepStrictEqual(matchOne("com.solo", ["x"]), [{ id: "1", via: null, repo: null }]);
});

test("forks sharing an id are told apart by signer, otherwise no fork is named", () => {
  assert.deepStrictEqual(matchOne("com.shared", ["s3"]), [{ id: "2", via: null, repo: "C/Fork" }]);
  assert.deepStrictEqual(matchOne("com.shared", ["x"]), [{ id: "2", via: null, repo: null }]);
});

test("an id shared by different games matches only by signer", () => {
  assert.deepStrictEqual(matchOne("org.libsdl.app", ["x"]), []);
  assert.deepStrictEqual(matchOne("org.libsdl.app", ["s5"]), [{ id: "4", via: null, repo: "E/Sdl" }]);
});

test("an app that plays several games is named without marking any game", () => {
  const appsFor = (id, signers) => DWMGInstalled.matchApps(index, [{ id, signers, installer: "dev.imranr.obtainium" }]);
  assert.deepStrictEqual(matchOne("com.multi", ["s6"]), []);
  assert.deepStrictEqual(appsFor("com.multi", ["s6"]), [{ repo: "G/Multi", via: "Obtainium" }]);
  assert.deepStrictEqual(appsFor("com.multi.old", ["x"]), [{ repo: "G/Multi", via: "Obtainium" }]);
  assert.deepStrictEqual(appsFor("com.multi", ["x"]), []);
  assert.deepStrictEqual(appsFor("org.libsdl.app", ["x"]), []);
  assert.deepStrictEqual(appsFor("com.solo", ["s1"]), []);
});

test("unlisted packages are ignored and unknown installers are not named", () => {
  assert.deepStrictEqual(matchOne("com.discord", ["s1"]), []);
  assert.deepStrictEqual(matchOne("com.solo", ["s1"], "com.android.vending"), [{ id: "1", via: null, repo: "A/Solo" }]);
});
