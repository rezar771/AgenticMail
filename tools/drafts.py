from telegram import InlineKeyboardButton, InlineKeyboardMarkup

_drafts = {}


def set_draft(user_id, draft):
    draft.setdefault("attachments", [])
    _drafts[user_id] = draft


def add_attachment(user_id, path):
    d = _drafts.get(user_id)
    if d is None:
        d = {"to": "", "subject": "", "body": "", "attachments": []}
        _drafts[user_id] = d
    d.setdefault("attachments", []).append(path)
    return d


def get_draft(user_id):
    return _drafts.get(user_id)


def clear_draft(user_id):
    _drafts.pop(user_id, None)


def has_draft(user_id):
    return user_id in _drafts


def draft_buttons():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Send", callback_data="send_draft"),
            InlineKeyboardButton("❌ Cancel", callback_data="cancel_draft"),
        ]
    ])


def format_draft(draft):
    atts = draft.get("attachments") or []
    att_line = f"*Attachments:* 📎 {len(atts)}\n" if atts else ""
    return (
        f"📧 *Draft*\n"
        f"*To:* {draft.get('to') or '(missing)'}\n"
        f"*Subject:* {draft.get('subject') or '(missing)'}\n"
        f"{att_line}"
        f"────────\n"
        f"{draft.get('body', '')}\n"
        f"────────\n"
        f"Tap a button, send a photo to attach, or reply with changes."
    )
