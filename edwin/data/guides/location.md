# Track your phone anywhere (like Life360, but private)

Edwin can show where your phone is anywhere in the world: on a live map on the HUD, by voice ("Edwin, where's my phone?", "Where was I yesterday afternoon?"), and with alerts when you arrive at or leave places like Work or the Gym.

It uses **OwnTracks**, a free open-source app for iPhone and Android. Your phone sends its location **straight to Edwin**: no account, no company in the middle, no ads, no selling your data. The history stays in Edwin's database for as long as you choose (30 days by default).

**Cost:** free. **Battery:** in the recommended *Significant changes* mode, usually 1–3% a day.

---

## 1. Give Edwin an https address (once)

To get updates when you're away from home, your phone needs to reach Edwin over the internet. Use the same free option as phone calls:

- **Tailscale Funnel**, on the machine running Edwin: `tailscale funnel --bg 8750`. It prints an address like `https://edwin-server.tail1234.ts.net`.
- **Cloudflare Tunnel**, if you have a domain on Cloudflare: public hostname → `http://localhost:8750`.

Put it in **Settings → General → Public URL** → Save. Only the private location link is reachable without your access token; the rest of Edwin stays locked.

Use the machine that stays on (your Ubuntu server is ideal). If Edwin is off, OwnTracks keeps the points and sends them when he's back, so nothing is lost.

> No public address? Install **Tailscale** (not Funnel) on the phone and the Edwin machine and use the Tailscale address instead. It works anywhere, but the Tailscale VPN has to stay on on the phone.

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
- The map images come from CARTO's free basemap (built from OpenStreetMap data). They load only on screens where you open Edwin.

## Troubleshooting

| Problem | Fix |
|---|---|
| Card says "No location received yet" | Tap publish (↑) in OwnTracks. Check the URL is exactly the private link and works in the phone's browser (you should see `{"ok":true,…}`). |
| Works at home, not away | The link starts with `http://192.168…`. Set an https **Public URL** (step 1). |
| Updates stop after a while (Android) | Battery → Unrestricted for OwnTracks, and remove it from Sleeping / Deep sleeping apps. |
| Updates are rare (iPhone) | Normal in Significant mode when you're not moving. Location must be **Always**, not *While Using*. |
| Address shows a street, not "Work" | Add the place, or make its radius bigger: indoors GPS can be 50–100 m off. |
