## RapidAPI — setup guide

**What it does:** lets Edwin call APIs you've subscribed to on RapidAPI, with one key. **Off by default.**

**Important about cost:** RapidAPI plans differ per API. "Freemium" plans can require a credit card, and plans without a **Hard Limit** bill overage fees past their monthly quota. Edwin only calls hosts you approve, only GET requests, and stops at a daily cap — but choose hard-limited plans to be certain you're never billed.

**Setup (10 minutes)**
1. Go to **rapidapi.com** → **Sign up** (free).
2. Find APIs: use the hub search, then on an API's page open **Pricing**. Prefer plans marked **Free** or a **Basic** plan that says **Hard Limit**. Click **Subscribe**.
3. Open the API's **Playground/Endpoints** tab. Copy:
   - **X-RapidAPI-Key** — your key (same for every API)
   - **X-RapidAPI-Host** — the API's host, e.g. `jsearch.p.rapidapi.com`
4. Edwin → Settings → **Integrations** → *RapidAPI* → **Setup & settings**:
   - paste the key into **RapidAPI key**
   - add each host to **Approved API hosts** (one per line)
   - set **Max calls per day** (default 50)
   - Save, then switch the integration **on**.

**Test it:** "Use the JSearch API on RapidAPI to find remote project-manager jobs in North Carolina." Edwin reads the API's docs page if he needs the exact endpoint.
**Check usage:** rapidapi.com → My Apps → Analytics.
