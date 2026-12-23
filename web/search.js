// Ranked, forgiving game search. DOM-free so node can run it (see ../test/).
const DWMGSearch = (() => {
  const platformSynonyms = typeof PLATFORM_SYNONYMS !== "undefined" ? PLATFORM_SYNONYMS : require("./platforms.js").PLATFORM_SYNONYMS;
  const ROMAN = { ii: "2", iii: "3", iv: "4", v: "5", vi: "6", vii: "7", viii: "8", ix: "9", x: "10", xi: "11", xii: "12", xiii: "13", xiv: "14", xv: "15", xvi: "16" };
  const SCORE = { exactTitle: 100, titlePrefix: 80, alias: 65, titleWordExact: 70, titleWordPrefix: 60, aliasPrefix: 58, franchise: 40, repo: 30, fuzzy: 20, platformOnly: 60 };
  const WEAK_BELOW = 55;

  function fold(text) {
    return text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  function rawTokens(text) {
    return fold(text).replace(/&/g, " and ").replace(/['\u2019]/g, "").replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
  }

  function toDigits(tokens) {
    return tokens.map((token) => ROMAN[token] || token);
  }

  function dropLeadingThe(tokens) {
    return tokens[0] === "the" && tokens.length > 1 ? tokens.slice(1) : tokens;
  }

  function normalizedTokens(text) {
    return toDigits(dropLeadingThe(rawTokens(text)));
  }

  function initialsOf(tokens) {
    return tokens.map((token) => (/^\d+$/.test(token) || ROMAN[token] ? token : token[0])).join("");
  }

  function aliasesFor(title) {
    const aliases = new Set();
    const whole = dropLeadingThe(rawTokens(title));
    const afterColon = rawTokens(title.includes(":") ? title.slice(title.indexOf(":") + 1) : "");
    [whole, afterColon].filter((tokens) => tokens.length > 1).forEach((tokens) => {
      aliases.add(initialsOf(tokens));
      aliases.add(initialsOf(toDigits(tokens)));
    });
    return [...aliases];
  }

  function editDistance(first, second, limit) {
    if (Math.abs(first.length - second.length) > limit) return limit + 1;
    let beforePrevious = null;
    let previous = Array.from({ length: second.length + 1 }, (_, column) => column);
    for (let row = 1; row <= first.length; row++) {
      const current = [row];
      for (let column = 1; column <= second.length; column++) {
        const cost = first[row - 1] === second[column - 1] ? 0 : 1;
        current[column] = Math.min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + cost);
        const swapped = row > 1 && column > 1 && first[row - 1] === second[column - 2] && first[row - 2] === second[column - 1];
        if (swapped) current[column] = Math.min(current[column], beforePrevious[column - 2] + 1);
      }
      beforePrevious = previous;
      previous = current;
    }
    return previous[second.length];
  }

  function fuzzyLimit(token) {
    return token.length >= 8 ? 2 : token.length >= 5 ? 1 : 0;
  }

  function buildIndex(entries, data, extras = {}) {
    return entries.map((entry) => {
      const versions = entry.versionIndexes.map((index) => data.gameVersions[index]);
      const titleTokens = normalizedTokens(entry.title);
      const repoWords = new Set();
      versions.forEach((version) => version.repos.forEach((repoKey) => normalizedTokens(data.repos[repoKey].name + " " + (data.repos[repoKey].app || "")).forEach((word) => repoWords.add(word))));
      const extra = extras[entry.id] || { names: [], franchises: [] };
      return {
        entry, titleTokens, titleText: titleTokens.join(" "),
        aliases: new Set([...aliasesFor(entry.title), ...extra.names.flatMap(aliasesFor), ...extra.names.map((name) => normalizedTokens(name).join(" "))]),
        franchiseWords: new Set(extra.franchises.flatMap(normalizedTokens)),
        repoWords, platforms: new Set(versions.map((version) => version.platform)),
        verified: versions.some((version) => Boolean(version.options) || version.repos.some((repoKey) => data.repos[repoKey].tier !== "C")),
      };
    });
  }

  function extractPlatforms(tokens) {
    const wanted = new Set();
    const phrases = Object.entries(platformSynonyms).flatMap(([code, words]) => words.map((word) => [code, word.split(" ")]))
      .sort((first, second) => second[1].length - first[1].length);
    const remaining = [];
    for (let position = 0; position < tokens.length;) {
      const hit = phrases.find(([, words]) => words.every((word, offset) => tokens[position + offset] === word));
      if (hit) { wanted.add(hit[0]); position += hit[1].length; } else remaining.push(tokens[position++]);
    }
    return { wanted, remaining };
  }

  function tokenScore(token, record) {
    if (record.titleTokens.includes(token)) return SCORE.titleWordExact;
    if (record.aliases.has(token)) return SCORE.alias;
    if (record.titleTokens.some((word) => word.startsWith(token))) return SCORE.titleWordPrefix;
    if (token.length >= 3 && [...record.aliases].some((alias) => alias.length > token.length && alias.startsWith(token) && /^\d+$/.test(alias.slice(token.length)))) return SCORE.aliasPrefix;
    if ((record.franchiseWords || new Set()).has(token)) return SCORE.franchise;
    if (record.repoWords.has(token) || [...record.repoWords].some((word) => token.length >= 3 && word.startsWith(token))) return SCORE.repo;
    const limit = fuzzyLimit(token);
    if (limit && record.titleTokens.some((word) => editDistance(token, word, limit) <= limit)) return SCORE.fuzzy;
    return 0;
  }

  function scoreRecord(record, tokens, wantedPlatforms) {
    if (wantedPlatforms.size && ![...wantedPlatforms].some((code) => record.platforms.has(code))) return 0;
    if (!tokens.length) return SCORE.platformOnly;
    const query = tokens.join(" ");
    if (record.titleText === query) return SCORE.exactTitle;
    if (record.titleText.startsWith(query + " ")) return SCORE.titlePrefix;
    const matchedShare = tokens.length / Math.max(record.titleTokens.length, tokens.length);
    const aliasScore = record.aliases.has(tokens.join("")) ? SCORE.alias + 9 * matchedShare : 0;
    const scores = tokens.map((token) => tokenScore(token, record));
    const tokenResult = scores.some((score) => score === 0) ? 0 : Math.min(...scores) + 9 * matchedShare;
    return Math.max(aliasScore, tokenResult);
  }

  // meta = window.DWMG_IGDB: games [id, name, year, rating, alt, franchise, genres, platforms, similar] with string-table indexes.
  function extrasFromMeta(entries, data, meta) {
    const gameById = new Map(meta.games.map((game) => [game[0], game]));
    const extras = {};
    entries.forEach((entry) => {
      const names = new Set();
      const franchises = new Set();
      entry.versionIndexes.forEach((index) => {
        const game = gameById.get(meta.ours[data.gameVersions[index].id]);
        if (!game) return;
        names.add(meta.strings[game[1]]);
        game[4].forEach((position) => names.add(meta.strings[position]));
        game[5].forEach((position) => franchises.add(meta.strings[position]));
      });
      if (names.size) extras[entry.id] = { names: [...names], franchises: [...franchises] };
    });
    return extras;
  }

  function rank(index, queryText) {
    const { wanted, remaining } = extractPlatforms(normalizedTokens(queryText));
    if (!remaining.length && !wanted.size) return index.map((record) => ({ entry: record.entry, score: 0 }));
    return index
      .map((record) => ({ record, score: scoreRecord(record, remaining, wanted) }))
      .filter((scored) => scored.score > 0)
      .sort((first, second) => second.score - first.score || Number(second.record.verified) - Number(first.record.verified) || first.record.entry.title.localeCompare(second.record.entry.title))
      .map(({ record, score }) => ({ entry: record.entry, score }));
  }

  return { buildIndex, extrasFromMeta, editDistance, rank, normalizedTokens, aliasesFor, WEAK_BELOW };
})();

if (typeof module !== "undefined") module.exports = DWMGSearch;
