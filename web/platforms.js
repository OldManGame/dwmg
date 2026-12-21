// Our platform codes -> words people type for them. Also used later to map IGDB platform names.
const PLATFORM_SYNONYMS = {
  n64: ["n64", "nintendo 64"], ps1: ["ps1", "psx", "psone", "playstation", "playstation 1"], ps2: ["ps2", "playstation 2"],
  ps3: ["ps3", "playstation 3"], ps4: ["ps4", "playstation 4"], psp: ["psp", "playstation portable"],
  vita: ["vita", "ps vita", "psvita"], x360: ["x360", "xbox 360"], xbox: ["xbox", "original xbox"],
  switch: ["switch", "nintendo switch"], switch2: ["switch 2", "switch2"], gc: ["gc", "gamecube", "game cube"],
  wii: ["wii"], wiiu: ["wii u", "wiiu"], gba: ["gba", "game boy advance"], gbc: ["gbc", "game boy color"],
  gb: ["gb", "game boy", "gameboy"], nds: ["nds", "ds", "nintendo ds"], "3ds": ["3ds", "nintendo 3ds"],
  snes: ["snes", "super nintendo", "super nes", "sfc"], nes: ["nes", "famicom"], genesis: ["genesis", "mega drive", "megadrive"],
  dc: ["dc", "dreamcast"], saturn: ["saturn", "sega saturn"], gg: ["game gear"], sms: ["master system"],
  dos: ["dos", "ms dos"], pc: ["pc", "windows"], arcade: ["arcade"], amiga: ["amiga"], mobile: ["mobile", "android", "ios"], other: [],
};

// Oldest first by console launch; pc, mobile and other have no launch date and go last.
const PLATFORM_ORDER = [
  "arcade", "dos", "nes", "amiga", "sms", "genesis", "gb", "gg", "snes", "saturn", "ps1", "n64", "gbc", "dc", "ps2", "gba", "gc", "xbox",
  "nds", "psp", "x360", "ps3", "wii", "3ds", "vita", "wiiu", "ps4", "switch", "ps5", "switch2", "pc", "mobile", "other",
];

// IGDB platform abbreviation -> our platform code (platforms we do not track are left out).
const IGDB_PLATFORM_CODES = {
  PC: "pc", PS4: "ps4", Switch: "switch", "Switch 2": "switch2", PS3: "ps3", X360: "x360", PS2: "ps2", Wii: "wii", PS1: "ps1", PSP: "psp",
  DOS: "dos", WiiU: "wiiu", "3DS": "3ds", NDS: "nds", Vita: "vita", XBOX: "xbox", GBA: "gba", SNES: "snes", SFAM: "snes", NGC: "gc",
  "Genesis/MegaDrive": "genesis", Amiga: "amiga", NES: "nes", famicom: "nes", N64: "n64", Saturn: "saturn", GBC: "gbc", "Game Boy": "gb",
  DC: "dc", SMS: "sms", "Game Gear": "gg", Arcade: "arcade", Android: "mobile", iOS: "mobile", Mobile: "mobile",
};

if (typeof module !== "undefined") module.exports = { PLATFORM_ORDER, PLATFORM_SYNONYMS, IGDB_PLATFORM_CODES };
