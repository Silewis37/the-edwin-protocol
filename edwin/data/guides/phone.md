# Phone calls — setup

Edwin gets his own phone number. With it he can:

- **call businesses for you:** "Edwin, call Luigi's and book a table for three at seven tonight." He says he's an AI assistant, stays within what you asked, checks with you before agreeing to anything else, and reports back.
- **ring your phone:** reminders ("Ring my phone for reminders"), or "Call me in ten minutes". Answer and talk to him normally.
- **answer when you call him:** from your mobile you reach the full Edwin (calendar, email, apps, VPN…), with approvals asked and answered by voice. Anyone else who calls gets a polite message-taker, and you get the message.

**Cost:** about **$1.75 a month** with SignalWire (number $0.50/month + roughly 1¢ a minute), or about $3 with Twilio. Claude adds about $0.001 per reply on calls (they use the fast model).

---

## 1. Give Edwin a public https address

The phone company has to reach Edwin over the internet. Either way below is free and keeps the rest of Edwin private: everything except the phone webhooks still needs your access token.

**Tailscale Funnel** (easiest if you already use Tailscale), on the machine running Edwin:
```
tailscale funnel --bg 8750
```
It prints an address like `https://edwin-server.tail1234.ts.net`.

**Cloudflare Tunnel** (if you have a domain on Cloudflare): Zero Trust → Networks → Tunnels → create a tunnel → public hostname `edwin.yourdomain.com` → service `http://localhost:8750`.

Put the https address in Edwin → this card → **Public URL** → Save. Edwin must be running whenever calls happen, so use the machine that stays on (your Ubuntu server is ideal), with Whisper speech recognition installed.

## 2a. SignalWire (cheapest)

1. Sign up at **signalwire.com** and create a **Space**. Its address looks like `yourname.signalwire.com`. Add a few dollars of credit if asked.
2. **Phone Numbers → Buy a New Number**. Pick a local one, about $0.50/month.
3. **API** (left menu): copy the **Project ID**, then **Create Token** (allow Voice) and copy the token.
4. In Edwin, on this card:
   - **Provider:** `signalwire`
   - **SignalWire space URL:** `yourname.signalwire.com`
   - **Project ID**, **API token**
   - **Edwin's phone number:** the one you bought, as `+1…`
   - **Your mobile number:** yours
   - Save.
5. Back in SignalWire, open your number → **Voice and Fax settings**:
   - **Handle calls using:** *LaML Webhooks* (also called *cXML*)
   - **When a call comes in:** the **Incoming call address** shown under this card's settings (it ends in `/incoming`). Method **POST**.
   - Save.

## 2b. Twilio (alternative)

1. Sign up at **twilio.com**. A trial account can only call numbers you've verified and plays a trial notice; **Upgrade** to remove both.
2. **Phone Numbers → Buy a number** (local, about $1.15/month).
3. Copy the **Account SID** and **Auth Token** from the Console home page.
4. In Edwin: Provider `twilio`, the SID, the token, Edwin's number, your mobile. Save.
5. Twilio → your number → **Voice Configuration** → **A call comes in:** Webhook, the **Incoming call address** from this card, **HTTP POST**. Save.

## 3. Try it

- Press **Test call** below: Edwin rings your mobile. Say something; say "goodbye" to finish.
- Ring Edwin's number from your mobile: "Good evening, sir. What can I do for you?" Try "What's on tomorrow?" or "Remind me at 6 to call Mike."
- Ask on the HUD: *"Call the pizza place on Main Street and ask what time they close tonight."* Edwin looks up the number, shows you the number and his brief to approve, rings them, and the call card shows the live conversation.
- **Reminder calls:** switch on **Ring my phone for reminders**. If you don't answer, the reminder arrives the normal way.

## Family, partner and staff calling Edwin

Settings → **People & voices** → add the person → open **Access** under their name:

- **Preset:** Partner / spouse, Family, Business partner or Employee. Each ticks a sensible set of areas: everyday questions, reminders and lists, calendar, email, business and finances, where you are, home controls, messages, phone calls, computers and files, web tools. Change any of them.
- **Their phone numbers:** calls from these are recognised as them.
- **Their PIN:** proves it's them, even from a number Edwin doesn't know (they say it or key it in).
- **How a call proves it's them:** their number is enough · PIN · voice recognition · voice, or PIN if voice isn't sure. Voice uses the voiceprint trained in People & voices. Phone audio is thinner than a microphone's, so "voice, or PIN" is the safest voice option.
- **Your rules for Edwin about them**, in plain words: "Work topics only. Don't discuss pay." Edwin follows them strictly, and won't reveal anything from areas they can't use, even when asked indirectly.
- **Google accounts** (if you've connected several): e.g. an employee only uses the AP account.
- **Ring their phone for their reminders.**

Settings, people, plugins and updates are always yours only. You get a notification when someone else talks to Edwin by phone. You can also say "Edwin, make Mike a business partner and give him calendar access" (you approve the change).

Your own calls: **Your phone check** (above your own card) chooses PIN, number, voice, or voice or PIN.

## Safety, built in

- **Every outgoing call to a business needs your approval,** and the approval card shows the number and exactly what Edwin will say and ask.
- **He introduces himself as an AI assistant** and won't agree to payments, deposits, fees or changes outside your brief. He says he'll check with you, then reports back. "Yes, book the 8" sends him back to confirm.
- **He never guesses a number.** Emergency numbers, short codes and premium (900/976) numbers are blocked. International calls are off unless you allow them.
- **Limits:** a call limit per hour and a maximum call length.
- **Calling in:** only your number (and any you add) reaches the full Edwin. Set a **PIN** if you want protection against caller-ID spoofing; he asks for it when you call.
- **Transcripts** are shown live on the HUD but only the summary is kept, unless you turn on *Keep call transcripts*. Some states require everyone's consent to record calls, so check yours before keeping transcripts.
- **Don't use it for marketing or bulk calling.** US law (the TCPA) restricts AI-voice calls to people who haven't agreed to them. Edwin is built for one-off calls you ask for.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Set a Public URL starting with https://" | Step 1. The address must work from your phone's browser (it shows a login page). |
| Your phone rings but there's silence | The phone company can't open the audio stream: check the Public URL is https and reachable, and that `/api/phone/stream` isn't blocked by a proxy. Cloudflare and Tailscale both support it. |
| "Application error" and Twilio's log says **Unknown host …ts.net** | Tailscale Funnel was off (the ts.net name only exists while Funnel is on) or the computer was asleep/offline. Edwin checks every 5 minutes, starts Tailscale if it isn't running, and switches Funnel back on, and alerts you if he can't (signed out of Tailscale, Funnel not enabled). See Settings → General → Server. Keep the PC from sleeping. |
| Calling Edwin's number gives an error message | The number's incoming-call webhook isn't set to the address on this card (method POST), or Edwin isn't running. |
| Edwin doesn't hear you | Whisper must be installed on the Edwin machine (Settings → Voice shows it). |
| Long pauses before he answers | Normal is 1–2 seconds. Use the fast model (on by default). A GPU makes Whisper faster on the Edwin machine. |
| Twilio: "trial account" notice / can't call a business | Upgrade the Twilio account. |

## Text messages
1. Twilio console → **Phone Numbers → Active numbers →** Edwin's number → **Messaging configuration**.
2. "A message comes in": **Webhook**, paste the **Text message address** shown in Edwin's phone settings, method **HTTP POST**. Save.
3. Text Edwin from your mobile. If you set a phone PIN, put it in your first text (e.g. `1234 what's on today?`); your phone then stays verified for an hour.

**US numbers need A2P 10DLC registration** before carriers deliver Edwin's replies to US phones (Twilio → Messaging → Regulatory compliance → *Sole Proprietor*). Until it's approved, replies can fail with error 30034.

## Call screening, notes and other languages
- Forward unanswered calls from your own mobile to Edwin's number (carrier code, often `*61` or `*71`) and he screens them: a card shows the caller with **Pick up**, **Ask who**, **Take a message** and **Block**.
- After every call Edwin keeps **call notes** (summary + to-dos). Ask "what did the plumber say?".
- "Call the taquería **in Spanish**…": he speaks Spanish on the call and the HUD shows English. Needs a multilingual Whisper model (small or large-v3).
