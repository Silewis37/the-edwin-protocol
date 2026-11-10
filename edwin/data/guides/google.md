## Gmail, Google Calendar & Google Sheets — setup guide

**What it does:**
- **Gmail:** search, read and summarise mail; find important unread messages; draft replies to your Drafts folder; **send only after you approve**; archive, star, mark read (asks first); move to Trash (always asks).
- **Calendar:** today/this week, search events, find free time, create/move/rename events and invite people (asks first; deleting always asks).
- **Sheets:** read any range, list tabs, append rows (asks first) — great for business logs.

**Cost:** free. You create your own private Google Cloud app, so your data goes only between Google and your Edwin.

**Setup (10 minutes)**
1. Go to **console.cloud.google.com** and sign in with the Google account Edwin should use (personal Gmail or Google Workspace).
2. Project picker (top bar) → **New project** → name "Edwin" → **Create**, then make sure it's selected.
3. ☰ menu → **APIs & Services → Library** → search and **Enable** each: **Gmail API**, **Google Calendar API**, **Google Sheets API**.
4. ☰ → **Google Auth Platform** (in older consoles: *OAuth consent screen*) → **Get started**:
   - App name: Edwin; User support email: yours → Next
   - **Audience: External** (Workspace users may pick *Internal*, which skips the test-user and 7-day steps) → Next
   - Contact email: yours → agree → **Create**
   - **Audience → Test users → + Add users** → your Gmail address → Save
5. **Clients → + Create client** (older: *Credentials → Create credentials → OAuth client ID*):
   - Application type **Web application**, name "Edwin"
   - **Authorized redirect URIs → + Add URI** → `http://localhost:8750/api/oauth/google/callback`
   - If Edwin runs on a server, also add `https://YOUR-EDWIN-ADDRESS/api/oauth/google/callback` and set that address as **Public URL** in Edwin's Settings → General
   - **Create** → copy the **Client ID** and **Client secret**
6. Edwin → Settings → **Integrations** → *Gmail, Calendar & Sheets* → **Setup & settings** → paste both → **Save** → **Connect Google**.
7. Google warns **"Google hasn't verified this app"** — expected for your own private app. Click **Advanced → Go to Edwin (unsafe)** → tick all permissions → **Continue**. You'll see "Google connected".

**Several accounts (e.g. Main office, AP, Personal).** One Google Cloud app covers all of them:
1. On Google's consent screen (**Audience**), the user type must be **External**. Apps set to *Internal* only allow accounts from one Workspace company. While the app is in *Testing*, add **every** address you'll connect under **Test users**.
2. In Edwin → *Gmail, Calendar & Sheets*, type a **nickname** ("Main office") → **Connect Google** → pick that account in Google's chooser. Repeat with "AP", "Personal" and so on, via **Add another Google account**.
3. Choose the **Default** account. Sending, drafts and new events use it unless you name another one ("send it from AP", "put it on my personal calendar"). Searches ("anything new in my inbox?") and calendar views cover **all** accounts and label each result.
4. Rename or remove accounts on the same card, or by voice: "Call the AP account Accounts Payable", "Make Main office my default".
5. **Business (Google Workspace) addresses:** if Google says the app is blocked by your organisation, the Workspace admin (maybe you) opens admin.google.com → Security → Access and data control → **API controls** → Manage third-party app access → add the Edwin client ID → **Trusted**.

**Avoid weekly reconnects:** apps in *Testing* lose access after 7 days. In Google Auth Platform → **Audience** → **Publish app** → confirm. You don't need Google's verification for personal use. (If publishing isn't allowed for your account, stay in Testing and press **Reconnect** weekly.)

**Test it:** "Anything important in my inbox?" · "Anything new in the AP inbox?" · "Send that from my personal account" · "Summarise unread mail from today" · "Draft a reply to Mike saying Thursday works" · "What's on tomorrow?" · "Find an hour free on Friday afternoon" · "Book lunch with Sam Friday at noon" · "Read the totals column from <sheet link>" · "Add today's sales of 1,240 to my sales sheet"

**Troubleshooting:** *access blocked / 403* → add yourself as a test user (step 4) and make sure all three APIs are enabled (step 3). *redirect_uri_mismatch* → Google Cloud must list the exact addresses shown in Edwin's Settings → Integrations → Google (Copy buttons). If you set a **Public URL** (Tailscale, phone line), add that address too: a sign-in started on this computer comes back via `localhost`, one started from another device via the Public URL. To revoke: myaccount.google.com → Security → Third-party access → Edwin → Remove.
