// Date orders for the game list (DOM-free): "added" = the day DWMG first listed the game, "release" = its newest Android APK.
const DWMGSort = (() => {
  const MAX_APP_GAMES = 10; // an update of an app for more games than this would move them all to the top at once

  function latest(dates) {
    return dates.reduce((best, date) => (date > best ? date : best), "");
  }

  function earliest(dates) {
    return dates.filter(Boolean).reduce((best, date) => (!best || date < best ? date : best), "");
  }

  function buildReleaseLookup(data) {
    const gamesPerApp = new Map();
    data.gameVersions.forEach((version) => {
      const apps = new Set((version.options || []).map((option) => option.repo.toLowerCase()));
      apps.forEach((app) => gamesPerApp.set(app, (gamesPerApp.get(app) || 0) + 1));
    });
    return (version, countsOption) => {
      const apps = (version.options || []).filter(countsOption).map((option) => option.repo.toLowerCase());
      const appRecords = apps.filter((app) => gamesPerApp.get(app) <= MAX_APP_GAMES).map((app) => data.apps[app] || {});
      const repoRecords = version.repos.map((repo) => data.repos[repo]).filter((repo) => !(repo.games > MAX_APP_GAMES));
      const records = [...repoRecords, ...appRecords];
      return latest(records.filter((record) => record.apk).map((record) => record.apk[1]));
    };
  }

  // A game on several platforms was added when its first version was.
  function addedDate(versions) {
    return earliest(versions.map((version) => version.added));
  }

  function catalogDate(versions) {
    return earliest(versions.map((version) => version.catalogDate));
  }

  // items: [{ dates: [main date, tie-breaker, ...] }]. Newest first, missing dates last, otherwise in the order given.
  function newestFirst(items) {
    return [...items].sort((first, second) => {
      const position = first.dates.findIndex((date, index) => date !== second.dates[index]);
      if (position < 0) return 0;
      return first.dates[position] < second.dates[position] ? 1 : -1;
    });
  }

  return { buildReleaseLookup, latest, addedDate, catalogDate, newestFirst };
})();

if (typeof module !== "undefined") module.exports = DWMGSort;
