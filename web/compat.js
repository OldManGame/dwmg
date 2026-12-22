// Compatibility evidence for the game page (DOM-free). It repeats what players and projects say; it never predicts.
const DWMGCompat = (() => {
  const MOSTLY_WORKS = 0.75;
  const MIN_REPORTS_TO_LEAD = 3;
  const SAME_DEVICE = { aynthormax: "aynthor", aynthorpro: "aynthor", aynthorbase: "aynthor" };

  // Same rule as device_key in compat.py.
  function deviceKey(name) {
    const key = name.toLowerCase().replace(/[^a-z0-9]/g, "").replace(/^moorechip/, "");
    return SAME_DEVICE[key] || key;
  }

  function verdict([works, broken]) {
    const share = works / (works + broken);
    return share >= MOSTLY_WORKS ? "good" : share >= 0.5 ? "mixed" : "bad";
  }

  function countText([works, broken]) {
    const total = works + broken;
    if (works >= broken) return works + " of " + total + (total === 1 ? " says" : " say") + " it works";
    return broken + " of " + total + (total === 1 ? " says" : " say") + " it's broken";
  }

  // repo: a record from data.repos (may carry reports); app: an entry from data.apps (may carry device notes); device: position in data.devices.keys, -1 when it has no reports anywhere, null when unknown.
  function evidence(repo, app, device) {
    const reports = repo && repo.reports;
    const lines = [];
    if (device !== null) {
      const mine = reports && reports.by[device];
      const note = app && app.devices && app.devices[device];
      if (mine) lines.push({ who: "Your device", state: verdict(mine), text: countText(mine), date: mine[2], current: mine[3] });
      else if (note) lines.push({ who: "Your device", state: "claim", text: note, source: "says the project" });
      else lines.push({ who: "Your device", state: "none", text: "No reports" });
    }
    lines.push(reports ? { who: "All devices", state: verdict(reports.all), text: countText(reports.all) } : { who: "All devices", state: "none", text: "No reports" });
    return lines;
  }

  function rank(repo, app, device) {
    const mine = repo && repo.reports && device !== null ? repo.reports.by[device] : null;
    const all = repo && repo.reports ? repo.reports.all : null;
    if (mine) return { good: 0, mixed: 3, bad: 4 }[verdict(mine)];
    if (app && app.devices && app.devices[device]) return 1;
    return all && verdict(all) === "bad" ? 3 : 2;
  }

  // choices: [{ repo, app, ... }] in their usual order. Best evidence first; ties go to more reports, then a released APK, then the usual order.
  function order(choices, device) {
    const reportCount = ({ repo }) => {
      const reports = repo && repo.reports;
      const counted = reports && ((device !== null && reports.by[device]) || reports.all);
      return counted ? counted[0] : 0;
    };
    return choices.map((choice, position) => ({ choice, position, place: rank(choice.repo, choice.app, device), count: reportCount(choice), apk: Number(Boolean((choice.repo && choice.repo.apk) || (choice.app && choice.app.apk))) }))
      .sort((first, second) => first.place - second.place || second.count - first.count || second.apk - first.apk || first.position - second.position)
      .map(({ choice }) => choice);
  }

  // The first choice is only singled out when there is something to choose from and enough reports behind it.
  function leadsForDevice(ordered, device) {
    const mine = ordered.length > 1 && device !== null && ordered[0].repo && ordered[0].repo.reports ? ordered[0].repo.reports.by[device] : null;
    return Boolean(mine) && mine[0] + mine[1] >= MIN_REPORTS_TO_LEAD && verdict(mine) === "good";
  }

  return { deviceKey, evidence, order, leadsForDevice };
})();

if (typeof module !== "undefined") module.exports = DWMGCompat;
