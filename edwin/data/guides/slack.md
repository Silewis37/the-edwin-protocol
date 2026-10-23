## Slack — setup guide

**What it does:** Edwin posts messages to a Slack channel (asks first).

**Setup (5 minutes)**
1. Go to **api.slack.com/apps** → **Create New App** → *From scratch* → name "Edwin", pick your workspace.
2. **Incoming Webhooks** → turn **on** → **Add New Webhook to Workspace** → choose the channel → **Allow**.
3. Copy the **Webhook URL** (starts with `https://hooks.slack.com/services/…`).
4. Edwin → Settings → **Integrations** → *Slack* → paste into **Webhook URL** → Save → switch **on**.

**Test it:** "Post the weekly sales summary to Slack."
**Note:** if your workspace requires admin approval for apps, ask the admin to approve "Edwin".
