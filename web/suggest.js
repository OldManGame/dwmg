// "Nothing found / weak results" suggestions. DOM-free so node can run it (see ../test/).
const DWMGSuggest = (() => {
  const Search = typeof DWMGSearch !== "undefined" ? DWMGSearch : require("./search.js");
  const platformCodes = typeof IGDB_PLATFORM_CODES !== "undefined" ? IGDB_PLATFORM_CODES : require("./platforms.js").IGDB_PLATFORM_CODES;
  const SECTION_LIMIT = 6;
  const SKIPPED_ORIGINS = new Set(["pc", "mobile", "other"]);

  function buildContext(entries, data, meta) {
    const gameById = new Map();
    const gameByName = new Map();
    const wordIndex = new Map();
    if (meta) {
      meta.games.forEach((game) => {
        gameById.set(game[0], game);
        [meta.strings[game[1]], ...game[4].map((position) => meta.strings[position])].forEach((name) => {
          const tokens = Search.normalizedTokens(name);
          const key = tokens.join(" ");
          if (key && !gameByName.has(key)) gameByName.set(key, game);
          tokens.forEach((token) => {
            if (!wordIndex.has(token)) wordIndex.set(token, []);
            wordIndex.get(token).push({ game, tokens });
          });
        });
      });
    }
    const linked = entries.map((entry) => {
      const gameIds = entry.versionIndexes.map((index) => meta && meta.ours[data.gameVersions[index].id]).filter(Boolean);
      return { entry, games: gameIds.map((id) => gameById.get(id)).filter(Boolean) };
    });
    return { entries, data, meta, gameById, gameByName, wordIndex, linked };
  }

  function resolveGame(context, query) {
    const tokens = Search.normalizedTokens(query);
    if (!tokens.length || !context.meta) return null;
    const exact = context.gameByName.get(tokens.join(" "));
    if (exact) return exact;
    const candidates = (context.wordIndex.get(tokens[0]) || []).filter((candidate) => tokens.every((token) => candidate.tokens.includes(token)));
    return candidates.reduce((best, candidate) => (!best || candidate.game[3] > best[3] ? candidate.game : best), null);
  }

  function describeGame(context, game) {
    const strings = context.meta.strings;
    return { name: strings[game[1]], year: game[2] || null, platforms: game[7].map((position) => strings[position]), franchises: game[5].map((position) => strings[position]) };
  }

  function linkedMatching(context, excluded, matches) {
    return context.linked
      .filter(({ entry, games }) => !excluded.has(entry.id) && games.some(matches))
      .map(({ entry, games }) => ({ entry, popularity: Math.max(...games.map((linkedGame) => linkedGame[3])) }))
      .sort((first, second) => second.popularity - first.popularity)
      .slice(0, SECTION_LIMIT)
      .map(({ entry }) => entry);
  }

  function sameFranchise(context, game, excluded) {
    const franchises = new Set(game[5]);
    return linkedMatching(context, excluded, (linkedGame) => linkedGame[0] !== game[0] && linkedGame[5].some((position) => franchises.has(position)));
  }

  function similarGames(context, game, excluded) {
    const similar = new Set(game[8]);
    return linkedMatching(context, excluded, (linkedGame) => similar.has(linkedGame[0]));
  }

  function originPlatformCodes(context, game) {
    const codes = game[7].map((position) => platformCodes[context.meta.strings[position]]).filter((code) => code && !SKIPPED_ORIGINS.has(code));
    return [...new Set(codes)].slice(0, 2);
  }

  function entriesOnPlatforms(context, codes, excluded, data) {
    return context.linked
      .filter(({ entry }) => !excluded.has(entry.id) && entry.versionIndexes.some((index) => codes.includes(data.gameVersions[index].platform)))
      .map(({ entry, games }) => {
        const versions = entry.versionIndexes.map((index) => data.gameVersions[index]);
        const verified = versions.some((version) => version.repos.some((repo) => data.repos[repo].tier === "A"));
        return { entry, verified, popularity: games.length ? Math.max(...games.map((game) => game[3])) : 0 };
      })
      .sort((first, second) => Number(second.verified) - Number(first.verified) || second.popularity - first.popularity)
      .slice(0, SECTION_LIMIT)
      .map(({ entry }) => entry);
  }

  function nearestTitles(context, query, excluded) {
    const wanted = Search.normalizedTokens(query).join(" ");
    const limit = Math.max(2, Math.floor(wanted.length * 0.3));
    return context.entries
      .filter((entry) => !excluded.has(entry.id))
      .map((entry) => ({ entry, distance: Search.editDistance(wanted, Search.normalizedTokens(entry.title).join(" "), limit) }))
      .filter(({ distance }) => distance <= limit)
      .sort((first, second) => first.distance - second.distance)
      .slice(0, SECTION_LIMIT)
      .map(({ entry }) => entry);
  }

  // shownIds: entry ids already in the results list. Returns { game, sections: [{ title, entries }] }.
  function suggest(context, query, shownIds = new Set()) {
    const game = resolveGame(context, query);
    const sections = [];
    const excluded = new Set(shownIds);
    if (game) {
      const info = describeGame(context, game);
      const franchise = sameFranchise(context, game, excluded);
      franchise.forEach((entry) => excluded.add(entry.id));
      if (franchise.length) sections.push({ title: "More from " + info.franchises[0], entries: franchise });
      const similar = similarGames(context, game, excluded);
      similar.forEach((entry) => excluded.add(entry.id));
      if (similar.length) sections.push({ title: "Similar games", entries: similar });
      const codes = originPlatformCodes(context, game);
      const sameOrigin = codes.length ? entriesOnPlatforms(context, codes, excluded, context.data) : [];
      if (sameOrigin.length) sections.push({ title: "Other " + codes.join(" / ") + " ports", entries: sameOrigin });
      return { game: info, sections };
    }
    const nearest = nearestTitles(context, query, excluded);
    if (nearest.length) sections.push({ title: "Did you mean", entries: nearest });
    return { game: null, sections };
  }

  return { buildContext, suggest, resolveGame };
})();

if (typeof module !== "undefined") module.exports = DWMGSuggest;
