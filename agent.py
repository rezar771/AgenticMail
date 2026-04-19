import json
import re

import ollama
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.helpers import escape_markdown

import config
import prompts
from tools import gmail, classify


def _esc(s):
    return escape_markdown(str(s or ""), version=1)


def _chat_json(system, user, num_predict=256):
    resp = ollama.chat(
        model=config.OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        format="json",
        options={**config.OLLAMA_OPTIONS, "num_predict": num_predict},
        keep_alive=config.OLLAMA_KEEP_ALIVE,
    )
    raw = resp["message"]["content"].strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def parse_intent(user_msg):
    return _chat_json(prompts.INTENT_SYSTEM, user_msg)


def summarize_email(email):
    body = email.get("body") or email.get("snippet", "")
    resp = ollama.chat(
        model=config.OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": prompts.SUMMARIZE_SYSTEM},
            {"role": "user", "content": prompts.SUMMARIZE_USER.format(
                sender=email.get("sender", ""),
                subject=email.get("subject", ""),
                body=body[:2000],
            )},
        ],
        options={**config.OLLAMA_OPTIONS, "num_predict": 80},
        keep_alive=config.OLLAMA_KEEP_ALIVE,
    )
    return resp["message"]["content"].strip()


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def extract_email(text):
    m = EMAIL_RE.search(text or "")
    return m.group(0) if m else None


def compose_draft(instruction):
    draft = _chat_json(
        prompts.COMPOSE_SYSTEM,
        prompts.COMPOSE_USER.format(instruction=instruction),
    )
    found = extract_email(instruction)
    if found:
        draft["to"] = found
    elif not EMAIL_RE.match(draft.get("to", "") or ""):
        draft["to"] = ""
    return draft


def revise_draft(draft, feedback):
    return _chat_json(
        prompts.REVISE_SYSTEM,
        prompts.REVISE_USER.format(
            to=draft.get("to", ""),
            subject=draft.get("subject", ""),
            body=draft.get("body", ""),
            feedback=feedback,
        ),
    )


def brief_buttons(msg_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("👁 Full", callback_data=f"view:{msg_id}"),
            InlineKeyboardButton("📝 Brief", callback_data=f"brief:{msg_id}"),
            InlineKeyboardButton("💬 Reply", callback_data=f"reply:{msg_id}"),
        ],
    ])


def full_buttons(msg_id, has_attachments=False):
    row = [
        InlineKeyboardButton("🔼 Short", callback_data=f"collapse:{msg_id}"),
        InlineKeyboardButton("📝 Brief", callback_data=f"brief:{msg_id}"),
        InlineKeyboardButton("💬 Reply", callback_data=f"reply:{msg_id}"),
    ]
    if has_attachments:
        row.append(InlineKeyboardButton("📎 Files", callback_data=f"atts:{msg_id}"))
    return InlineKeyboardMarkup([row])


def summary_buttons(msg_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔙 Original", callback_data=f"collapse:{msg_id}"),
            InlineKeyboardButton("👁 Full", callback_data=f"view:{msg_id}"),
            InlineKeyboardButton("💬 Reply", callback_data=f"reply:{msg_id}"),
        ],
    ])


def render_summary(email, summary):
    return (
        f"📝 *Brief*\n"
        f"👤 {_esc(email.get('sender', ''))}\n"
        f"📌 _{_esc(email.get('subject', ''))}_\n"
        f"────────\n"
        f"{_esc(summary)}"
    )


def _format_email_card(e, i, summary=None):
    sender = _esc((e.get("sender") or "")[:80])
    subj = _esc((e.get("subject") or "(no subject)")[:120])
    date = _esc((e.get("date") or "")[:30])
    header = f"*{i}.*"
    if "importance" in e:
        header += f"  ⭐{e['importance']}/5"
    lines = [
        header,
        f"👤 {sender}",
        f"📌 _{subj}_",
    ]
    if date:
        lines.append(f"🗓 {date}")
    if summary:
        lines.append(f"📝 {_esc(summary)}")
    return "\n".join(lines), brief_buttons(e["id"]), e


def _emails_as_cards(emails, with_summary=False):
    if not emails:
        return [("No emails found.", None, None)]
    cards = []
    for i, e in enumerate(emails, 1):
        summary = None
        if with_summary:
            full = gmail.get_email(e["id"])
            summary = summarize_email(full)
        cards.append(_format_email_card(e, i, summary))
    return cards


def handle_list_recent(params):
    n = int(params.get("n", 10))
    emails = gmail.list_emails(n=n)
    return _emails_as_cards(emails)


def handle_list_important(params):
    n = int(params.get("n", 10))
    emails = gmail.list_emails(n=config.MAX_FETCH, unread_only=True)
    important = classify.filter_important(emails)[:n]
    if not important:
        return [("No important unread emails.", None, None)]
    return _emails_as_cards(important)


def handle_brief(params):
    n = int(params.get("n", 5))
    query = (params.get("query") or "").strip()

    if query:
        emails = gmail.list_emails(query=query, n=n)
    elif "n" in params:
        emails = gmail.list_emails(n=n)
    else:
        fetched = gmail.list_emails(n=config.MAX_FETCH, unread_only=True)
        emails = classify.filter_important(fetched)[:n]

    if not emails:
        return [("No emails found.", None, None)]

    lines = ["📝 *Brief*"]
    reply_btns = []
    for i, e in enumerate(emails, 1):
        full = gmail.get_email(e["id"])
        summary = summarize_email(full)
        sender = _esc((e.get("sender") or "")[:60])
        subj = _esc((e.get("subject") or "(no subject)")[:80])
        lines.append(
            f"\n*{i}.* 👤 {sender}\n"
            f"   📌 _{subj}_\n"
            f"   📝 {_esc(summary)}"
        )
        reply_btns.append(
            InlineKeyboardButton(f"💬 Reply {i}", callback_data=f"reply:{e['id']}")
        )

    rows = [reply_btns[i:i + 3] for i in range(0, len(reply_btns), 3)]
    markup = InlineKeyboardMarkup(rows)
    return [("\n".join(lines), markup, None)]


def handle_search(params):
    query = params.get("query", "")
    n = int(params.get("n", 10))
    if not query:
        return [("Search query missing.", None, None)]
    emails = gmail.list_emails(query=query, n=n)
    return _emails_as_cards(emails)


def handle_help(_params):
    text = (
        "*agenticMail*\n\n"
        "Natural language:\n"
        "• `important emails`\n"
        "• `brief me`\n"
        "• `recent 5`\n"
        "• `search from:alice`\n"
        "• `email alice@x.com saying I'll be late`\n\n"
        "Buttons:\n"
        "• 👁 View full — expand email in place\n"
        "• 💬 Reply — draft reply to sender\n"
        "• Or tap-hold an email → *Reply* → type reply"
    )
    return [(text, None, None)]


def render_full_email(email):
    body = email.get("body") or email.get("snippet", "")
    if len(body) > 3500:
        body = body[:3500] + "\n\n…[truncated]"
    return (
        f"👤 *From:* {_esc(email.get('sender', ''))}\n"
        f"📌 *Subject:* {_esc(email.get('subject', ''))}\n"
        f"🗓 *Date:* {_esc(email.get('date', ''))}\n"
        f"────────\n"
        f"{_esc(body)}"
    )


INTENT_HANDLERS = {
    "list_recent": handle_list_recent,
    "list_important": handle_list_important,
    "brief": handle_brief,
    "search": handle_search,
    "help": handle_help,
}


_REPLY_KEYWORDS = {
    "summarize": {
        "summarize", "summarise", "summary", "brief", "brief it",
        "make it brief", "tldr", "tl;dr", "short", "shorten",
        "gist", "recap", "sum up", "summurize",
    },
    "full": {
        "full", "show full", "full email", "expand", "view full",
        "see full", "see all", "whole email", "entire", "all of it",
    },
    "classify": {
        "importance", "how important", "rating", "score", "is it important",
    },
}

_QUESTION_STARTS = (
    "who ", "what ", "what's ", "when ", "where ", "why ",
    "how ", "is ", "are ", "does ", "do ", "can ", "will ", "should ",
)


def parse_reply_intent(user_msg):
    t = (user_msg or "").lower().strip().rstrip(".!?")
    for intent, kws in _REPLY_KEYWORDS.items():
        if t in kws:
            return {"intent": intent, "params": {}}
    if any(t.startswith(w) for w in _QUESTION_STARTS) or t.endswith("?"):
        return {"intent": "extract", "params": {"question": user_msg}}
    try:
        return _chat_json(
            prompts.REPLY_INTENT_SYSTEM,
            prompts.REPLY_INTENT_USER.format(user_msg=user_msg),
        )
    except Exception:
        return {"intent": "reply", "params": {"body": user_msg}}


def answer_about_email(email, question):
    body = email.get("body") or email.get("snippet", "")
    resp = ollama.chat(
        model=config.OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": prompts.ANSWER_SYSTEM},
            {"role": "user", "content": prompts.ANSWER_USER.format(
                sender=email.get("sender", ""),
                subject=email.get("subject", ""),
                body=body[:3000],
                question=question,
            )},
        ],
        options={**config.OLLAMA_OPTIONS, "num_predict": 200},
        keep_alive=config.OLLAMA_KEEP_ALIVE,
    )
    return resp["message"]["content"].strip()
