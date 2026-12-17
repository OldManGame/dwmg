// Prototype stand-in: the Android app will set window.DWMG_INSTALLED (same shape) before app.js loads.
// One record per installed game-version id, with the tool that installed it and the repo it came from; via null = installed by hand.
window.DWMG_INSTALLED = [
  { id: "288316523", via: "Obtainium", repo: "doukutsu-rs/doukutsu-rs" },
  { id: "493336672", via: "Quiver", repo: "linkzenic/Shipwright-Ports" },
  { id: "568064888", via: "Recomp Launcher", repo: "mstan/MinishCapRecomp" },
  { id: "806652195", via: "Obtainium", repo: "linkzenic/2ship2harkinian-Ports" },
  { id: "1443510263", via: null, repo: "CheffCorleOne/wolf2009-sp" },
];
