const data = window.DWMG;
const TIER_C_NOTE = "unverified Android claim";
const MAX_PLATFORM_CHIPS = 2;
const installedRecords = typeof window !== "undefined" && window.DWMG_INSTALLED ? window.DWMG_INSTALLED : null;
let activeView = "search";

function installedRecord(versionId) {
  return (installedRecords || []).find((record) => record.id === versionId);
}

function installedLabel(records) {
  const tools = [...new Set(records.map((record) => record.via).filter(Boolean))];
  return "installed" + (tools.length ? " via " + tools.join(", ") : "");
}

function installedIndexes(entry) {
  return entry.versionIndexes.filter((index) => installedRecord(data.gameVersions[index].id));
}

function foldText(text) {
  return text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function buildEntries() {
  const umbrellaOfVersion = new Map();
  data.umbrellas.forEach((umbrella) => umbrella.versions.forEach((index) => umbrellaOfVersion.set(index, umbrella)));
  const entries = data.umbrellas.map((umbrella) => ({ id: umbrella.id, title: umbrella.title, art: umbrella.art, umbrella, versionIndexes: umbrella.versions }));
  data.gameVersions.forEach((version, index) => {
    if (!umbrellaOfVersion.has(index)) entries.push({ id: version.id, title: version.title, art: version.art, umbrella: null, versionIndexes: [index] });
  });
  return entries.sort((first, second) => first.title.localeCompare(second.title));
}

function versionSearchText(version) {
  const repoNames = version.repos.map((repo) => data.repos[repo].name);
  return foldText([version.title, ...repoNames].join(" "));
}

function isVerified(version) {
  return version.repos.some((repo) => data.repos[repo].tier !== "C");
}

function matchingVersionIndexes(entry, query, platform, includeUnverified) {
  return entry.versionIndexes.filter((index) => {
    const version = data.gameVersions[index];
    if (!includeUnverified && !isVerified(version)) return false;
    const entryText = foldText(entry.title);
    const matchesQuery = !query || versionSearchText(version).includes(query) || entryText.includes(query);
    return matchesQuery && (!platform || version.platform === platform);
  });
}

function search(query, platform, includeUnverified = true) {
  const folded = foldText(query.trim());
  return buildEntries()
    .map((entry) => ({ ...entry, versionIndexes: matchingVersionIndexes(entry, folded, platform, includeUnverified) }))
    .filter((entry) => entry.versionIndexes.length > 0);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function artUrl(item) {
  return item.art || null;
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

function renderArt(entry) {
  const art = element("div", "art");
  const platform = data.gameVersions[entry.versionIndexes[0]].platform;
  const url = artUrl(entry);
  if (!url) {
    art.append(renderTile(entry.title, platform));
    return art;
  }
  const image = element("img");
  image.loading = "lazy";
  image.alt = "";
  image.referrerPolicy = "no-referrer";
  image.onerror = () => art.replaceChildren(renderTile(entry.title, platform));
  image.src = url;
  art.append(image);
  return art;
}

function renderRepo(repoKey, record) {
  const repo = data.repos[repoKey];
  const installedHere = record && record.repo === repo.name;
  const row = element("div", "repo");
  const nameLink = element("a", "repo-name", repo.name);
  nameLink.href = repo.links.GitHub;
  nameLink.target = "_blank";
  nameLink.rel = "noopener";
  row.append(nameLink, " ");
  if (repo.description) {
    const help = element("span", "help", "?");
    help.tabIndex = 0;
    help.dataset.tip = repo.description;
    row.append(help);
  }
  if (repo.tier === "C") row.append(element("span", "badge", TIER_C_NOTE));
  if (repo.dead) row.append(element("span", "badge dead", "repo missing"));
  row.append(element("br"));
  Object.entries(repo.links).filter(([label]) => label !== "GitHub").forEach(([label, url]) => {
    const link = element("a", installedHere && label === record.via ? "installed" : "", label);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    row.append(link);
  });
  return row;
}

function renderCard(entry) {
  const card = element("a", "card");
  card.href = "#" + entry.id;
  card.append(renderArt(entry));
  const body = element("div", "card-body");
  body.append(element("div", "card-title", entry.title));
  const versions = entry.versionIndexes.map((index) => data.gameVersions[index]);
  const platformVersions = (entry.allVersionIndexes || entry.versionIndexes).map((index) => data.gameVersions[index]);
  const installedPlatforms = new Set(platformVersions.filter((version) => installedRecord(version.id)).map((version) => version.platform));
  const platforms = [...new Set(platformVersions.map((version) => version.platform))].sort((first, second) => installedPlatforms.has(second) - installedPlatforms.has(first));
  const shownPlatforms = platforms.length > MAX_PLATFORM_CHIPS ? platforms.slice(0, 1) : platforms;
  shownPlatforms.forEach((platform) => body.append(element("span", installedPlatforms.has(platform) ? "chip installed" : "chip", platform)));
  if (shownPlatforms.length < platforms.length) body.append(element("span", "chip", platforms.length - shownPlatforms.length + " other"));
  if (entry.umbrella && versions.length > 1) body.append(element("span", "chip", versions.length + " versions"));
  const installedRecordsShown = versions.map((version) => installedRecord(version.id)).filter(Boolean);
  if (installedRecordsShown.length) body.append(element("span", "badge installed", installedLabel(installedRecordsShown)));
  if (versions.every((version) => !isVerified(version))) body.append(element("span", "badge", TIER_C_NOTE));
  card.append(body);
  return card;
}

function renderVersion(index) {
  const version = data.gameVersions[index];
  const block = element("div", "version");
  const record = installedRecord(version.id);
  block.append(element("span", record ? "chip installed" : "chip", version.platform + (version.guessed ? " (guessed)" : "")));
  if (record) block.append(element("span", "badge installed", installedLabel([record])));
  version.repos.forEach((repo) => block.append(renderRepo(repo, record)));
  return block;
}

function renderPanel() {
  const panel = document.getElementById("panel");
  const entry = buildEntries().find((candidate) => candidate.id === decodeURIComponent(window.location.hash.slice(1)));
  if (!entry) {
    panel.hidden = true;
    return;
  }
  const close = element("button", "close", "Close");
  close.onclick = () => { window.location.hash = ""; };
  panel.replaceChildren(close, renderArt(entry), element("h2", "", entry.title));
  const installedFirst = [...entry.versionIndexes].sort((first, second) => Boolean(installedRecord(data.gameVersions[second].id)) - Boolean(installedRecord(data.gameVersions[first].id)));
  installedFirst.forEach((index) => panel.append(renderVersion(index)));
  panel.hidden = false;
  panel.scrollTop = 0;
}

function render() {
  const query = document.getElementById("search").value;
  const platform = document.getElementById("platform").value;
  const installedView = activeView === "installed";
  const includeUnverified = installedView || document.getElementById("unverified").checked;
  let entries = search(query, platform, includeUnverified);
  if (installedView) entries = entries.map((entry) => ({ ...entry, allVersionIndexes: entry.versionIndexes, versionIndexes: installedIndexes(entry) })).filter((entry) => entry.versionIndexes.length > 0);
  const results = document.getElementById("results");
  results.replaceChildren(...entries.map(renderCard));
  if (entries.length === 0) results.append(element("div", "empty", installedView ? "No installed games match." : "No games match."));
  const versionCount = entries.reduce((total, entry) => total + entry.versionIndexes.length, 0);
  document.getElementById("count").textContent = versionCount + " of " + data.gameVersions.length + " game-versions";
}

function showView(view) {
  activeView = view;
  document.getElementById("tabSearch").classList.toggle("active", view === "search");
  document.getElementById("tabInstalled").classList.toggle("active", view === "installed");
  document.getElementById("unverified").parentElement.hidden = view === "installed";
  render();
}

function setUpTabs() {
  if (!installedRecords) return;
  const installedVersionIds = new Set(installedRecords.map((record) => record.id));
  document.getElementById("installedCount").textContent = "(" + data.gameVersions.filter((version) => installedVersionIds.has(version.id)).length + ")";
  document.getElementById("tabs").hidden = false;
  document.getElementById("tabSearch").onclick = () => showView("search");
  document.getElementById("tabInstalled").onclick = () => showView("installed");
}

function fillPlatforms() {
  const platforms = [...new Set(data.gameVersions.map((version) => version.platform))].sort();
  const select = document.getElementById("platform");
  platforms.forEach((platform) => select.append(new Option(platform, platform)));
}

if (typeof document !== "undefined") {
  fillPlatforms();
  setUpTabs();
  document.getElementById("search").addEventListener("input", render);
  document.getElementById("platform").addEventListener("change", render);
  document.getElementById("unverified").addEventListener("change", render);
  window.addEventListener("hashchange", renderPanel);
  render();
  renderPanel();
}
