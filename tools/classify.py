import re

import ollama

import config
import prompts

PROMO_KEYWORDS = [
    "unsubscribe", "newsletter", "promo", "sale", "% off",
    "deal", "limited time", "webinar",
]
URGENT_KEYWORDS = [
    "urgent", "asap", "deadline", "invoice", "payment",
    "overdue", "action required", "security alert", "reset",
]


def rule_score(email):
    subj = (email.get("subject") or "").lower()
    snippet = (email.get("snippet") or "").lower()
    sender = (email.get("sender") or "").lower()
    text = f"{subj} {snippet}"

    if any(k in text for k in URGENT_KEYWORDS):
        return 5
    if any(k in text for k in PROMO_KEYWORDS):
        return 1
    if "noreply" in sender or "no-reply" in sender:
        return 2
    return None


def llm_score(email):
    resp = ollama.chat(
        model=config.OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": prompts.CLASSIFY_SYSTEM},
            {"role": "user", "content": prompts.CLASSIFY_USER.format(
                sender=email.get("sender", ""),
                subject=email.get("subject", ""),
                snippet=email.get("snippet", "")[:300],
            )},
        ],
        options={**config.OLLAMA_OPTIONS, "num_predict": 4},
        keep_alive=config.OLLAMA_KEEP_ALIVE,
    )
    txt = resp["message"]["content"].strip()
    m = re.search(r"[1-5]", txt)
    return int(m.group(0)) if m else 3


def score(email):
    r = rule_score(email)
    return r if r is not None else llm_score(email)


def filter_important(emails, threshold=None):
    threshold = threshold or config.IMPORTANCE_THRESHOLD
    scored = []
    for e in emails:
        s = score(e)
        e["importance"] = s
        if s >= threshold:
            scored.append(e)
    scored.sort(key=lambda x: x["importance"], reverse=True)
    return scored
