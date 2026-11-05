# Track your phone anywhere (like Life360, but private)

Edwin can show where your phone is anywhere in the world: on a live map on the HUD, by voice ("Edwin, where's my phone?", "Where was I yesterday afternoon?"), and with alerts when you arrive at or leave places like Work or the Gym.

It uses **OwnTracks**, a free open-source app for iPhone and Android. Your phone sends its location **straight to Edwin**: no account, no company in the middle, no ads, no selling your data. The history stays in Edwin's database for as long as you choose (30 days by default).

**Cost:** free. **Battery:** in the recommended *Significant changes* mode, usually 1–3% a day.

---

## 1. Give Edwin an https address (once)

To get updates when you're away from home, your phone needs to reach Edwin over the internet. The free, easy way is **Tailscale Funnel**. It gives Edwin a private https address without opening ports on your router.

### On a Windows desktop

1. Install **Tailscale** from tailscale.com/download and sign in (free).
2. Open **PowerShell** and run:
   ```
   tailscale funnel --bg 8750
   ```
   The first time, it prints a link to turn on Funnel (and HTTPS) for your account. Open it, click **Enable**, then run the command again.
3. It prints your address, like `https://desktop-sam.tail1234.ts.net`. Open that address on your phone with Wi-Fi **off**. You should see Edwin's sign-in page.
4. In Edwin: **Settings → General → Public URL** → paste the address → **Save**. The phone cards now show links that start with that address.
5. Keep the PC awake: Windows **Settings → System → Power → Screen and sleep → When plugged in, put my device to sleep after: Never** (the screen can still turn off).

Edwin also checks Funnel every 5 minutes and switches it back on if it has dropped (Settings → General → Server shows the status), and warns you on your phone if he can't — for example if Tailscale signed out. To turn it off: `tailscale funnel --bg off` (older versions: `tailscale funnel reset`).

### Keep Tailscale itself running (Windows)

Edwin checks every 5 minutes: if Tailscale isn't running he starts it, reconnects it and turns Funnel back on. Two Tailscale settings make that reliable:

1. Click the Tailscale icon in the tray → **Preferences** (or Settings) → turn on **Run unattended** and **Launch Tailscale at startup**. Without *Run unattended*, Windows disconnects Tailscale when you sign out or before you log in after a restart.
2. Starting the Tailscale *service* needs administrator rights. It's set to start automatically by default; to double-check, press Win+R → `services.msc` → **Tailscale** → Startup type **Automatic**. If Edwin can't start it, he alerts you with what to do.

### On the Ubuntu server

The same thing: `sudo tailscale funnel --bg 8750`, then put the printed address in Public URL. A server that's always on is the most reliable home for tracking.

### Or Cloudflare Tunnel

If you have a domain on Cloudflare: Zero Trust → Networks → Tunnels → create a tunnel → public hostname `edwin.yourdomain.com` → service `http://localhost:8750`.

**Is this safe?** Only the private phone links (and the phone-call webhooks) work without your access token. Everything else asks for the token, including from the internet through the tunnel. If Edwin is off when you're out, OwnTracks keeps the points and sends them when he's back, so nothing is lost.

> No Funnel? Install **Tailscale** on the phone too and use the PC's Tailscale address (`http://desktop-sam:8750`, with Edwin's host set to 0.0.0.0). It works anywhere, but the Tailscale VPN has to stay on on the phone.

## 2. Register the phone

**Settings → Presence → Add a phone** (skip if it's already there). Open its card and copy the **private location link**. It looks like `https://…/api/presence/AbC123…`. Anyone with it can report a location for this phone, so keep it private.

## 3a. iPhone

1. Install **OwnTracks** from the App Store.
2. Open it → tap **(i)** at the top left → **Settings**:
   - **Mode:** HTTP
   - **URL:** paste the private link
   - leave **UserID / Password** empty (the link is the key)
   - **DeviceID:** e.g. `iphone`; **TrackerID:** two letters, e.g. `SL`
3. iPhone **Settings → OwnTracks → Location: Always**, and keep **Precise Location** on. Leave **Background App Refresh** on.
4. On the OwnTracks map, tap the mode button (top right) and choose **Significant changes**. It updates about every 500 m or every few minutes while you move, and costs very little battery. **Move** mode tracks second by second but uses much more battery, so save it for trips.
5. Tap **publish** (the ↑ arrow). Within a few seconds the phone's card in Edwin shows the place and the HUD map appears.

## 3b. Android

1. Install **OwnTracks** from the Play Store.
2. Open it → **☰ → Preferences → Connection**:
   - **Mode:** HTTP
   - **Host:** paste the private link
   - **Identification:** leave username and password empty; set Device ID and Tracker ID
3. Allow location **All the time** and **Precise**.
4. Android **Settings → Apps → OwnTracks → Battery → Unrestricted** (on Samsung, also take it out of *Sleeping apps*). Otherwise Android may stop it in the background.
5. On the map, choose **Significant** monitoring mode.
6. Tap **publish** (↑).

## More frequent updates

Each phone's card → **How often it updates**:

| Level | Roughly | Battery |
|---|---|---|
| Battery saver | every 500 m or few minutes while moving | 1–3% a day |
| Balanced | every 100 m or 2 minutes | about 5–10% a day |
| Live | every 25 m or 30 seconds | heavy: use while driving or charging |

Choose **until I change it** or a time limit ("Live for 1 hour" for a drive, then back). You can also say "Edwin, track my phone live for the next hour".

Edwin sends the setting to OwnTracks in his reply the next time the phone checks in. Allow that once in the app: **cmd** and **Remote configuration** (iPhone: OwnTracks → (i) → Settings, Expert mode; Android: Preferences → Advanced). If you'd rather not, set it by hand. iPhone: Move mode, and optionally *locatorInterval* / *locatorDisplacement* in the iPhone Settings app → OwnTracks. Android: Move mode, or a lower Locator interval.

When you ask "Where's my phone?" and the last fix is more than 10 minutes old, Edwin also asks the phone for a fresh one. It arrives the next time the phone checks in, because a phone can't be woken from outside. **Ask for a fresh location** on the card does the same.

## 4. Places

Named places give you arrive/leave alerts and nicer answers ("at Work" instead of a street address). Add them in **Settings → Presence → Named places**, one per line:

```
Work = 400 Fayetteville St, Raleigh NC, 150
Gym = 35.8231, -78.7012, 100
Mom's = 12 Oak Lane, Durham NC
```

The format is name = address, or name = latitude, longitude. The radius is in metres (150 if left out; add `ft` for feet). **Home** is your home point from Settings → General and is handled by the presence zones (welcome home and so on).

Or just say: **"Edwin, save this spot as the gym."** He uses the phone's current location.

## 5. Use it

- **"Where's my phone?" / "Where's Sam?"** Place or street and city, how long ago, accuracy, distance from home, speed if moving, battery, and a map link.
- **"Where was I yesterday?" / "What places did I go on Saturday?"** Stops of 10 minutes or more with times, plus distance travelled.
- **HUD → Locations panel:** a live map with every tracked phone, your places, and the last 24 hours' route. Click a person to see their trail.
- **Live feed:** "Sam arrived at Work", "Sam left the Gym". Turn off pop-ups with *Notify me when someone arrives at or leaves a place*.
- **Battery:** low batteries show on the map and in "where's my phone?".

## Privacy & family

- **Only track phones whose owners agreed to it.** Each family member installs OwnTracks themselves, on their own phone, with their own private link from their own device card. They can see the tracking icon and stop it any time. Edwin is built for people who've agreed to share; it isn't for following someone secretly. In many places that's illegal.
- Turn off **Keep a location history** to keep only the latest position. **Delete location history** wipes every saved point.
- Place names come from **OpenStreetMap** (about one lookup per new neighbourhood, cached). The coordinates go to OpenStreetMap's servers to get the address; nothing else does.
- The street map comes from OpenFreeMap (free, no account, built from OpenStreetMap data). It loads only on screens where you open Edwin.

## Troubleshooting

| Problem | Fix |
|---|---|
| Card says "No location received yet" | Tap publish (↑) in OwnTracks. Check the URL is exactly the private link and works in the phone's browser (you should see `{"ok":true,…}`). |
| Works at home, not away | The link starts with `http://192.168…`. Set an https **Public URL** (step 1). |
| Updates stop after a while (Android) | Battery → Unrestricted for OwnTracks, and remove it from Sleeping / Deep sleeping apps. |
| Updates are rare (iPhone) | Normal in Significant mode when you're not moving. Location must be **Always**, not *While Using*. |
| Address shows a street, not "Work" | Add the place, or make its radius bigger: indoors GPS can be 50–100 m off. |
