const data = window.DWMG;
const TIER_C_NOTE = "unverified Android claim";
const OPTION_KINDS = { emulator: "emulator", companion: "companion app" };
const MAX_PLATFORM_CHIPS = 2;
const appBridge = window.DWMGApp || null;
const catalogBridge = window.DWMGCatalog || null;
const packagesBridge = window.DWMGPackages || null;
const installedIndex = packagesBridge ? DWMGInstalled.buildIndex(data) : null;
let installedPackagesJson = null;
let installedRecords = null;
let installedApps = [];
const SETTINGS_HASH = "settings";
const COMPAT_OFF_KEY = "dwmg.compatOff";
const PILLS_OFF_KEY = "dwmg.pillsOff";
const RECENT_OFF_KEY = "dwmg.recentOff";
const DESCRIPTIONS_KEY = "dwmg.descriptions";
const DEVICE_KEY = "dwmg.device";
const SORT_KEY = "dwmg.sort";
const SKIPPED_VERSION_KEY = "dwmg.updateSkipped";
const SORT_ORDERS = { "": "A–Z", added: "Added to DWMG", release: "Latest release" };
let sortOrder = "";
const releaseDateOf = DWMGSort.buildReleaseLookup(data);
const deviceBridge = window.DWMGDevice || null;
let cachedArt = {};
let activeView = "search";
let artStatusNode = null;
let catalogInfo = null;
let catalogNodes = null; // the open Settings section, updated in place so controller focus stays
let catalogResult = "";
let offersNewList = false;
let updateDismissed = false;

function loadCachedArt() {
  cachedArt = appBridge ? JSON.parse(appBridge.cachedArt()) : {};
  document.getElementById("steamGridNotice").hidden = !Object.keys(cachedArt).length; // covers on the device all come from SteamGridDB
}

function loadInstalled() {
  const packagesJson = packagesBridge.list();
  if (packagesJson === installedPackagesJson) return false;
  installedPackagesJson = packagesJson;
  installedRecords = DWMGInstalled.match(installedIndex, JSON.parse(packagesJson));
  installedApps = DWMGInstalled.matchApps(installedIndex, JSON.parse(packagesJson));
  return true;
}

function recordsFor(versionId) {
  return (installedRecords || []).filter((record) => record.id === versionId);
}

function isInstalled(versionId) {
  return recordsFor(versionId).length > 0;
}

function installedLabel(records) {
  const tools = [...new Set(records.map((record) => record.via).filter(Boolean))];
  return "installed" + (tools.length ? " via " + tools.join(", ") : "");
}

function installedIndexes(entry) {
  return entry.versionIndexes.filter((index) => isInstalled(data.gameVersions[index].id));
}

function foldText(text) {
  return text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

// Name -> localStorage key. Both are off until turned on: dual-screen in Settings, ROM hacks in Filters while dual-screen is on.
const TOGGLE_KEYS = { dualscreen: "dwmg.dualScreen", romhacks: "dwmg.romHacks" };
const included = { dualscreen: false, romhacks: false };

function includesDualScreen() {
  return included.dualscreen;
}

function includesRomHacks() {
  return included.romhacks;
}

function showRomHackFilter() {
  document.getElementById("romhacks").checked = included.romhacks;
  document.getElementById("romhacksLabel").hidden = !includesDualScreen();
}

function setToggle(name, on) {
  included[name] = on;
  showRomHackFilter();
  try {
    localStorage.setItem(TOGGLE_KEYS[name], on ? "1" : "");
  } catch (failure) {
    // storage unavailable: the choice lasts until the page closes
  }
  searchIndex = null;
  hiddenIndex = null;
  render();
  if (window.location.hash.slice(1) !== SETTINGS_HASH) renderPanel();
}

function restoreToggles() {
  try {
    Object.entries(TOGGLE_KEYS).forEach(([name, key]) => { included[name] = Boolean(localStorage.getItem(key)); });
  } catch (failure) {
    // storage unavailable: both stay off
  }
  showRomHackFilter();
}

function restoreSort() {
  try {
    const saved = localStorage.getItem(SORT_KEY);
    if (saved in SORT_ORDERS) sortOrder = saved;
  } catch (failure) {
    // storage unavailable: A-Z
  }
  const buttons = Object.entries(SORT_ORDERS).map(([order, label]) => {
    const button = chipButton(label, () => setSort(order), order === sortOrder);
    button.dataset.order = order;
    return button;
  });
  document.getElementById("sort").replaceChildren("Sort: ", ...buttons);
}

function setSort(order) {
  sortOrder = order;
  document.querySelectorAll("#sort button").forEach((button) => button.classList.toggle("active", button.dataset.order === order));
  try {
    localStorage.setItem(SORT_KEY, order);
  } catch (failure) {
    // storage unavailable: the choice lasts until the page closes
  }
  render();
}

// Searches keep their best-match order.
function sortEntries(entries, order) {
  const countsOption = (option) => includesDualScreen() || isPortOption(option);
  const items = entries.map((entry) => {
    const versions = entry.versionIndexes.map((index) => data.gameVersions[index]);
    if (order === "added") return { entry, label: "Added ", dates: [DWMGSort.addedDate(versions), DWMGSort.catalogDate(versions)] };
    return { entry, label: "Released ", dates: [DWMGSort.latest(versions.map((version) => releaseDateOf(version, countsOption)))] };
  });
  return DWMGSort.newestFirst(items).map(({ entry, label, dates }) => ({ ...entry, dateText: dates[0] ? label + shortDate(dates[0]) : "" }));
}

function isPortOption(option) {
  return option.kind === "port";
}

function hasPort(version) {
  return version.repos.length > 0 || (version.options || []).some(isPortOption);
}

function isListed(version) {
  return hasPort(version) || (includesDualScreen() && (includesRomHacks() || !version.romHack));
}

// What the "hidden" line counts: ROM hacks are only mentioned while dual-screen is on.
function isHinted(version) {
  return !isListed(version) && (includesDualScreen() || includesRomHacks() || !version.romHack);
}

function buildEntries(keepVersion = isListed) {
  return allEntries()
    .map((entry) => ({ ...entry, versionIndexes: entry.versionIndexes.filter((index) => keepVersion(data.gameVersions[index])) }))
    .filter((entry) => entry.versionIndexes.length);
}

function allEntries() {
  const umbrellaOfVersion = new Map();
  data.umbrellas.forEach((umbrella) => umbrella.versions.forEach((index) => umbrellaOfVersion.set(index, umbrella)));
  const entries = data.umbrellas.map((umbrella) => ({ id: umbrella.id, title: umbrella.title, versionIndexes: umbrella.versions }));
  data.gameVersions.forEach((version, index) => {
    if (!umbrellaOfVersion.has(index)) entries.push({ id: version.id, title: version.title, versionIndexes: [index] });
  });
  return entries.sort((first, second) => first.title.localeCompare(second.title));
}

function isVerified(version) {
  return (version.options || []).some((option) => includesDualScreen() || isPortOption(option)) || version.repos.some((repo) => data.repos[repo].tier !== "C");
}

let searchIndex = null;
let suggestContext = null;
let hiddenIndex = null;
let lastBestScore = 0;
let listedGames = 0;

function visibleEntry(entry, platform, includeUnverified) {
  const versionIndexes = entry.versionIndexes.filter((index) => {
    const version = data.gameVersions[index];
    return (includeUnverified || isVerified(version)) && (!platform || version.platform === platform);
  });
  return versionIndexes.length ? { ...entry, versionIndexes } : null;
}

function indexEntries(entries) {
  const meta = window.DWMG_IGDB || null;
  return DWMGSearch.buildIndex(entries, data, meta ? DWMGSearch.extrasFromMeta(entries, data, meta) : {});
}

function countHiddenGames(query, platform) {
  if (!hiddenIndex) hiddenIndex = indexEntries(buildEntries(isHinted));
  return DWMGSearch.rank(hiddenIndex, query)
    .filter(({ entry, score }) => score >= DWMGSearch.WEAK_BELOW && visibleEntry(entry, platform, true)).length;
}

function hiddenHint(count, noun, toggleId) {
  const show = element("button", "chip-button", "Show");
  show.onclick = () => {
    setToggle(toggleId, true);
    focusFirstResult();
  };
  return [count + " " + noun + (count === 1 ? "" : "s") + " hidden.", show];
}

function search(query, platform, includeUnverified = true) {
  if (!searchIndex) {
    const entries = buildEntries();
    listedGames = entries.length;
    searchIndex = indexEntries(entries);
    suggestContext = DWMGSuggest.buildContext(entries, data, window.DWMG_IGDB || null);
  }
  const ranked = DWMGSearch.rank(searchIndex, query);
  lastBestScore = ranked.length ? ranked[0].score : 0;
  return ranked.map(({ entry }) => visibleEntry(entry, platform, includeUnverified)).filter(Boolean);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function isIgdbArt(version) {
  return Boolean(version.art) && version.art.includes("images.igdb.com");
}

function artUrl(version) {
  if (!appBridge) return version.art && !version.art.includes("steamgriddb.com") ? version.art : null;
  return cachedArt[version.id] || (isIgdbArt(version) ? version.art : null);
}

function orderVersions(indexes) {
  const versions = indexes.map((index) => data.gameVersions[index]);
  return versions.sort((first, second) => isInstalled(second.id) - isInstalled(first.id)
    || PLATFORM_ORDER.indexOf(first.platform) - PLATFORM_ORDER.indexOf(second.platform));
}

function missingArtRequests() {
  return data.gameVersions.filter((version) => isListed(version) && !artUrl(version)).map((version) => {
    const known = version.art && version.art.includes("cdn2.steamgriddb.com");
    return { id: version.id, title: version.title, sgdbUrl: known ? version.art : null };
  });
}

function tileHue(platform) {
  let hue = 0;
  for (const character of platform) hue = (hue * 31 + character.charCodeAt(0)) % 360;
  return hue;
}

function renderTile(title, platform) {
  const tile = element("div", "tile", title);
  tile.style.background = "hsl(" + tileHue(platform) + " 35% 28%)";
  return tile;
}

function renderArt(version) {
  const art = element("div", "art");
  const url = artUrl(version);
  if (!url) {
    art.append(renderTile(version.title, version.platform));
    return art;
  }
  const image = element("img");
  image.loading = "lazy";
  image.alt = "";
  image.referrerPolicy = "no-referrer";
  image.onerror = () => art.replaceChildren(renderTile(version.title, version.platform));
  image.src = url;
  art.append(image);
  return art;
}

function readSetting(key) {
  try {
    return localStorage.getItem(key) || "";
  } catch (failure) {
    return "";
  }
}

function writeSetting(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch (failure) {
    // storage unavailable: the choice is not kept
  }
}

function showsCompat() {
  return !readSetting(COMPAT_OFF_KEY);
}

// Position in data.devices.keys; -1 for a device nobody has reported on, null when the device is unknown (a browser with none picked).
function currentDevice() {
  const key = readSetting(DEVICE_KEY) || (deviceBridge ? DWMGCompat.deviceKey(deviceBridge.name()) : "");
  return key ? data.devices.keys.indexOf(key) : null;
}

function shortDate(isoDate) {
  const day = new Date(isoDate + "T00:00");
  const sameYear = day.getFullYear() === new Date().getFullYear();
  return day.toLocaleDateString("en-US", sameYear ? { month: "short", day: "numeric" } : { month: "short", year: "numeric" });
}

function helpMark(tip) {
  const help = element("span", "help", "?");
  help.tabIndex = 0;
  help.dataset.tip = tip;
  return help;
}

function otherGamesOf(repoKey, version) {
  return data.gameVersions.filter((other) => other !== version && other.repos.includes(repoKey)).map((other) => other.title);
}

function evidenceNodes(repo, app, otherGames = []) {
  const nodes = [];
  const apk = (repo && repo.apk) || (app && app.apk);
  const facts = apk ? ["Android APK", apk[0], shortDate(apk[1])] : [];
  if (showsCompat() && app && app.requires) facts.push((facts.length ? "needs " : "Needs ") + app.requires);
  if (otherGames.length) facts.push(otherGames.length === 1 ? "also plays " + otherGames[0] : "one app for " + repo.games + " games");
  if (facts.length) nodes.push(element("div", "facts", facts.join(" · ")));
  if (otherGames.length > 1) nodes[0].append(" ", helpMark("Also plays " + otherGames.join(", ")));
  if (!showsCompat()) return nodes;
  if (repo && repo.games && repo.reports) nodes.push(element("div", "facts", "These player reports are for the whole app, not this game alone."));
  const box = element("div", "evidence");
  DWMGCompat.evidence(repo, app, currentDevice()).forEach((line) => {
    const text = element("span", "", line.text);
    const versionNote = line.current === undefined ? "" : line.current ? ", on this version" : ", on another version";
    const detail = line.source || (line.date ? "last report " + shortDate(line.date) + versionNote : "");
    if (detail) text.append(" ", element("small", "", detail));
    box.append(element("span", "dot " + line.state), element("span", "who", line.who), text);
  });
  nodes.push(box);
  return nodes;
}

function renderRepo(repoKey, version, records) {
  const repo = data.repos[repoKey];
  const multiGameApp = installedApps.find((app) => app.repo === repo.name);
  const installedVia = [...records, ...installedApps].filter((record) => record.repo === repo.name).map((record) => record.via);
  const row = element("div", "repo");
  const nameLink = element("a", "repo-name", repo.name);
  nameLink.href = repo.links.GitHub;
  nameLink.target = "_blank";
  nameLink.rel = "noopener";
  row.append(nameLink, " ");
  if (repo.description) row.append(helpMark(repo.description));
  if (multiGameApp) row.append(element("span", "badge installed", "app installed"));
  if (repo.tier === "C") row.append(element("span", "badge", TIER_C_NOTE));
  if (repo.dead) row.append(element("span", "badge dead", "repo missing"));
  const showsSecondScreen = includesDualScreen() && "secondScreen" in repo;
  if (showsSecondScreen) row.append(...secondScreenNodes(repo.secondScreen));
  row.append(...evidenceNodes(repo, data.apps[repoKey], repo.games ? otherGamesOf(repoKey, version) : []));
  if (!row.querySelector("div")) row.append(element("br"));
  Object.entries(repo.links).filter(([label]) => label !== "GitHub").forEach(([label, url]) => {
    const link = element("a", installedVia.includes(label) ? "installed" : "", label);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    row.append(link);
  });
  return row;
}

function secondScreenNodes(text) {
  return [element("span", "badge", "dual-screen"), ...(text ? [element("div", "second-screen", "Second screen: " + text)] : [])];
}

function renderOption(option) {
  const row = element("div", "repo");
  const nameLink = element("a", "repo-name", option.repo);
  nameLink.href = option.site || "https://github.com/" + option.repo;
  nameLink.target = "_blank";
  nameLink.rel = "noopener";
  row.append(nameLink, " ");
  const kind = OPTION_KINDS[option.kind];
  if (kind) row.append(element("span", "badge", kind));
  if (option.dead) row.append(element("span", "badge dead", "repo missing"));
  if (includesDualScreen() && !option.single) row.append(...secondScreenNodes(option.screen));
  if (option.note) row.append(element("div", "second-screen", option.note));
  row.append(...evidenceNodes(null, data.apps[option.repo.toLowerCase()]));
  if (option.url) {
    const link = element("a", "", option.app + " game list");
    link.href = option.url;
    link.target = "_blank";
    link.rel = "noopener";
    row.append(link);
  }
  if (option.patreon) {
    const link = element("a", "", "Patreon download");
    link.href = option.patreon;
    link.target = "_blank";
    link.rel = "noopener";
    row.append(link);
  }
  return row;
}

function platformChip(label, installed) {
  return element("span", installed ? "chip installed" : "chip", (installed ? "✓ " : "") + label);
}

function renderCard(entry) {
  const card = element("a", "card");
  card.href = "#" + entry.id;
  const versions = orderVersions(entry.versionIndexes);
  card.append(renderArt(versions.find(artUrl) || versions[0]));
  const body = element("div", "card-body");
  body.append(element("div", "card-title", entry.title));
  if (entry.dateText) body.append(element("div", "facts", entry.dateText));
  const platformVersions = orderVersions(entry.allVersionIndexes || entry.versionIndexes);
  const installedPlatforms = new Set(platformVersions.filter((version) => isInstalled(version.id)).map((version) => version.platform));
  const platforms = [...new Set(platformVersions.map((version) => version.platform))];
  const shownPlatforms = platforms.length > MAX_PLATFORM_CHIPS ? platforms.slice(0, Math.max(1, installedPlatforms.size)) : platforms;
  shownPlatforms.forEach((platform) => body.append(platformChip(platform, installedPlatforms.has(platform))));
  if (shownPlatforms.length < platforms.length) body.append(element("span", "chip", platforms.length - shownPlatforms.length + " other"));
  const installedRecordsShown = versions.flatMap((version) => recordsFor(version.id));
  if (activeView === "installed" && installedRecordsShown.length) body.append(element("span", "badge installed", installedLabel(installedRecordsShown)));
  if (versions.every((version) => version.romHack)) body.append(element("span", "badge", "ROM hack"));
  if (versions.every((version) => !isVerified(version))) body.append(element("span", "badge", TIER_C_NOTE));
  card.append(body);
  return card;
}

function renderVersion(version) {
  const section = element("div", "version");
  const block = element("div", "version-body");
  section.append(renderArt(version), block);
  const records = recordsFor(version.id);
  block.append(platformChip(version.platform + (version.guessed ? " (guessed)" : ""), records.length > 0));
  if (version.romHack) block.append(element("span", "badge", "ROM hack"));
  if (records.length) block.append(element("span", "badge installed", installedLabel(records)));
  const options = (version.options || []).filter((option) => includesDualScreen() || isPortOption(option));
  const optionChoice = (option) => ({ app: data.apps[option.repo.toLowerCase()], node: renderOption(option) });
  const repoChoices = version.repos.map((repo) => ({ repo: data.repos[repo], app: data.apps[repo], node: renderRepo(repo, version, records) }));
  let ports = [...repoChoices, ...options.filter(isPortOption).map(optionChoice)];
  let others = options.filter((option) => !isPortOption(option)).map(optionChoice);
  if (showsCompat()) {
    const device = currentDevice();
    ports = DWMGCompat.order(ports, device);
    others = DWMGCompat.order(others, device);
    if (DWMGCompat.leadsForDevice(ports, device)) ports[0].node.querySelector(".repo-name").after(" ", element("span", "badge lead", "Most reported working on your device"));
  }
  block.append(...[...ports, ...others].map(({ node }) => node));
  return section;
}

function setArtStatus(text) {
  if (artStatusNode) artStatusNode.textContent = text;
}

function settingSection(title, ...nodes) {
  const section = element("div", "setting");
  section.append(element("h3", "", title), ...nodes);
  return section;
}

function checkbox(text, checked, onChange) {
  const toggle = element("input");
  toggle.type = "checkbox";
  toggle.checked = checked;
  toggle.onchange = () => onChange(toggle.checked);
  const label = element("label");
  label.append(toggle, text);
  return label;
}

// Shown unless switched off: the key is only stored for "off".
function pillsToggle(text, offKey) {
  return checkbox(text, !readSetting(offKey), (on) => {
    writeSetting(offKey, on ? "" : "1");
    render();
  });
}

function gameSetting() {
  const dualScreen = checkbox("Show dual-screen games and info", includesDualScreen(), (on) => setToggle("dualscreen", on));
  const descriptions = checkbox("Show game descriptions", showsDescriptions(), (on) => {
    writeSetting(DESCRIPTIONS_KEY, on ? "1" : "");
    loadDescriptions();
  });
  const note = element("p", "art-note", "Dual-screen adds emulators and companion apps that use a second screen, and the games that only they cover. Descriptions come from IGDB.");
  return settingSection("Games", dualScreen, descriptions, note);
}

function showsDescriptions() {
  return Boolean(readSetting(DESCRIPTIONS_KEY));
}

// About 300 KB, so only fetched once the setting is on.
function loadDescriptions() {
  document.getElementById("descriptionNotice").hidden = !showsDescriptions();
  if (!showsDescriptions() || document.getElementById("descriptionData")) return;
  const script = element("script");
  script.id = "descriptionData";
  script.src = "descriptions.js";
  script.onload = () => {
    if (window.location.hash.slice(1) !== SETTINGS_HASH) renderPanel();
  };
  document.body.append(script);
}

function descriptionNodes(entryId) {
  const found = showsDescriptions() && (window.DWMG_DESCRIPTIONS || {})[entryId];
  if (!found) return [];
  const [text, slug] = found;
  const source = element("a", "", "IGDB");
  source.href = "https://www.igdb.com/games/" + slug;
  source.target = "_blank";
  source.rel = "noopener";
  const paragraph = element("p", "description", text + " ");
  paragraph.append(source);
  return [paragraph];
}

function browsingSetting() {
  return settingSection("Browsing", pillsToggle("Show platform and series filters as pills", PILLS_OFF_KEY), pillsToggle("Show recent searches on the start screen", RECENT_OFF_KEY));
}

function compatSetting() {
  const toggle = element("input");
  toggle.type = "checkbox";
  toggle.checked = showsCompat();
  const toggleLabel = element("label");
  toggleLabel.append(toggle, "Show compatibility info on game pages");
  const picker = element("select");
  picker.append(new Option(deviceBridge ? "Automatic (" + deviceBridge.name() + ")" : "Not set", ""));
  data.devices.picker.forEach(([position, name]) => picker.append(new Option(name, data.devices.keys[position])));
  picker.value = readSetting(DEVICE_KEY);
  picker.disabled = !toggle.checked;
  picker.onchange = () => writeSetting(DEVICE_KEY, picker.value);
  toggle.onchange = () => {
    writeSetting(COMPAT_OFF_KEY, toggle.checked ? "" : "1");
    picker.disabled = !toggle.checked;
  };
  const pickerLabel = element("label", "", "Your device: ");
  pickerLabel.append(picker);
  const note = element("p", "art-note", "Player reports come from Recompa. Blue notes are what a project says about a device. Neither is a promise that a game will run.");
  return settingSection("Compatibility", toggleLabel, pickerLabel, note);
}

const CATALOG_RESULTS = {
  CHECKING: "Checking...",
  CURRENT: "No newer list.",
  DOWNLOADED: "A newer list is ready.",
  UNREACHABLE: "No connection. Try again later.",
  FAILED: "The download failed. The current list is kept.",
};

function readCatalogInfo() {
  catalogInfo = JSON.parse(catalogBridge.info());
}

function openRelease(version) {
  window.location.href = DWMGUpdate.releaseUrl(version);
}

function renderUpdateNotice() {
  const notice = DWMGUpdate.notice(catalogInfo, deviceBridge.appVersion(), readSetting(SKIPPED_VERSION_KEY), updateDismissed);
  document.getElementById("appUpdate").hidden = !notice;
  const age = document.getElementById("listAge");
  age.hidden = !DWMGUpdate.isOldList(catalogInfo.listDate, new Date());
  age.textContent = "The game list is from " + shortDate(catalogInfo.listDate) + ", over two weeks old. Refresh it in Settings.";
  if (!notice) return;
  document.getElementById("appUpdateText").textContent = notice.text;
  const get = document.getElementById("getUpdate");
  get.hidden = !notice.version;
  get.onclick = () => openRelease(notice.version);
  document.getElementById("skipUpdate").onclick = () => {
    if (catalogInfo.appTooOld) updateDismissed = true;
    else writeSetting(SKIPPED_VERSION_KEY, notice.version);
    renderUpdateNotice();
    document.getElementById("search").focus({ preventScroll: true });
  };
}

function fillCatalogSetting() {
  if (!catalogNodes) return;
  const checkedDay = new Date(catalogInfo.checked).toLocaleDateString("sv-SE"); // YYYY-MM-DD, local time
  const checkedToday = checkedDay === new Date().toLocaleDateString("sv-SE");
  const checked = catalogInfo.checked ? ", checked " + (checkedToday ? "today" : shortDate(checkedDay)) : "";
  catalogNodes.list.textContent = "Game list from " + shortDate(catalogInfo.listDate) + checked;
  const result = catalogResult === "CURRENT" && catalogInfo.newerList ? "DOWNLOADED" : catalogResult; // an earlier check may have fetched it
  catalogNodes.status.textContent = catalogInfo.appTooOld ? "Update the app for newer data." : CATALOG_RESULTS[result] || "";
  catalogNodes.showNewList.hidden = !(offersNewList && catalogInfo.newerList);
  const installed = deviceBridge.appVersion();
  const release = DWMGUpdate.newerRelease(catalogInfo, installed);
  const upToDate = catalogInfo.app ? ", up to date" : "";
  catalogNodes.version.textContent = "Version " + installed + (release ? ". Version " + release.version + " is available." : upToDate);
  catalogNodes.get.hidden = !release;
  catalogNodes.get.onclick = () => openRelease(release.version);
}

function catalogSetting() {
  const actionButton = (label, onClick) => {
    const button = element("button", "action", label);
    button.onclick = onClick;
    return button;
  };
  const refresh = actionButton("Refresh", () => {
    catalogResult = "CHECKING";
    fillCatalogSetting();
    catalogBridge.refresh();
  });
  const showNewList = actionButton("Show new list", () => {
    window.location.hash = "";
    window.location.reload();
  });
  catalogNodes = { list: element("div"), status: element("div", "art-status"), showNewList, version: element("p"), get: actionButton("Get it") };
  readCatalogInfo();
  fillCatalogSetting();
  return settingSection("Updates", catalogNodes.list, catalogNodes.status, refresh, showNewList, catalogNodes.version, catalogNodes.get);
}

function setUpCatalog() {
  if (!catalogBridge) return;
  window.DWMG_onCatalog = (result, asked) => {
    readCatalogInfo();
    if (asked) {
      catalogResult = result;
      offersNewList = true;
    }
    renderUpdateNotice();
    fillCatalogSetting();
  };
  readCatalogInfo(); // a check may have finished before the page could hear about it
  renderUpdateNotice();
}

function renderSettings(panel) {
  const closeButton = (className) => {
    const close = element("button", className, "Close");
    close.onclick = () => { window.location.hash = ""; };
    return close;
  };
  panel.replaceChildren(closeButton("close"), element("h2", "", "Settings"), browsingSetting(), gameSetting(), compatSetting(), ...(catalogBridge ? [catalogSetting()] : []), ...(appBridge ? [artSetting()] : []), closeButton("close close-bottom"));
}

function artSetting() {
  const missing = missingArtRequests();
  const keyInput = element("input");
  keyInput.type = "password";
  keyInput.placeholder = appBridge.hasKey() ? "Key saved (type to replace)" : "SteamGridDB API key";
  keyInput.autocomplete = "off";
  const saveKey = element("button", "action", "Save key");
  saveKey.onclick = () => {
    if (!keyInput.value.trim()) return;
    appBridge.setKey(keyInput.value.trim());
    keyInput.value = "";
    keyInput.placeholder = "Key saved (type to replace)";
    setArtStatus("Key saved.");
  };
  const keyLink = element("a", "", "Get a free key");
  keyLink.href = "https://www.steamgriddb.com/profile/preferences/api";
  keyLink.target = "_blank";
  keyLink.rel = "noopener";
  artStatusNode = element("div", "art-status", missing.length + " games have no cover.");
  const fetchButton = element("button", "action", "Fetch missing art");
  fetchButton.onclick = () => {
    setArtStatus("Starting...");
    appBridge.fetchMissing(JSON.stringify(missingArtRequests()));
  };
  const cancelButton = element("button", "action", "Cancel");
  cancelButton.onclick = () => appBridge.cancel();
  const clearButton = element("button", "action", "Clear fetched art");
  clearButton.onclick = () => {
    appBridge.clearArt();
    loadCachedArt();
    render();
    setArtStatus("Fetched art cleared.");
  };
  const note = element("p", "art-note", "Covers are downloaded once from SteamGridDB to this device only, using your own key, which is required. Art belongs to its artists and owners.");
  return settingSection("Missing covers", note, keyInput, saveKey, keyLink, artStatusNode, fetchButton, cancelButton, clearButton);
}

function renderPanel() {
  const panel = document.getElementById("panel");
  artStatusNode = null;
  catalogNodes = null;
  if (window.location.hash.slice(1) === SETTINGS_HASH) {
    renderSettings(panel);
    panel.hidden = false;
    panel.scrollTop = 0;
    return;
  }
  const entry = allEntries().find((candidate) => candidate.id === decodeURIComponent(window.location.hash.slice(1)));
  if (!entry) {
    panel.hidden = true;
    return;
  }
  const close = element("button", "close", "Close");
  close.onclick = () => { window.location.hash = ""; };
  panel.replaceChildren(close, element("h2", "", entry.title), ...descriptionNodes(entry.id));
  orderVersions(entry.versionIndexes).filter(isListed).forEach((version) => panel.append(renderVersion(version)));
  const optionCount = entry.versionIndexes.reduce((total, index) => total + (data.gameVersions[index].options || []).filter((option) => !isPortOption(option)).length, 0);
  if (optionCount && !includesDualScreen()) {
    const hint = element("div", "dual-hint");
    hint.append(...hiddenHint(optionCount, "dual-screen option", "dualscreen"));
    panel.append(hint);
  }
  panel.hidden = false;
  panel.scrollTop = 0;
}

const RECENT_KEY = "dwmg.recent";
const MAX_RECENT = 8;
const MAX_HERO_CHIPS = 8;
const MIN_FRANCHISE_GAMES = 3;

function loadRecent() {
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY)) || [];
  } catch (failure) {
    return [];
  }
}

function saveRecent(query) {
  const text = query.trim();
  if (!text) return;
  const recent = [text, ...loadRecent().filter((item) => item.toLowerCase() !== text.toLowerCase())].slice(0, MAX_RECENT);
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(recent));
  } catch (failure) {
    // storage unavailable: recents are optional
  }
}

function clearRecent() {
  try {
    localStorage.removeItem(RECENT_KEY);
  } catch (failure) {
    // storage unavailable
  }
}

function franchiseChips() {
  const meta = window.DWMG_IGDB;
  if (!meta || !suggestContext) return [];
  const counts = new Map();
  suggestContext.linked.forEach(({ games }) => {
    new Set(games.flatMap((game) => game[5].map((position) => meta.strings[position]))).forEach((name) => counts.set(name, (counts.get(name) || 0) + 1));
  });
  const ranked = [...counts].filter(([, count]) => count >= MIN_FRANCHISE_GAMES).sort((first, second) => second[1] - first[1] || first[0].localeCompare(second[0]));
  const chosen = [];
  ranked.forEach(([name]) => {
    const words = new Set(DWMGSearch.normalizedTokens(name));
    const overlaps = chosen.some((other) => DWMGSearch.normalizedTokens(other).every((word) => words.has(word)));
    if (!overlaps && chosen.length < MAX_HERO_CHIPS) chosen.push(name);
  });
  return chosen;
}

function platformChips() {
  const counts = new Map();
  data.gameVersions.filter(isListed).forEach((version) => counts.set(version.platform, (counts.get(version.platform) || 0) + 1));
  return [...counts].filter(([code]) => code !== "other").sort((first, second) => second[1] - first[1] || first[0].localeCompare(second[0])).slice(0, MAX_HERO_CHIPS).map(([code]) => code);
}

function runQuery(text) {
  const box = document.getElementById("search");
  box.value = text;
  render();
  window.scrollTo(0, 0);
  focusFirstResult();
}

function runPlatform(code) {
  const platformSelect = document.getElementById("platform");
  platformSelect.value = platformSelect.value === code ? "" : code;
  render();
  window.scrollTo(0, 0);
  focusFirstResult();
}

function chipButton(label, onClick, active) {
  const button = element("button", active ? "chip-button active" : "chip-button", label);
  button.onclick = onClick;
  return button;
}

function heroRow(label, nodes) {
  const row = element("div", "hero-row");
  const scroller = element("div", "hero-scroll");
  scroller.append(...nodes);
  row.append(element("span", "hero-label", label), scroller);
  return row;
}

function renderHero() {
  const hero = document.getElementById("hero");
  const recent = loadRecent();
  hero.hidden = !recent.length || Boolean(readSetting(RECENT_OFF_KEY));
  const clear = chipButton("clear", () => { clearRecent(); renderHero(); }, false);
  clear.classList.add("clear-button");
  hero.replaceChildren(heroRow("Recent", [...recent.map((text) => chipButton(text, () => runQuery(text), false)), clear]));
}

function renderTagline() {
  const repos = new Set(data.gameVersions.flatMap((version) => [...version.repos, ...(version.options || []).map((option) => option.repo)]).map((repo) => String(repo).toLowerCase()));
  document.getElementById("tagline").textContent = allEntries().length.toLocaleString() + " games, " + repos.size.toLocaleString() + " repos and counting";
}

function isCompact() {
  return document.getElementById("header").classList.contains("compact");
}

// Nothing searched or picked yet: the big centered search box shows until the page is scrolled past it.
function isLanding() {
  return activeView === "search" && !document.getElementById("search").value.trim() && !document.getElementById("platform").value;
}

// Only for browsing: a search has its own results to look through.
function renderPills() {
  const pills = document.getElementById("pills");
  pills.hidden = !isCompact() || activeView !== "search" || Boolean(document.getElementById("search").value.trim()) || Boolean(readSetting(PILLS_OFF_KEY));
  pills.replaceChildren();
  if (!pills.hidden) {
    const platform = document.getElementById("platform").value;
    const franchises = franchiseChips();
    pills.append(heroRow("Platform", platformChips().map((code) => chipButton(code, () => runPlatform(code), platform === code))));
    if (franchises.length) pills.append(heroRow("Series", franchises.map((name) => chipButton(name, () => runQuery(name), false))));
  }
  if (window.updateControls) updateControls(); // nav.js loads after the first render
}

let landingHeight = Infinity; // until it is first shown and measured
let compactHeight = 104;

function compactAt() {
  return landingHeight - compactHeight;
}

// The landing header scrolls away with the page; the compact one takes over, fixed, once the results reach its place.
function updateHeader() {
  const compact = !isLanding() || window.scrollY > compactAt();
  if (compact === isCompact()) return;
  document.getElementById("header").classList.toggle("compact", compact);
  renderPills();
  measureHeader();
}

function measureHeader() {
  const height = document.getElementById("header").offsetHeight;
  if (isCompact()) compactHeight = height;
  else landingHeight = height;
  document.body.style.setProperty("--top-space", (isLanding() ? landingHeight : compactHeight) + "px");
}

function describeGame(game) {
  const details = [game.year, game.platforms.slice(0, 4).join(" / ")].filter(Boolean).join(", ");
  return game.name + (details ? " (" + details + ")" : "");
}

function suggestLink(text, href) {
  const link = element("a", "suggest-link", text);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

function renderSuggestions(suggestion, query, entries, platform, includeUnverified) {
  const container = document.getElementById("suggestions");
  const intro = entries.length === 0
    ? (suggestion.game ? "No port found for " + describeGame(suggestion.game) + "." : "No games match \"" + query.trim() + "\".")
    : "Closest matches are above; you might also like:";
  const nodes = [element("div", "suggest-intro", intro)];
  if (entries.length === 0) nodes.push(suggestLink("Check emulator and PC launcher compatibility on EmuReady", "https://www.emuready.com/games?search=" + encodeURIComponent(query.trim())));
  suggestion.sections.forEach((section) => {
    const cards = section.entries.map((entry) => visibleEntry(entry, platform, includeUnverified)).filter(Boolean).map(renderCard);
    if (!cards.length) return;
    const grid = element("div", "suggest-grid");
    grid.append(...cards);
    nodes.push(element("div", "suggest-title", section.title), grid);
  });
  nodes.push(element("div"), suggestLink("Not listed? Open an issue", "https://github.com/OldManGame/dwmg/issues/new?title=" + encodeURIComponent("Add: " + query.trim())));
  container.replaceChildren(...nodes);
  container.hidden = false;
}

function render() {
  const query = document.getElementById("search").value;
  const platform = document.getElementById("platform").value;
  const installedView = activeView === "installed";
  const includeUnverified = installedView || document.getElementById("unverified").checked;
  let entries = search(query, platform, includeUnverified);
  if (installedView) entries = entries.map((entry) => ({ ...entry, allVersionIndexes: entry.versionIndexes, versionIndexes: installedIndexes(entry) })).filter((entry) => entry.versionIndexes.length > 0);
  if (sortOrder && !query.trim()) entries = sortEntries(entries, sortOrder);
  const results = document.getElementById("results");
  results.replaceChildren(...entries.map(renderCard));
  renderHero();
  updateHeader();
  renderPills();
  measureHeader();
  const hiddenGames = !installedView && query.trim() ? countHiddenGames(query, platform) : 0;
  const hint = document.getElementById("dualHint");
  hint.hidden = !hiddenGames;
  const hintParts = includesDualScreen() ? ["ROM hack", "romhacks"] : ["dual-screen-only game", "dualscreen"];
  hint.replaceChildren(...(hiddenGames ? hiddenHint(hiddenGames, ...hintParts) : []));
  const suggestions = document.getElementById("suggestions");
  suggestions.hidden = true;
  const wantsSuggestions = !installedView && query.trim() && (entries.length === 0 || lastBestScore < DWMGSearch.WEAK_BELOW);
  if (wantsSuggestions) renderSuggestions(DWMGSuggest.suggest(suggestContext, query, new Set(entries.map((entry) => entry.id))), query, entries, platform, includeUnverified);
  else if (entries.length === 0) results.append(element("div", "empty", installedView ? "No installed games match." : "No games match."));
  document.getElementById("count").textContent = entries.length + " of " + listedGames + " games";
}

function showView(view) {
  activeView = view;
  document.getElementById("tabSearch").classList.toggle("active", view === "search");
  document.getElementById("tabInstalled").classList.toggle("active", view === "installed");
  document.getElementById("unverified").parentElement.hidden = view === "installed";
  render();
}

function updateInstalledCount() {
  document.getElementById("installedCount").textContent = "(" + new Set(installedRecords.map((record) => record.id)).size + ")";
}

function setUpTabs() {
  if (!packagesBridge) return;
  loadInstalled();
  updateInstalledCount();
  window.DWMG_onResume = () => {
    detectController();
    if (!loadInstalled()) return;
    updateInstalledCount();
    render();
    if (window.location.hash.slice(1) !== SETTINGS_HASH) renderPanel();
  };
  document.getElementById("tabs").hidden = false;
  document.getElementById("tabSearch").onclick = () => showView("search");
  document.getElementById("tabInstalled").onclick = () => showView("installed");
}

function fillPlatforms() {
  const platforms = [...new Set(data.gameVersions.map((version) => version.platform))].sort();
  const select = document.getElementById("platform");
  platforms.forEach((platform) => select.append(new Option(platform, platform)));
}

function setUpSettings() {
  document.getElementById("settingsButton").onclick = () => { window.location.hash = SETTINGS_HASH; };
  if (!appBridge) return;
  window.DWMG_onArtProgress = (done, total) => setArtStatus("Fetching " + done + " of " + total + "...");
  window.DWMG_onArtDone = (summary) => {
    loadCachedArt();
    render();
    setArtStatus(summary);
  };
}

if (typeof document !== "undefined") {
  restoreToggles();
  restoreSort();
  loadDescriptions();
  loadCachedArt();
  setUpSettings();
  setUpCatalog();
  fillPlatforms();
  renderTagline();
  setUpTabs();
  document.getElementById("search").addEventListener("input", () => {
    render();
    window.scrollTo(0, 0);
  });
  document.getElementById("filtersButton").onclick = (event) => {
    const filters = document.getElementById("filters");
    filters.hidden = !filters.hidden;
    event.target.classList.toggle("active", !filters.hidden);
  };
  window.addEventListener("scroll", updateHeader, { passive: true });
  new ResizeObserver(measureHeader).observe(document.getElementById("header"));
  document.getElementById("search").addEventListener("keydown", (event) => { if (event.key === "Enter") saveRecent(event.target.value); });
  document.addEventListener("click", (event) => {
    if (event.target.closest("a.card")) saveRecent(document.getElementById("search").value);
  }, true);
  document.getElementById("platform").addEventListener("change", render);
  document.getElementById("unverified").addEventListener("change", render);
  document.getElementById("romhacks").addEventListener("change", (event) => setToggle("romhacks", event.target.checked));
  window.addEventListener("hashchange", renderPanel);
  render();
  renderPanel();
  if (catalogBridge) catalogBridge.pageLoaded(); // tells the app this downloaded list works
}
