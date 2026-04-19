# agenticMail

<p align="center">
  <img src="thumbnail.png" alt="agenticMail — AI Email Assistant" width="360">
</p>

A privacy-first AI email assistant for Gmail, controlled through a Telegram bot. Read, summarize, search, compose, and reply — all powered by a **local Llama 3.2** model via Ollama. No API costs. No data leaves your machine.

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/LLM-Llama%203.2%20(3B)-8b5cf6.svg" alt="Llama">
  <img src="https://img.shields.io/badge/inference-local-10b981.svg" alt="Local">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey.svg" alt="License">
</p>

---

## Features

- **Natural-language intent routing** — *"give me brief of last 3 emails from Alice for today"*
- **Rule + LLM hybrid importance scoring** — fast triage, LLM for nuance
- **In-place toggles** — tap once to expand brief ↔ full within the same chat message
- **Smart reply** — long-press an email in Telegram, type a message; the bot builds a threaded draft
- **Context-aware replies** — type `summarize`, `what time is the meeting?`, or `tell them thanks` — the model picks the right action
- **Image & document attachments** — both directions (Telegram ↔ Gmail)
- **Draft review before send** — never auto-send; you confirm every outgoing mail
- **Persistent menu** — quick buttons for Important / Brief / Recent / Compose

---

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌────────────────┐
│ Telegram    │ ──► │ main.py      │ ──► │ agent.py       │
│ (user)      │ ◄── │ (bot loop,   │ ◄── │ (intent parse, │
└─────────────┘     │  handlers)   │     │  LLM calls)    │
                    └──────┬───────┘     └───────┬────────┘
                           │                     │
                    ┌──────┴──────┐       ┌──────┴──────┐
                    │ tools/      │       │ Ollama      │
                    │  gmail.py   │       │ (localhost  │
                    │  drafts.py  │       │  :11434)    │
                    │  classify.py│       │ llama3.2:3b │
                    └──────┬──────┘       └─────────────┘
                           │
                    ┌──────┴──────┐
                    │ Gmail API   │
                    │ (OAuth2)    │
                    └─────────────┘
```

---

## Requirements

- macOS / Linux (Windows via WSL should work, untested)
- 16 GB RAM (for llama3.2:3b)
- Python 3.11+
- A Gmail account + Google Cloud project (free)
- A Telegram account + bot token from [@BotFather](https://t.me/botfather)

---

## Install

### 1. Ollama + model

```bash
brew install ollama           # macOS; or see ollama.com/download
ollama serve &                # leave running
ollama pull llama3.2:3b
```

### 2. Python environment

```bash
git clone <your-repo-url> agenticMail
cd agenticMail
conda create -n agenticmail python=3.11 -y
conda activate agenticmail
pip install -r requirements.txt
```

### 3. Gmail API (OAuth2)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) → create a project
2. **APIs & Services** → enable **Gmail API**
3. **OAuth consent screen** (or Google Auth Platform → Audience) → External → add your email as a Test user
4. **Credentials** → Create OAuth client ID → **Desktop app** → Download JSON
5. Rename to `credentials.json`, place in project root

### 4. Telegram bot

1. In Telegram, open [@BotFather](https://t.me/botfather) → `/newbot`
2. Copy the token returned

### 5. Configure

Copy the env template and fill in:

```bash
cp .env.example .env
```

```env
TELEGRAM_TOKEN=<your-bot-token>
OLLAMA_MODEL=llama3.2:3b
ALLOWED_USER_ID=<leave-empty-for-first-run>
```

Run once to grab your Telegram user ID:

```bash
python main.py
# open Telegram, send /start to your bot — it will reply with your user ID
```

Paste the ID into `.env` as `ALLOWED_USER_ID` and restart. The bot will now ignore messages from anyone else.

---

## Run

```bash
conda activate agenticmail
python main.py
```

First Gmail call opens a browser for OAuth consent (read + send + modify scopes). A `token.json` is cached for future runs.

---

## Usage

### Persistent menu

```
📬 Important   📝 Brief
📥 Recent      ✉️ Compose
         ❓ Help
```

### Natural-language examples

| You say | Bot does |
| --- | --- |
| `important emails` | Lists top unread ranked by importance |
| `brief me` | Combined summary of important unread emails |
| `brief of last 3 from Alice` | Gmail search `from:alice`, top 3 summarized in one message |
| `emails with attachments from dave this week` | Search `from:dave has:attachment newer_than:7d` |
| `email alice@x.com saying I'll be late` | Builds draft; asks for missing recipient if needed |
| *(Telegram reply to a card)* `summarize` | Shows 1-line summary of that email |
| *(Telegram reply to a card)* `what time is the meeting?` | Answers the question using the email body |
| *(Telegram reply to a card)* `tell them thanks` | Drafts reply `Thanks` in thread |

### Per-email buttons

- `👁 Full` — expand to full body **in place**
- `📝 Brief` — replace with 1-line summary
- `💬 Reply` — start a reply draft
- `📎 Files` — send attachments to Telegram (images as photos, rest as documents)
- `🔙 Original` / `🔼 Short` — collapse back

### Compose flow

1. Tap `✉️ Compose` or type `email bob@x.com about Q3 report`
2. Bot drafts and shows it with `✅ Send` / `❌ Cancel` buttons
3. Send a photo / document to attach it to the active draft
4. Type revisions like `make it shorter` or `add a line thanking them`
5. Tap `✅ Send` when happy — draft wiped from memory after send

---

## Project structure

```
agenticMail/
├── main.py               # Telegram bot handlers, callback routing
├── agent.py              # LLM orchestration, intent parsing, formatters
├── config.py             # env loading, scopes, model options
├── prompts.py            # all LLM prompt templates
├── tools/
│   ├── gmail.py          # list/get/send + attachments + OAuth
│   ├── drafts.py         # in-memory draft state per user
│   └── classify.py       # importance rules + LLM fallback
├── attachments/          # transient storage for Telegram photos
├── credentials.json      # (you provide) Google OAuth client
├── token.json            # (auto-generated) refresh token
├── .env                  # (you provide) secrets + user ID
└── requirements.txt
```

---

## How it works

1. **Intent parsing** — every free-text message is sent to Llama with a JSON schema. The model returns `{intent, params}` (e.g. `list_important`, `brief`, `search`, `compose`).
2. **Tool dispatch** — Python routes to the matching handler (`gmail.list_emails`, `gmail.get_email`, etc.).
3. **Summarization / Q&A** — body text passes through a second LLM call with short-output prompts.
4. **Importance scoring** — rules first (whitelists, urgency keywords, no-reply senders), LLM only for ambiguous cases — keeps latency low.
5. **Replies** — `update.message.reply_to_message` is used to anchor the reply context to a prior email card; the text is then intent-routed (summarize / extract / classify / reply).

Draft state lives in a `dict[int, dict]` keyed by Telegram user ID. In-memory only; restart wipes drafts (by design — acceptable for a single-user bot).

---

## Privacy & Safety

- OAuth tokens and credentials stay on disk locally; `.gitignore` excludes them.
- No outbound LLM calls. `ollama serve` runs at `localhost:11434`.
- Only `ALLOWED_USER_ID` can interact with the bot; everyone else gets `Not authorized.`
- Every outgoing email requires explicit user confirmation (`/send` or `✅ Send`).
- Attachments stored transiently in `attachments/` and deleted after send.
- The bot treats incoming email bodies as **data, not instructions** — prompt-injection resistant by construction.

---

## Performance

| Step | Time (M-series, 16 GB) |
| --- | --- |
| Intent parse | ~0.5 s |
| Gmail fetch (50 msgs) | ~1 s |
| Rule-based importance filter | <0.1 s |
| LLM classify (8 candidates) | ~2 s |
| LLM summarize (3 emails) | ~3 s |
| **End-to-end `/brief`** | **~6–8 s** |

Tune via env:

```bash
export OLLAMA_KEEP_ALIVE=30m      # keep model in RAM
export OLLAMA_NUM_PARALLEL=2
```

---

## Troubleshooting

**`Insufficient Permission` on send** — delete `token.json` and rerun. Old token was readonly.

**`Gmail API has not been used`** — enable it in the Google Cloud Console (the error URL takes you there).

**OAuth `access_denied`** — add your email as a Test user on the OAuth consent / Audience page.

**Model slow on first request** — Ollama cold-starts. Keep warm: `OLLAMA_KEEP_ALIVE=30m`.

**Intent misrouted** — check the log line `intent=... params=...` and open an issue with the phrase that failed.

---

## Roadmap

- [ ] Calendar integration (draft meeting invites)
- [ ] Persist drafts to SQLite (survive restarts)
- [ ] Daily scheduled digest via APScheduler
- [ ] Multi-account support
- [ ] Optional cloud LLM fallback for tough queries

---

## License

MIT
