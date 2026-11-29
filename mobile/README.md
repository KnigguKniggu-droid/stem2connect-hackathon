# STEM2Connect Mobile

`Stem2ConnectMobile.aia` is the editable MIT App Inventor source project. It opens the responsive research workbench in a native WebViewer. The native controls manage the web address, and the web workbench provides the research features.

## Import and connect

1. Open MIT App Inventor. From **Projects**, choose **Import project (.aia) from my computer** and select `Stem2ConnectMobile.aia`.
2. In **Designer**, open **Screen1** and verify the Address text box, Open, Home, and Open in browser buttons, Status label, Workbench WebViewer, Preferences TinyDB, and BrowserLauncher ActivityStarter. In **Blocks**, verify the button events, URL checks, and WebViewer events are present.
3. Install **MIT App Inventor** on an iPhone with iOS 15 or later, or **MIT AI2 Companion** on Android. Then choose **Connect → App Inventor Companion** in the designer and scan the code from the phone app.
4. Enter your workbench URL and tap **Open**. The first launch starts with an empty field. Open saves the accepted address on the device. **Home** restores and reloads it. Later launches open the last accepted address.

[MIT App Inventor](https://ai2.appinventor.mit.edu/) · [iPhone App Store](https://apps.apple.com/us/app/mit-app-inventor/id1422709355) · [Importing an editable AIA](https://appinventor.mit.edu/explore/ai2/share) · [MIT Companion connection guide](https://appinventor.mit.edu/explore/ai2/setup-device-wifi)

## Choose an address

Use the direct HTTPS address of your workbench. If the website opens on the Story page, enter the address ending in `/workbench`. In the stable workbench preview, enter its root address. The mobile source has no built-in deployment URL.

For a local device test, connect the phone and computer to the same network. Start the backend according to the repository setup. Use a production build in a checkout with no running frontend development server. Replace the example IP with the computer's private IPv4 address.

```sh
npm --prefix frontend run build
npm --prefix frontend run start -- --hostname 192.168.1.20 --port 3100
```

On the phone, first open the workbench address in Safari or the device's browser. Then use the same address in Companion. For example, enter `http://192.168.1.20:3100/workbench` for the Story build. On a physical phone, `localhost` and `127.0.0.1` point to the phone. If the WebViewer or network blocks plain HTTP, use a trusted HTTPS workbench address.

The native URL check accepts lowercase `https://` with a dotted hostname, or `http://` with a literal private IPv4 address in 10/8, 172.16/12, or 192.168/16. A port and path are allowed. The check rejects user info, query strings, fragments, whitespace within the URL, and other schemes such as `file:` and `javascript:`. Open rejects invalid input before storage or navigation. Certificate checks stay enabled. Use a workbench address you trust. [MIT WebViewer reference](https://code2.appinventor.mit.edu/reference/components/userinterface.html#WebViewer) · [MIT TinyDB reference](https://code2.appinventor.mit.edu/reference/components/storage.html#TinyDB)

## Open in browser

If the embedded WebViewer cannot open a source link or download a Python starter, use the phone's browser. On Android, tap **Open in browser** to open the saved address with an available link handler. On iPhone, tap **Browser address**, then touch and hold the address to copy it. Paste it into Safari. Open the same finding or starter in that browser session. To save a different address, tap **Open** before using the browser button.

The button rechecks the saved address on both platforms. Android sends the address with an `ACTION_VIEW` intent and can show an app chooser. The iPhone flow restores the saved address for manual copy. Use trusted HTTPS for automatic web clipboard access where supported. If a copy action cannot write to the clipboard, the workbench displays the full citation or Python script in a selectable text field. [MIT ActivityStarter reference](https://code2.appinventor.mit.edu/reference/components/connectivity.html#ActivityStarter) · [Android URL handling](https://developer.android.com/training/package-visibility/use-cases#open-urls)

## Rebuild

Run this command from the repository root with Python 3.

```sh
python mobile/build_aia.py
```

The script recreates the archive with the Designer form, native Blocks, and App Inventor project metadata. It uses the Python standard library. If you edit the project in App Inventor, export your edited `.aia` from **Projects** to preserve those edits.

## Verification

Local checks passed for ZIP integrity, deterministic rebuild, MIT's `aiatools` strict parse, component and block references, and 37 allowed and rejected address cases. The block simulation covered the Android intent, the iPhone copy flow, Home and stored-address restoration, navigation rejection, and load errors. WebKit with an iPhone 13 browser profile opened a verified PDF excerpt, ran the synthetic baseline, and downloaded the starter on both web previews.

MIT's hosted Designer imported this exact archive and rendered Screen1 and all 461 blocks. On a physical iPhone, Kartikeya paired Companion, opened the tested Workbench build, and saw a source quote and PDF page link in a **Refutes** finding. Opening the external PDF, downloading the starter, and reconnecting remain unverified on the physical phone. Android packaging remains unverified.

For the physical phone check, open the workbench address in Companion. Tap **Low-bit inference**, open a finding in **Evidence matrix**, and confirm **Source excerpts** displays a quote. Replace the address with `javascript:alert(1)` as plain text and tap **Open**. Check that the native status rejects it. Open the saved address in the device browser using the platform-specific steps above. Open a source link and download a Python starter there. Return to Companion, tap **Home**, and reconnect or relaunch to confirm the valid address returns. Record the phone platform and Companion version with the result. On iPhone, the WebViewer has platform-specific load and navigation callbacks. Use a trusted direct URL and check the page itself.
