# The Android app (APK)

The app on a driver's phone is this website in an Android wrapper, a **Trusted Web Activity**: Chrome draws the
pages, so there is one app to keep up to date, not two. Everything the site gains, the app gains at the next
open. The wrapper itself only changes when the icon, the name or the address changes.

**It opens full screen, with no address bar, only while two things agree:** the app is signed with our key, and
the site serves that key's fingerprint at `/.well-known/assetlinks.json` (written by the build, served by
`app/main.py`). If they ever disagree, the app still works but shows Chrome's address bar at the top.

## Build it

```powershell
node android\build.mjs
```

It asks nothing. The APK lands at `android\pallia-<version>.apk`, with `app-release-bundle.aab` beside it for
the Play Store. The first build takes about ten minutes (Gradle and the Android libraries download once);
later builds take about a minute.

What it needs, once, on a new PC:

| What | Where it goes | How |
|------|---------------|-----|
| Bubblewrap | global npm | `npm install -g @bubblewrap/cli` |
| JDK 17 | `~/.bubblewrap/jdk/jdk-17.0.11+9` | [Temurin 17.0.11+9, Windows x64 zip](https://github.com/adoptium/temurin17-binaries/releases/tag/jdk-17.0.11%2B9), unzipped there |
| Android command line tools | `~/.bubblewrap/android_sdk/cmdline-tools/latest` | [commandlinetools-win](https://developer.android.com/studio#command-tools), unzipped so that `latest\bin\sdkmanager.bat` exists |
| Android platform and build tools | `~/.bubblewrap/android_sdk` | `sdkmanager --sdk_root=<that folder> platform-tools "platforms;android-36" "build-tools;36.1.0"` |

`ANDROID_KEYSTORE_PASSWORD` in `.env` is the password of the signing key.

## Permissions

Almost nothing a page does needs a permission here. Chrome draws the pages, so the camera, the file picker,
the microphone and the rest use **Chrome's own** permissions, granted once on that phone and shared by every
site. Only what Android hands to the app itself is declared in the APK, and `build.mjs` declares it:

| Declared | For |
|----------|-----|
| `INTERNET`, `ACCESS_NETWORK_STATE` | the app is the site; it needs the network and needs to know when there is none |
| `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION` | the driver's location on his home, and any later tracking **while the app is open**. The location delegation library shows Android's own prompt the first time |
| `POST_NOTIFICATIONS`, `VIBRATE`, `WAKE_LOCK` | notifications of a debit, a trip or a salary slip, once the site starts sending them |

**Not declared, on purpose:**

- **The camera.** The camera works: a page's "Take photo" opens Chrome's file-and-camera picker, and because
  Chrome renders the page it is Chrome that starts the camera, under the permission the phone already gave
  Chrome. Declaring the camera here would change nothing, since this app never opens the camera itself; it
  would only put a Camera line in the app's permissions that is never used. The same holds for a live camera
  or the microphone in a page later: Chrome asks, Chrome's permission answers.
- **Background location** ("Allow all the time"). This app is the website, and a website stops when the app is
  closed. Following a driver with the app shut needs a different, native app, not a new permission here.

So pages built later (attendance, trip creation, tracking while the app is open) need **no new APK**. A new one
is needed only when the app's name, icon, colours, start address or package change, or when a new Android
capability is delegated to the app.

## The signing key

`android/keystore/pallia.keystore`, made by the first build, **git-ignored and on this PC only**.

**Back it up** (and the password in `.env`) somewhere safe. Android ties an installed app to the key that
signed it: with the same key a new APK installs straight over the old one, keeping the driver signed in. With a
different key every phone must uninstall the app first, and the fingerprint on the site has to change too.

## Change the app

1. Edit `android/twa-manifest.json`. Raise `appVersionCode` by one and set a new `appVersion` for every build
   you hand out, or phones will refuse the update.
2. `node android\build.mjs`.
3. Send the new `android\pallia-<version>.apk` to the drivers. They install it over the old one.

A change of the site's name, icon, colours or start page belongs in `app/static/manifest.webmanifest` **and**
here: the website reads one, the wrapper the other.

## Give it to a driver

Send the APK on WhatsApp. On the phone: open the file, allow "Install unknown apps" for WhatsApp when Android
asks, then Install. The driver signs in with the e-mail and password from the Users page.

The phone will warn that the app is not from the Play Store. That is expected for an app handed out this way.

**Do not send the `base.apk` that a shortcut or an app-extractor app produces.** It is a piece of an installed
app, signed for that one phone, and the other phone answers "There was a problem while parsing the package".
