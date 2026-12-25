// What the app says about newer app versions and old game lists (app only; the public site leaves this file out).
// info: the app's DWMGCatalog.info(). Its values come from a downloaded manifest, so nothing is used before it is checked.
const DWMGUpdate = (() => {
  const RELEASE_URL = "https://github.com/OldManGame/dwmg-app/releases/tag/v";
  const VERSION = /^\d+(\.\d+)*$/;
  const OLD_LIST_DAYS = 14;
  const MS_PER_DAY = 24 * 60 * 60 * 1000;

  function isVersion(text) {
    return typeof text === "string" && VERSION.test(text);
  }

  // Number by number: 0.10 is newer than 0.9.
  function isNewer(candidate, installed) {
    if (!isVersion(candidate) || !isVersion(installed)) return false;
    const [offered, current] = [candidate, installed].map((version) => version.split(".").map(Number));
    for (let position = 0; position < Math.max(offered.length, current.length); position++) {
      const difference = (offered[position] || 0) - (current[position] || 0);
      if (difference) return difference > 0;
    }
    return false;
  }

  function releaseUrl(version) {
    return isVersion(version) ? RELEASE_URL + version : null;
  }

  function newerRelease(info, installed) {
    return info.app && isNewer(info.app.version, installed) ? info.app : null;
  }

  // The start screen line. "Not now" hides one version; while the app is too old for the lists it only lasts until the next launch.
  function notice(info, installed, skippedVersion, dismissed) {
    const release = newerRelease(info, installed);
    const version = release ? release.version : null;
    if (info.appTooOld) {
      const text = (version ? "Update to DWMG " + version : "Update the app") + " to get newer game lists.";
      return dismissed ? null : { text, version };
    }
    if (!release || version === skippedVersion) return null;
    return { text: "DWMG " + version + " is available" + (release.summary ? ": " + release.summary : ""), version };
  }

  function isOldList(listDate, now) {
    return Math.floor((now - new Date(listDate + "T00:00")) / MS_PER_DAY) > OLD_LIST_DAYS;
  }

  return { isNewer, releaseUrl, newerRelease, notice, isOldList };
})();

if (typeof module !== "undefined") module.exports = DWMGUpdate;
