## QuickBooks Online — setup guide

**What it does (read-only by default):** profit & loss, balance sheet, cash flow, receivables and payables aging, customer balances, sales by customer/item, vendor expenses; look up invoices, estimates, customers, vendors, bills, items and accounts.
**Optional:** prepare **invoices and estimates (quotes)** — every line and the total is shown to you for approval; they're created in QuickBooks but **not emailed**.
**Never possible:** payments, bill pay, transfers, deposits, journal entries, deleting, voiding, or emailing — Edwin contains no code for these.

**Cost:** free Intuit Developer account.

**Step 1 — create your private Intuit app (10 minutes)**
1. Go to **developer.intuit.com** → **Sign in** with the Intuit account you use for QuickBooks.
2. **Dashboard → Create an app** (or *+ Create*) → **QuickBooks Online and Payments**.
3. Name "Edwin"; scope: tick **com.intuit.quickbooks.accounting** only → **Create app**.
4. **Keys & credentials**:
   - **Development / Sandbox** keys work immediately against a free test company (Dashboard → Sandbox) — good for a trial run.
   - **Production** keys (your real books): Intuit asks you to complete the app profile — host domain, end-user license URL, privacy policy URL — and a short compliance questionnaire. For a private internal tool, simple pages are fine (e.g. a Google Doc published to the web stating "Private assistant for <your company>; data isn't shared"). Then the production Client ID and Secret appear.

**Step 2 — connect Edwin (choose one)**

*Option A — OAuth Playground (best for desktop installs)*
1. In your app → **Keys & credentials (Production)** → **Redirect URIs** → add `https://developer.intuit.com/v2/OAuth2Playground/RedirectUrl` → Save.
2. Open **developer.intuit.com/app/developer/playground** → select your app → choose **Production** keys → tick **Accounting** → **Get authorization code** → sign in → pick your company → **Connect**.
3. **Get tokens** → copy the **Refresh token** and the **Realm ID** (company ID).
4. Edwin → Settings → **Integrations** → *QuickBooks Online* → **Setup & settings**:
   - paste **Client ID** and **Client secret** → set **Environment: production** → **Save**
   - in the *Alternative* box paste the **refresh token** and **realm ID** → **Save** → you should see "QuickBooks connected".

*Option B — direct connect (Edwin on a server with https)*
1. Redirect URI in your Intuit app: `https://YOUR-EDWIN-ADDRESS/api/oauth/quickbooks/callback`.
2. In Edwin: Settings → General → **Public URL** = `https://YOUR-EDWIN-ADDRESS`; paste Client ID/secret → Save → **Connect QuickBooks** → sign in → choose company.

**Step 3 — optional creation**
Tick **Allow creating invoices & estimates (with approval)** → Save. Try it first with **Environment: sandbox** + Development keys if you like.

**Test it:** "Who owes us money?" · "P&L for last quarter" · "Balance sheet as of today" · "Show unpaid invoices over 30 days" · "Which customers bought the most this year?" · "Draft an estimate for Acme: 12 hours design at $95 and materials $430"

**Troubleshooting:** *invalid_grant* → the refresh token expired or was replaced; get a new one in the Playground. *No customer matching* → the name must match the QuickBooks Display Name; ask Edwin to list customers. *No product/service item* → create a "Services" item in QuickBooks (Sales → Products and services).
