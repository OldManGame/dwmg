// Local check against a connected device (read-only adb): node test/device.js [out.json]
// Runs the matcher on the real package list and web/data.js; optionally saves the package list the app would see.
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const DWMGInstalled = require("../web/installed.js");

const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../web/data.js"), "utf8"), sandbox);
const data = sandbox.window.DWMG;
const claimsByPackage = DWMGInstalled.buildIndex(data);
const APK_TAIL_BYTES = 8 * 1024 * 1024;
const SIGNATURE_SCHEME_IDS = [0x7109871a, 0xf05368c0];
const adbShell = (...command) => execFileSync("adb", ["shell", ...command], { encoding: "utf8" });

// First certificate in the APK Signature Scheme v2/v3 block, which sits just before the zip's central directory.
function readSigners(packageId) {
  const apkPath = adbShell("pm", "path", packageId).split(/\r?\n/).find((line) => line.endsWith("/base.apk")).replace("package:", "");
  const tail = execFileSync("adb", ["exec-out", "tail", "-c", String(APK_TAIL_BYTES), apkPath], { maxBuffer: 2 * APK_TAIL_BYTES });
  const magicAt = tail.lastIndexOf("APK Sig Block 42");
  if (magicAt < 0) return [];
  const blockEnd = magicAt - 8;
  let position = magicAt + 16 - Number(tail.readBigUInt64LE(blockEnd));
  while (position >= 0 && position < blockEnd) {
    const length = Number(tail.readBigUInt64LE(position));
    if (SIGNATURE_SCHEME_IDS.includes(tail.readUInt32LE(position + 8))) {
      const digestsAt = position + 24; // skips pair length, id, and the signers, signer and signed-data lengths
      const certificateAt = digestsAt + 4 + tail.readUInt32LE(digestsAt) + 4;
      const certificate = tail.subarray(certificateAt + 4, certificateAt + 4 + tail.readUInt32LE(certificateAt));
      return [createHash("sha256").update(certificate).digest("hex")];
    }
    position += 8 + length;
  }
  return [];
}

const packages = adbShell("pm", "list", "packages", "-3", "-i").split(/\r?\n/).filter(Boolean).map((line) => {
  const [, id, installer] = line.match(/^package:(\S+)\s+installer=(\S+)/);
  const signers = claimsByPackage.has(id) ? readSigners(id) : [];
  return { id, installer: installer === "null" ? null : installer, signers };
});
if (process.argv[2]) fs.writeFileSync(process.argv[2], JSON.stringify(packages));

const titles = new Map(data.gameVersions.map((version) => [version.id, version.title + " (" + version.platform + ")"]));
packages.filter((installed) => claimsByPackage.has(installed.id)).forEach((installed) => {
  const [record] = DWMGInstalled.match(claimsByPackage, [installed]);
  const outcome = record ? [titles.get(record.id), record.repo || "repo unknown", record.via || "-"].join(" | ") : "dropped: several games use this id";
  console.log(installed.id, "|", installed.signers.length ? "signer read" : "NO SIGNER READ", "|", outcome);
});
const records = DWMGInstalled.match(claimsByPackage, packages);
console.log(packages.length, "packages,", records.length, "matched,", new Set(records.map((record) => record.id)).size, "game-versions");
