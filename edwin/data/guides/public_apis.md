## Public API catalogue — setup guide

**What it does:** gives Edwin a searchable list of **2,503 public APIs** (from github.com/public-apis/public-apis and github.com/public-api-lists/public-api-lists), **1,200 of them free with no account**. When no built-in tool fits, Edwin finds a suitable API, reads its documentation, and calls it.

**Setup (5 minutes, once)**
1. Settings → **Integrations** → *Public API catalogue* → switch **on**.
2. Hide dead entries: on the Edwin computer, open a terminal in the Edwin folder and run
   - Windows: `.venv\Scripts\edwin apis verify`
   - Mac/Linux: `.venv/bin/edwin apis verify`
   It checks every API (a few minutes) and hides the ones that no longer respond.
3. Choose categories: Settings → **API catalogue** → click a category chip to switch it off/on (e.g. switch off *Anime* or *Blockchain* if you'll never use them). Fewer categories = more focused results.
4. Optional free keys for `apiKey` APIs: open the API's docs from the list, sign up for its free key, then Settings → API catalogue → **API keys** → enter the API's host (e.g. `api.example.com`), whether the key goes in a *Query parameter* or *Header*, the parameter/header name from the docs (e.g. `api_key`, `X-Api-Key`), and the key → **Add key**. Edwin attaches it automatically.

**Test it:** "Tell me a dad joke" · "Find a free API for recipes" · "Random cocktail" · "Look up ISBN 9780141439518" · "What's the population of Peru?"

**Safety:** Edwin only uses https, never calls addresses on your local network, and asks before any request that sends data (POST/PUT/DELETE).
**Update the lists:** `edwin apis rebuild` downloads the latest versions of both lists; then run `verify` again.
