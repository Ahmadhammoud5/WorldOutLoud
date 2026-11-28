# Using WorldOutLoud on a phone (laptop does the AI)

The phone opens the web app in Safari or Chrome and uses **its own camera and
microphone**. Frames and spoken questions go over your Wi-Fi to the laptop, which
runs FastAPI, PostgreSQL, Ollama/Qwen, Whisper, YOLO, OCR and face privacy, and
sends answers and warnings back. Nothing goes to the internet: there is no tunnel,
relay or cloud service.

Phone access is **off by default**. It is only enabled when you start with `-Lan`.

## One-time setup on the Windows laptop

1. **Certificate authority.** The project already uses mkcert for `localhost`. Check it
   is installed and trusted on the laptop:

   ```powershell
   mkcert -CAROOT        # prints a folder containing rootCA.pem
   ```

   If `mkcert` is missing: `winget install FiloSottile.mkcert`, then `mkcert -install`.
   The launcher issues `data/tls/lan-cert.pem` for `localhost` **and the laptop's
   current Wi-Fi address** by itself, and reissues it when the address changes.
   `data/` is git-ignored. Never copy or commit `rootCA-key.pem`.

2. **Windows Firewall (Administrator PowerShell, once):**

   ```powershell
   cd C:\Users\user\Desktop\MultimediaAI
   powershell -ExecutionPolicy Bypass -File .\tools\lan-firewall.ps1
   ```

   This adds one inbound rule: TCP 8443, **Private** profile only, remote addresses
   limited to the local subnet. Remove it later with `.\tools\lan-firewall.ps1 -Remove`.

3. **Network profile.** Your home Wi-Fi must be *Private* (Settings › Network &
   internet › Wi-Fi › your network › Private network). Do not use phone access on
   public Wi-Fi. The launcher warns if the network is Public.

## Every time

```powershell
cd C:\Users\user\Desktop\MultimediaAI
.\start-worldoutloud.ps1 -Lan
```

The terminal prints, for example:

```
Phone on the same Wi-Fi: https://192.168.10.243:8443/dashboard/
Phone pairing code: 482913 (single use, valid 15 minutes; Settings > Use your phone on the laptop shows a new one)
```

The address is detected automatically. If the laptop has several networks, choose
one with `.\start-worldoutloud.ps1 -Lan -LanIp 192.168.x.x`. The laptop browser
still opens on `https://localhost:8443/dashboard/` as before. **Settings › Use your
phone** on the laptop shows the same phone address and a fresh pairing code at any
time.

## On the phone

1. Connect the phone to the **same Wi-Fi** as the laptop.
2. **First time only: trust the laptop certificate.**
   - **iPhone (Safari):** open `https://<laptop-ip>:8443/local/ca.crt`. Safari warns
     that the connection is not private the first time; choose *Show Details › visit
     this website*, then *Allow* the profile download. Then:
     Settings › General › VPN & Device Management › *mkcert …* › **Install**.
     Then Settings › General › About › **Certificate Trust Settings** › turn on full
     trust for the mkcert certificate. Instead of the download, you can AirDrop
     `rootCA.pem` from the `mkcert -CAROOT` folder.
   - **Android (Chrome):** download the same `ca.crt`, then Settings › Security ›
     More security settings › Encryption & credentials › Install a certificate ›
     **CA certificate** (menu names vary by manufacturer).
   - Afterwards, the address must open **without** a warning. A page opened by
     clicking through a certificate warning is not a trusted secure page, and the
     camera will not work; the app then says so on screen.
3. Open the address printed by the laptop, e.g. `https://192.168.10.243:8443/dashboard/`.
4. Enter the six-digit pairing code. (Or open
   `https://<laptop-ip>:8443/dashboard/#pair=482913` once; the code is removed from
   the address immediately.) The phone stays paired until the laptop app restarts.
5. Tick the agreement box, press **Start Camera**, and allow camera and microphone.
   iPhone also asks to use **Motion & Orientation**: allow it. Only the camera's tilt
   (degrees) and whether the phone is moving are sent. They let the laptop tell a wall
   straight ahead from a white ceiling or the floor. If you refuse, everything else works,
   but plain walls are warned about only when an approach was also seen in the image.
   The rear camera is used when the phone has one. You hear *"I'm listening"*.
6. The app keeps the screen on while Live runs (Safari 16.4 or later). Locking the phone or
   switching apps stops Live and **deletes the session and everything it remembered**,
   including text read earlier. If the app shows "Keep the screen on…", set Settings ›
   Display & Brightness › Auto-Lock to Never while testing.
7. Hold the phone with the back camera facing where you walk. The camera direction is
   **Automatic** by default: Safari/Chrome report the back camera as "environment", which
   enables named warnings ("a chair ahead", "a wall ahead"). Settings › Obstacle warnings
   lets you choose "Where I walk" or "Not sure" instead.
8. If the phone gets warm, turn on **Settings › Display › Low Power Mode**. It turns off
   the smooth on-phone preview (the laptop's face-protected frames are shown instead) and
   captures at 960×540 and 24 frames/s. Obstacles are checked just as often, and
   questions, text memory and face privacy keep working. Small or distant text may be read
   less well. Measured browser main-thread load in the walking replay (phone emulation):
   about 57% normally, 22.5% in Low Power Mode (docs/LIVE_STABILITY.md (archived: `git show 684e6cb:docs/LIVE_STABILITY.md`)). Phone
   temperature itself cannot be measured from Safari.
9. Settings › Developer tools › Frames shows what happens to the samples:
   - analysed, split into clear, motion-blurred, blurred, plain surface, overexposed (all
     still checked for obstacles) and dark;
   - not saved to memory by design;
   - lost: laptop busy, network (including timeouts) or analysis failed;
   - late: answered more than 3 s after capture;
   - preview frames held.

   "Camera preview" shows how many frames per second appear as a privacy mosaic while the
   camera moves faster than the laptop's face check. "Screen awake / tilt sensor" shows
   whether the screen lock and the tilt reading work. Please note these numbers when you
   test.

Remove the trusted certificate from the phone when the project is over
(iPhone: Settings › General › VPN & Device Management; Android: Trusted credentials › User).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Phone cannot open the page (times out) | Same Wi-Fi? Some routers isolate clients (guest network, "AP isolation"). Firewall rule added? Network set to Private? Run `.\tools\lan-firewall.ps1 -ShowBlocks`: a *Block* rule for python.exe (from a dismissed Windows prompt) overrides allow rules. |
| "Not private / certificate" warning | Certificate not installed or full trust not enabled (step 2). If the laptop's IP changed, restart with `-Lan`; the certificate is reissued for the new address, and the CA stays the same. |
| "This page is not a secure (trusted HTTPS) page" in the app | Same as above: the browser treats the page as untrusted, so camera and microphone are blocked. |
| "Pairing code is wrong or expired" | Codes are single use and last 15 minutes. Laptop: Settings › Use your phone › Show phone address and pairing code. After five wrong codes, wait 30 seconds and use the new code. |
| "This address is not enabled for phone access" | You opened a different address than the one printed (for example another adapter's IP). Use the printed address, or `-LanIp`. |
| Camera or microphone refused | iPhone: Settings › Safari › Camera / Microphone › Ask or Allow. Android: lock icon in the address bar › Permissions. Then press Start Camera again. |
| Listening stops after an answer, or only "record and send" works | Changed 2026-11-28 (web page; not yet verified on a physical phone): failed or unanswered questions no longer switch hands-free listening off. If the browser ends, mutes or suspends the microphone (a call, Siri, another app, the screen locking), the page reopens it by itself up to 3 times a minute. After that it says so (on screen and spoken) and asks you to press **Retry microphone**. Turning the microphone off yourself (the **Microphone on/off** switch) is respected: the page never reopens a microphone you turned off. If it keeps happening, check that no other app or tab is using the microphone. |
| "Connection lost" while walking | Uploads retry every 2 s for about 20 s, and you hear "I've lost the connection to the laptop". After that Live stops honestly; press Start Camera when back in Wi-Fi range. |
| No sound on iPhone | Changed 2026-11-27 (not yet heard on the iPhone): voice clips (Kokoro/Piper) play through the Web Audio context that the Start Camera and Test sound taps unlock, then the shared audio element (accepted only if it actually plays), then the phone's own voice in the same language. Diagnostics shows which one played ("Web Audio", "audio element" or "device voice (fallback)"). If Safari still blocks sound, Live shows "The browser blocked the voice" with a **Turn sound on** button. Otherwise check volume, Bluetooth output and the ringer switch. |

## Security model (unchanged parts in bold)

- Off unless `-Lan`. With `-Lan` the server listens on all IPv4 interfaces, but the
  app accepts LAN requests only on the exact `https://<laptop-ip>:8443` origin and only
  from private (RFC 1918) addresses, and the firewall rule limits it to the Private profile and subnet.
- **The launcher's loopback capability never works from the network.** A phone needs
  the single-use code shown only on the laptop. Pairing gives the **same HttpOnly
  cookie grant, CSRF check and per-grant session isolation** as the laptop browser.
- **Authentication is never disabled; the operator key never leaves the laptop.**
- Only the CA's public certificate is offered for download, and the CA key is never read.
- **Face redaction is unchanged and fails closed**: the phone shows only the
  privacy-protected preview.

## What has and has not been verified

Verified on the development laptop (November 23, 2026): backend unit tests for LAN
pairing, lockout, origin/peer checks and the CA route; mkcert issuance for the detected
Wi-Fi address; and headless-Chrome mobile emulation (360–1440 px) with Chrome's fake
camera and microphone against fixture responses. **Not yet verified:** a physical
iPhone (Safari) or Android phone over real Wi-Fi, VoiceOver/TalkBack behaviour, iOS
audio routing while the microphone is open, and router client isolation. Check these
yourself before a demo.
