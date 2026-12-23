// Matches the Android app's installed packages to game-versions (app only; the public site leaves this file out).
// packages: [{ id, installer, signers: [sha256] }]; result: [{ id, via, repo }], one record per matched package.
const DWMGInstalled = (() => {
  const INSTALLER_NAMES = {
    "io.github.kalasyan.recompa": "Recompa",
    "dev.imranr.obtainium": "Obtainium",
    "com.tanookistudios.decompbuddy": "Decomp Buddy",
    "com.droiddeck.launcher": "DroidDeck",
  };

  function buildIndex(data) {
    const claimsByPackage = new Map();
    data.gameVersions.forEach((version) => version.repos.forEach((repoKey) => {
      const repo = data.repos[repoKey];
      Object.entries(repo.packages || {}).forEach(([packageId, signers]) => {
        if (!claimsByPackage.has(packageId)) claimsByPackage.set(packageId, []);
        claimsByPackage.get(packageId).push({ versionId: version.id, repo: repo.name, signers });
      });
    }));
    return claimsByPackage;
  }

  function signedClaims(claims, installed) {
    return claims.filter((claim) => claim.signers.some((signer) => installed.signers.includes(signer)));
  }

  // Forks often share a package id, so the signer picks the fork. Without a signer match the repo is only named when
  // it is the id's sole user and has no known signer, and ids used by several games (org.libsdl.app) are dropped.
  function matchPackage(claims, installed) {
    const signed = signedClaims(claims, installed);
    const candidates = signed.length ? signed : claims;
    if (new Set(candidates.map((claim) => claim.versionId)).size > 1) return null;
    const repoKnown = candidates.length === 1 && (signed.length > 0 || candidates[0].signers.length === 0);
    return { id: candidates[0].versionId, via: INSTALLER_NAMES[installed.installer] || null, repo: repoKnown ? candidates[0].repo : null };
  }

  function match(claimsByPackage, packages) {
    const listed = packages.filter((installed) => claimsByPackage.has(installed.id));
    return listed.map((installed) => matchPackage(claimsByPackage.get(installed.id), installed)).filter(Boolean);
  }

  // Installed apps that play several games: the app is certain, which of its games are set up is not.
  function matchApps(claimsByPackage, packages) {
    return packages.flatMap((installed) => {
      const claims = claimsByPackage.get(installed.id) || [];
      const signed = signedClaims(claims, installed);
      const candidates = signed.length ? signed : claims;
      const repoKnown = new Set(candidates.map((claim) => claim.repo)).size === 1 && (signed.length > 0 || candidates[0].signers.length === 0);
      return repoKnown && candidates.length > 1 ? [{ repo: candidates[0].repo, via: INSTALLER_NAMES[installed.installer] || null }] : [];
    });
  }

  return { buildIndex, match, matchApps };
})();

if (typeof module !== "undefined") module.exports = DWMGInstalled;
