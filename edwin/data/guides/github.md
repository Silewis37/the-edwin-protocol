# GitHub

Edwin can list your repositories and read issues, pull requests, commits, files, READMEs, releases, Actions runs and (with a classic token) your notifications. He only reads; he never pushes or changes anything.

## Make a token
**Fine-grained token (recommended)**
1. Go to **github.com/settings/tokens** → **Fine-grained tokens** → **Generate new token**.
2. Name it "Edwin", pick an expiry, and under **Repository access** choose **All repositories** (or *Only select repositories* and pick them). If you choose *Public repositories*, Edwin can't see your private ones.
3. Under **Permissions → Repository permissions** set **Contents**, **Issues**, **Pull requests**, **Metadata** and **Actions** to **Read-only**.
4. Generate and copy the token (it starts with `github_pat_`).

Fine-grained tokens can't read GitHub notifications — that's GitHub's rule. If you want "what are my GitHub notifications?", use a classic token instead.

**Classic token**
1. **github.com/settings/tokens** → **Tokens (classic)** → **Generate new token (classic)**.
2. Tick **repo** (and **notifications** if you want your inbox). Generate and copy it (starts with `ghp_`).

## Add it to Edwin
Settings → Integrations → **GitHub** → Setup & settings → paste the token → **Save** → **Test**. The test says who the token belongs to and how many repositories it can see. If it says 0, change *Repository access* on the token.

## Try
- "What are my GitHub repos?"
- "Any open pull requests on the-edwin-protocol?"
- "Did the last build pass?" (Actions runs)
- "Show me the README of the-edwin-protocol."
