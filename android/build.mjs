/**
 * Builds the Android app (a Trusted Web Activity around the live site) without asking anything.
 *
 *   node android/build.mjs
 *
 * It installs nothing into the project: the JDK 17 and the Android SDK live in ~/.bubblewrap, and Bubblewrap
 * itself is the global @bubblewrap/cli (android/README.md has the four downloads). What it does, in order:
 *   1. points Bubblewrap at the JDK and the Android SDK (~/.bubblewrap/config.json);
 *   2. makes the signing key the first time (android/keystore/pallia.keystore), with the password from
 *      ANDROID_KEYSTORE_PASSWORD in .env: the key never leaves this PC and is never committed;
 *   3. generates the Android project from android/twa-manifest.json, then builds and signs the APK and the
 *      Play Store bundle;
 *   4. writes app/static/assetlinks.json from the key's SHA-256 fingerprint, which is what lets Chrome open
 *      the site full screen with no address bar. Deploy the site after any change of the signing key.
 *
 * The APK lands at android/app-release-signed.apk and is copied to android/pallia-<version>.apk.
 */
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync, copyFileSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ANDROID_DIR = path.dirname(fileURLToPath(import.meta.url));
const PROJECT_DIR = path.dirname(ANDROID_DIR);
const BUBBLEWRAP_HOME = path.join(homedir(), ".bubblewrap");
const JDK_PATH = path.join(BUBBLEWRAP_HOME, "jdk", "jdk-17.0.11+9");
const SDK_PATH = path.join(BUBBLEWRAP_HOME, "android_sdk");
const CONFIG_PATH = path.join(BUBBLEWRAP_HOME, "config.json");
const KEYSTORE = path.join(ANDROID_DIR, "keystore", "pallia.keystore");
const ASSET_LINKS = path.join(PROJECT_DIR, "app", "static", "assetlinks.json");

// The password of the signing key: .env keeps it, like every other secret of this project.
function fromEnvFile(key) {
  if (process.env[key]) return process.env[key];
  const file = path.join(PROJECT_DIR, ".env");
  if (!existsSync(file)) return "";
  const line = readFileSync(file, "utf-8").split(/\r?\n/).find(one => new RegExp(`^${key}\\s*=`).test(one));
  return line ? line.split("=").slice(1).join("=").trim().replace(/^["']|["']$/g, "") : "";
}

// Windows: Bubblewrap adds the JDK to a copy of the environment under the name "Path". Started from Git Bash
// the copy carries "PATH" instead, both spellings then go to the child process and keytool is not found. One
// spelling only (process.env itself is case-insensitive here, so the delete removes whichever is there).
if (process.platform === "win32") {
  const value = process.env.Path ?? process.env.PATH;
  delete process.env.PATH;
  process.env.Path = value;
}

const password = fromEnvFile("ANDROID_KEYSTORE_PASSWORD");
if (password.length < 6) {
  console.error("Set ANDROID_KEYSTORE_PASSWORD in .env (6 characters or more) before building.");
  process.exit(1);
}
for (const [name, where] of [["JDK 17", JDK_PATH], ["The Android SDK", SDK_PATH]]) {
  if (!existsSync(where)) {
    console.error(`${name} is not at ${where}. See android/README.md for the downloads.`);
    process.exit(1);
  }
}

// Bubblewrap expects the Android tools at <sdk>/bin or <sdk>/tools/bin, the layout of the 2020 command line
// tools. Today's unpack to <sdk>/cmdline-tools/latest/bin, so point the name it looks for at the real one.
const SDK_BIN = path.join(SDK_PATH, "bin");
const SDK_TOOLS_BIN = path.join(SDK_PATH, "cmdline-tools", "latest", "bin");
if (!existsSync(SDK_BIN) && existsSync(SDK_TOOLS_BIN)) {
  if (process.platform === "win32") execFileSync("cmd", ["/c", "mklink", "/J", SDK_BIN, SDK_TOOLS_BIN]);
  else execFileSync("ln", ["-s", SDK_TOOLS_BIN, SDK_BIN]);
  console.log("Linked", SDK_BIN, "->", SDK_TOOLS_BIN);
}

// Bubblewrap is installed globally; its modules are loaded from there by their full path.
const globalRoot = execFileSync("npm", ["root", "-g"], { shell: true }).toString().trim();
const CLI_DIR = path.join(globalRoot, "@bubblewrap", "cli");
const CORE_DIR = existsSync(path.join(CLI_DIR, "node_modules", "@bubblewrap", "core"))
  ? path.join(CLI_DIR, "node_modules", "@bubblewrap", "core") : path.join(globalRoot, "@bubblewrap", "core");
const load = (dir, file) => import(pathToFileURL(path.join(dir, file)).href);
const core = await load(CORE_DIR, "dist/index.js");
const { build } = await load(CLI_DIR, "dist/lib/cmds/build.js");
const { updateProject } = await load(CLI_DIR, "dist/lib/cmds/shared.js");

// Bubblewrap asks its questions through a Prompt; this one answers them from the files and the environment.
const colours = new RegExp(String.fromCharCode(27) + "\\[[0-9;]*m", "g");
const prompt = {
  async printMessage(message) { console.log(String(message).replace(colours, "")); },
  async promptConfirm(message) { console.log(`${message} -> yes`); return true; },
  async promptInput(message, defaultValue) { return defaultValue; },
  async promptChoice(message, choices, defaultValue) { return defaultValue ?? choices[0]; },
  async promptPassword() { return password; },
  async downloadFile(url, filename) { await core.fetchUtils.downloadFile(url, filename); },
};

// 1. Bubblewrap's own config: where the JDK and the Android SDK are.
mkdirSync(BUBBLEWRAP_HOME, { recursive: true });
const config = new core.Config(JDK_PATH, SDK_PATH);
await config.saveConfig(CONFIG_PATH);

const log = new core.ConsoleLog("apk");
const jdkHelper = new core.JdkHelper(process, config);
const keyTool = new core.KeyTool(jdkHelper, log);
const manifest = JSON.parse(readFileSync(path.join(ANDROID_DIR, "twa-manifest.json"), "utf-8"));
const keyOptions = { path: KEYSTORE, alias: manifest.signingKey.alias, keypassword: password, password };

// 2. The signing key, made once. Another key means every phone must uninstall and install again, so it is
//    made only when it is not there; android/README.md says to back it up.
if (!existsSync(KEYSTORE)) {
  mkdirSync(path.dirname(KEYSTORE), { recursive: true });
  console.log("Making the signing key (once):", KEYSTORE);
  await keyTool.createSigningKey({
    ...keyOptions,
    fullName: "Pallia Trans Logistics Private Limited",
    organizationalUnit: "EEE-Taxi",
    organization: "Pallia Trans Logistics Private Limited",
    country: "IN",
  }, false);
}

// 3. The Android project and the signed APK and bundle. Bubblewrap works in the directory it runs in.
process.chdir(ANDROID_DIR);
// The project is generated here, not inside build(), for two reasons: build() would raise the version by
// itself and write it back (the version belongs in twa-manifest.json, where a person sets it), and the
// Android manifest needs the location permission added below before Gradle reads it. build() then finds the
// checksum of an unchanged twa-manifest.json and compiles what is here.
// A Gradle daemon left running by the last build keeps the old build folder open, and generating the project
// again then fails to delete it (EBUSY on Windows). Ask it to stop first; there may be none, which is fine.
const gradlew = path.join(ANDROID_DIR, process.platform === "win32" ? "gradlew.bat" : "gradlew");
if (existsSync(gradlew)) {
  try { execFileSync(gradlew, ["--stop"], { cwd: ANDROID_DIR, stdio: "ignore" }); } catch { /* none running */ }
}

const manifestFile = path.join(ANDROID_DIR, "twa-manifest.json");
if (!await updateProject(true, null, prompt, ANDROID_DIR, manifestFile)) {
  console.error("The Android project could not be generated.");
  process.exit(1);
}

// What the app itself asks Android for. Nearly everything a page does (the camera, files, the microphone)
// goes through Chrome and uses Chrome's own permissions, so it needs nothing here; what is delegated to the
// app does. These are declared once, so that pages built later (attendance, trips, tracking while the app is
// open) need no new APK.
//
// Deliberately NOT here:
//   * the camera, which works all the same: "Take photo" opens Chrome's file-and-camera picker, and Chrome,
//     which renders the page, starts the camera under its own permission. This app never opens the camera,
//     so declaring it would change nothing and only show a Camera line that is never used.
//   * background location ("all the time"). A Trusted Web Activity is the website, and a website does not
//     run once the app is closed. Tracking a driver with the app shut needs a different, native app.
const ANDROID_MANIFEST = path.join(ANDROID_DIR, "app", "src", "main", "AndroidManifest.xml");
const PERMISSIONS = [
  "android.permission.INTERNET",                 // everything the app shows comes from the site
  "android.permission.ACCESS_NETWORK_STATE",     // so the app can tell it is offline
  "android.permission.ACCESS_FINE_LOCATION",     // the driver's location, and tracking while the app is open
  "android.permission.ACCESS_COARSE_LOCATION",
  "android.permission.POST_NOTIFICATIONS",       // Android 13 and up, for the notifications of a debit or a trip
  "android.permission.VIBRATE",                  // a notification's buzz
  "android.permission.WAKE_LOCK",
];
let androidManifest = readFileSync(ANDROID_MANIFEST, "utf-8");
const missing = PERMISSIONS.filter(name => !androidManifest.includes(name));
if (missing.length) {
  const lines = missing.map(name => `    <uses-permission android:name="${name}" />`).join("\n");
  androidManifest = androidManifest.replace(/(<manifest[^>]*>)/, `$1\n\n${lines}`);
  writeFileSync(ANDROID_MANIFEST, androidManifest);
  console.log("Added to the Android manifest:", missing.join(", "));
}

// Gradle is started as a bare "gradlew.bat", which Windows looks for on the path and not in the working
// directory, so this directory goes on the path.
process.env.Path = `${ANDROID_DIR}${path.delimiter}${process.env.Path ?? ""}`;
process.env.BUBBLEWRAP_KEYSTORE_PASSWORD = password;
process.env.BUBBLEWRAP_KEY_PASSWORD = password;
// Bubblewrap is asked to compile but not to sign: on Windows it signs by running apksigner's jar with a 1 MB
// JVM stack (-Xss1m), and JDK 17 dies in jimage.dll on that. The signing is done below instead, by the same
// tools without that flag.
const built = await build(config, { skipPwaValidation: true, skipSigning: true }, log, prompt);
if (!built) {
  console.error("The build did not finish.");
  process.exit(1);
}

// The passwords go to the tools through the environment, never on a command line another user could read.
const signingEnv = { ...process.env, JAVA_HOME: JDK_PATH, ANDROID_SIGNING_PASSWORD: password };
const javaBin = path.join(JDK_PATH, "bin");
const run = (file, args) => execFileSync(file, args, { env: signingEnv, cwd: ANDROID_DIR, stdio: "inherit" });

const APK_IN = path.join(ANDROID_DIR, "app-release-unsigned-aligned.apk");
const APK_OUT = path.join(ANDROID_DIR, "app-release-signed.apk");
const AAB_IN = path.join(ANDROID_DIR, "app", "build", "outputs", "bundle", "release", "app-release.aab");
const AAB_OUT = path.join(ANDROID_DIR, "app-release-bundle.aab");
console.log("Signing the APK");
run(path.join(javaBin, "java.exe"), ["-Xmx1024M", "-jar",
  path.join(SDK_PATH, "build-tools", "36.1.0", "lib", "apksigner.jar"), "sign",
  "--ks", KEYSTORE, "--ks-key-alias", keyOptions.alias,
  "--ks-pass", "env:ANDROID_SIGNING_PASSWORD", "--key-pass", "env:ANDROID_SIGNING_PASSWORD",
  "--out", APK_OUT, APK_IN]);
run(path.join(javaBin, "java.exe"), ["-jar", path.join(SDK_PATH, "build-tools", "36.1.0", "lib", "apksigner.jar"),
  "verify", "--print-certs", APK_OUT]);
if (existsSync(AAB_IN)) {
  console.log("Signing the Play Store bundle");
  run(path.join(javaBin, "jarsigner.exe"), ["-verbose:0", "-sigalg", "SHA256withRSA", "-digestalg", "SHA-256",
    "-keystore", KEYSTORE, "-storepass:env", "ANDROID_SIGNING_PASSWORD", "-keypass:env", "ANDROID_SIGNING_PASSWORD",
    "-signedjar", AAB_OUT, AAB_IN, keyOptions.alias]);
}

// 4. The fingerprint of the key goes on the site, or Chrome shows its address bar inside the app.
const info = await keyTool.keyInfo(keyOptions);
const fingerprint = info.fingerprints.get("SHA256");
if (!fingerprint) {
  console.error("The key's SHA-256 fingerprint could not be read.");
  process.exit(1);
}
writeFileSync(ASSET_LINKS, JSON.stringify([{
  relation: ["delegate_permission/common.handle_all_urls"],
  target: { namespace: "android_app", package_name: manifest.packageId, sha256_cert_fingerprints: [fingerprint] },
}], null, 2) + "\n");

const named = path.join(ANDROID_DIR, `pallia-${manifest.appVersion}.apk`);
copyFileSync(path.join(ANDROID_DIR, "app-release-signed.apk"), named);
console.log("\nAPK:", named);
console.log("Bundle (Play Store):", path.join(ANDROID_DIR, "app-release-bundle.aab"));
console.log("Fingerprint:", fingerprint);
console.log("Wrote", ASSET_LINKS, "- deploy the site so Chrome can read it.");
