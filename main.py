import io
import logging
import os
import traceback

from telegram import (
    Update, KeyboardButton, ReplyKeyboardMarkup
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

import config
import agent
from tools import gmail, drafts, classify

BTN_IMPORTANT = "📬 Important"
BTN_BRIEF = "📝 Brief"
BTN_RECENT = "📥 Recent"
BTN_COMPOSE = "✉️ Compose"
BTN_HELP = "❓ Help"

MENU_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton(BTN_IMPORTANT), KeyboardButton(BTN_BRIEF)],
        [KeyboardButton(BTN_RECENT), KeyboardButton(BTN_COMPOSE)],
        [KeyboardButton(BTN_HELP)],
    ],
    resize_keyboard=True,
    is_persistent=True,
)

_awaiting_compose = set()
_awaiting_recipient = set()
_awaiting_reply = {}
_card_state = {}

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
log = logging.getLogger("agenticMail")


def _auth_user(update: Update) -> bool:
    u = update.effective_user
    return u is not None and u.id == config.ALLOWED_USER_ID


async def _deny(update: Update):
    if update.callback_query:
        await update.callback_query.answer("Not authorized.", show_alert=True)
    else:
        await update.message.reply_text("Not authorized.")


async def _reply(update: Update, text: str, markup=None):
    if markup is None:
        markup = MENU_KEYBOARD
    try:
        return await update.message.reply_text(
            text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
        )
    except Exception:
        return await update.message.reply_text(text, reply_markup=markup)


async def _send_cards(update: Update, cards):
    for card in cards:
        if len(card) == 3:
            text, markup, email = card
        else:
            text, markup = card
            email = None
        msg = await _reply(update, text, markup)
        if email and msg:
            _card_state[msg.message_id] = {
                "email_id": email["id"],
                "sender": email.get("sender", ""),
                "subject": email.get("subject", ""),
                "thread_id": email.get("thread_id"),
                "brief_text": text,
            }


async def _typing(update: Update):
    await update.message.chat.send_action("typing")


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    await _reply(
        update,
        "agenticMail online.\nTap a button below or type a command.",
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    await _send_cards(update, agent.handle_help({}))


async def cmd_important(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    await _typing(update)
    await _send_cards(update, agent.handle_list_important({}))


async def cmd_brief(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    await _typing(update)
    await _send_cards(update, agent.handle_brief({}))


async def cmd_recent(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    await _typing(update)
    await _send_cards(update, agent.handle_list_recent({}))


async def cmd_compose(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    instruction = " ".join(ctx.args).strip()
    if not instruction:
        await _reply(update, "Usage: `/compose email alice@x.com saying I'll be late`")
        return
    await _typing(update)
    uid = update.effective_user.id
    try:
        draft = agent.compose_draft(instruction)
    except Exception as e:
        log.error(traceback.format_exc())
        await _reply(update, f"Compose failed: {e}")
        return
    drafts.set_draft(uid, draft)
    await _reply(update, drafts.format_draft(draft), drafts.draft_buttons())


def _cleanup_attachments(paths):
    for p in paths or []:
        try:
            os.remove(p)
        except Exception:
            pass


async def _do_send_draft(uid, reply_fn):
    draft = drafts.get_draft(uid)
    if not draft:
        await reply_fn("No active draft. Use `/compose`.")
        return
    if not draft.get("to"):
        await reply_fn("Draft missing recipient. Reply: `to: alice@x.com`")
        return
    try:
        atts = draft.get("attachments") or []
        sent = gmail.send_email(
            to=draft["to"],
            subject=draft.get("subject", ""),
            body=draft.get("body", ""),
            attachments=atts,
            thread_id=draft.get("thread_id"),
            in_reply_to=draft.get("in_reply_to"),
        )
        _cleanup_attachments(atts)
        drafts.clear_draft(uid)
        note = f" ({len(atts)} attachment)" if len(atts) == 1 else (
            f" ({len(atts)} attachments)" if atts else ""
        )
        await reply_fn(f"✅ Sent{note}. id={sent.get('id')}")
    except Exception as e:
        log.error(traceback.format_exc())
        await reply_fn(f"Send failed: {e}")


async def cmd_send(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    uid = update.effective_user.id

    async def reply(text):
        await _reply(update, text)

    await _typing(update)
    await _do_send_draft(uid, reply)


async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)
    uid = update.effective_user.id
    _awaiting_compose.discard(uid)
    _awaiting_recipient.discard(uid)
    _awaiting_reply.pop(uid, None)
    d = drafts.get_draft(uid)
    if d:
        _cleanup_attachments(d.get("attachments"))
        drafts.clear_draft(uid)
        await _reply(update, "Draft canceled.")
    else:
        await _reply(update, "No active draft.")


async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)

    q = update.callback_query
    await q.answer()
    data = q.data or ""
    uid = update.effective_user.id

    async def _edit(text, markup):
        try:
            await q.edit_message_text(
                text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
            )
        except Exception:
            try:
                await q.edit_message_text(text, reply_markup=markup)
            except Exception as e:
                log.error(f"edit failed: {e}")

    if data.startswith("view:"):
        msg_id = data[len("view:"):]
        try:
            email = gmail.get_email(msg_id)
            text = agent.render_full_email(email)
        except Exception as e:
            log.error(traceback.format_exc())
            await q.message.reply_text(f"Fetch failed: {e}")
            return
        if len(text) > 4000:
            text = text[:4000] + "\n…[truncated]"
        await _edit(text, agent.full_buttons(msg_id, email.get("has_attachments", False)))
        return

    if data.startswith("collapse:"):
        msg_id = data[len("collapse:"):]
        state = _card_state.get(q.message.message_id)
        if not state:
            await q.answer("Can't collapse (state lost after restart).", show_alert=True)
            return
        await _edit(state["brief_text"], agent.brief_buttons(msg_id))
        return

    if data.startswith("brief:"):
        msg_id = data[len("brief:"):]
        if q.message.message_id not in _card_state:
            await q.answer(
                "Can't toggle (state lost after restart). Re-fetch the email.",
                show_alert=True,
            )
            return
        try:
            email = gmail.get_email(msg_id)
            summary = agent.summarize_email(email)
        except Exception as e:
            log.error(traceback.format_exc())
            await q.message.reply_text(f"Brief failed: {e}")
            return
        await _edit(agent.render_summary(email, summary), agent.summary_buttons(msg_id))
        return

    if data.startswith("atts:"):
        msg_id = data[len("atts:"):]
        try:
            atts = gmail.get_attachments(msg_id)
        except Exception as e:
            log.error(traceback.format_exc())
            atts = []
        if not atts:
            await q.message.reply_text("No attachments.")
            return
        for a in atts:
            buf = io.BytesIO(a["data"])
            buf.name = a["filename"]
            try:
                if a["mime"].startswith("image/"):
                    await q.message.reply_photo(photo=buf, caption=a["filename"])
                else:
                    await q.message.reply_document(document=buf, filename=a["filename"])
            except Exception as e:
                log.error(f"attachment send failed: {e}")
        return

    if data.startswith("reply:"):
        msg_id = data[len("reply:"):]
        try:
            email = gmail.get_email(msg_id)
        except Exception as e:
            log.error(traceback.format_exc())
            await q.message.reply_text(f"Fetch failed: {e}")
            return
        to = agent.extract_email(email.get("sender", "")) or email.get("sender", "")
        subj = email.get("subject", "") or ""
        if not subj.lower().startswith("re:"):
            subj = f"Re: {subj}"
        _awaiting_reply[uid] = {
            "to": to,
            "subject": subj,
            "thread_id": email.get("thread_id"),
            "in_reply_to": email.get("message_id_header"),
        }
        await q.message.reply_text(
            f"✏️ Replying to: {to}\nSubject: {subj}\n\nType your reply:"
        )
        return

    if data == "send_draft":
        async def reply(t):
            await q.message.reply_text(t)
        await _do_send_draft(uid, reply)
        return

    if data == "cancel_draft":
        _awaiting_compose.discard(uid)
        _awaiting_recipient.discard(uid)
        d = drafts.get_draft(uid)
        if d:
            _cleanup_attachments(d.get("attachments"))
            drafts.clear_draft(uid)
            await q.message.reply_text("Draft canceled.")
        else:
            await q.message.reply_text("No active draft.")
        return

    await q.message.reply_text(f"Unknown action: {data}")


async def _start_compose(update: Update, uid, instruction):
    await _typing(update)
    try:
        draft = agent.compose_draft(instruction)
    except Exception as e:
        log.error(traceback.format_exc())
        await _reply(update, f"Compose failed: {e}")
        return
    drafts.set_draft(uid, draft)
    if not draft.get("to"):
        _awaiting_recipient.add(uid)
        await _reply(
            update,
            f"{drafts.format_draft(draft)}\n\n"
            f"⚠️ Recipient missing. Reply with the email address."
        )
    else:
        await _reply(update, drafts.format_draft(draft), drafts.draft_buttons())


async def on_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)

    uid = update.effective_user.id
    photo = update.message.photo[-1]
    tfile = await photo.get_file()
    path = os.path.join(config.ATTACH_DIR, f"{uid}_{tfile.file_unique_id}.jpg")
    await tfile.download_to_drive(path)

    caption = (update.message.caption or "").strip()

    if drafts.has_draft(uid):
        draft = drafts.add_attachment(uid, path)
        await _reply(
            update,
            f"📎 Attached.\n\n{drafts.format_draft(draft)}",
            drafts.draft_buttons(),
        )
        return

    if caption:
        await _typing(update)
        try:
            draft = agent.compose_draft(caption)
        except Exception as e:
            log.error(traceback.format_exc())
            await _reply(update, f"Compose failed: {e}")
            return
        draft["attachments"] = [path]
        drafts.set_draft(uid, draft)
        if not draft.get("to"):
            _awaiting_recipient.add(uid)
            await _reply(
                update,
                f"{drafts.format_draft(draft)}\n\n⚠️ Recipient missing. Reply with the email address.",
            )
        else:
            await _reply(update, drafts.format_draft(draft), drafts.draft_buttons())
        return

    drafts.add_attachment(uid, path)
    await _reply(
        update,
        "📎 Photo saved. Tap ✉️ Compose to write the email, "
        "or send the photo again with a caption describing the email.",
    )


async def on_document(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)

    uid = update.effective_user.id
    doc = update.message.document
    tfile = await doc.get_file()
    safe_name = doc.file_name or f"{tfile.file_unique_id}.bin"
    path = os.path.join(config.ATTACH_DIR, f"{uid}_{tfile.file_unique_id}_{safe_name}")
    await tfile.download_to_drive(path)

    if drafts.has_draft(uid):
        draft = drafts.add_attachment(uid, path)
        await _reply(
            update,
            f"📎 Attached {safe_name}.\n\n{drafts.format_draft(draft)}",
            drafts.draft_buttons(),
        )
    else:
        drafts.add_attachment(uid, path)
        await _reply(update, f"📎 {safe_name} saved. Tap ✉️ Compose.")


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _auth_user(update):
        return await _deny(update)

    uid = update.effective_user.id
    text = (update.message.text or "").strip()
    log.info(f"[{uid}] {text}")

    if text == BTN_IMPORTANT:
        await _typing(update)
        await _send_cards(update, agent.handle_list_important({}))
        return
    if text == BTN_BRIEF:
        await _typing(update)
        await _send_cards(update, agent.handle_brief({}))
        return
    if text == BTN_RECENT:
        await _typing(update)
        await _send_cards(update, agent.handle_list_recent({}))
        return
    if text == BTN_HELP:
        await _send_cards(update, agent.handle_help({}))
        return
    if text == BTN_COMPOSE:
        _awaiting_compose.add(uid)
        await _reply(
            update,
            "What email to send?\nExample: `email alice@x.com saying I'll be late tomorrow`",
        )
        return

    if uid in _awaiting_compose:
        _awaiting_compose.discard(uid)
        await _start_compose(update, uid, text)
        return

    if update.message.reply_to_message:
        rid = update.message.reply_to_message.message_id
        card = _card_state.get(rid)
        if card:
            await _typing(update)
            parsed = agent.parse_reply_intent(text)
            r_intent = parsed.get("intent", "reply")
            r_params = parsed.get("params", {}) or {}
            log.info(f"reply-intent={r_intent}")

            try:
                email = gmail.get_email(card["email_id"])
            except Exception as e:
                log.error(traceback.format_exc())
                await _reply(update, f"Fetch failed: {e}")
                return

            try:
                if r_intent == "summarize":
                    summary = agent.summarize_email(email)
                    await _reply(update, f"📝 *Brief*\n{summary}")
                    return

                if r_intent == "full":
                    await _reply(update, agent.render_full_email(email))
                    return

                if r_intent == "extract":
                    question = r_params.get("question") or text
                    ans = agent.answer_about_email(email, question)
                    await _reply(update, f"💬 {ans}")
                    return

                if r_intent == "classify":
                    s = classify.score(email)
                    labels = {1: "spam/promo", 2: "newsletter", 3: "normal",
                              4: "important", 5: "urgent"}
                    await _reply(update, f"⭐ Importance: {s}/5 — {labels.get(s, '')}")
                    return

                body = r_params.get("body") or text
                to = agent.extract_email(email.get("sender", "")) or email.get("sender", "")
                subj = email.get("subject", "") or ""
                if not subj.lower().startswith("re:"):
                    subj = f"Re: {subj}"
                draft = {
                    "to": to,
                    "subject": subj,
                    "body": body,
                    "thread_id": email.get("thread_id"),
                    "in_reply_to": email.get("message_id_header"),
                    "attachments": [],
                }
                drafts.set_draft(uid, draft)
                await _reply(update, drafts.format_draft(draft), drafts.draft_buttons())
                return
            except Exception as err:
                log.error(traceback.format_exc())
                await _reply(update, f"Error: {err}")
                return

    if uid in _awaiting_reply:
        info = _awaiting_reply.pop(uid)
        draft = {
            "to": info["to"],
            "subject": info["subject"],
            "body": text,
            "thread_id": info.get("thread_id"),
            "in_reply_to": info.get("in_reply_to"),
            "attachments": [],
        }
        drafts.set_draft(uid, draft)
        await _reply(update, drafts.format_draft(draft), drafts.draft_buttons())
        return

    if uid in _awaiting_recipient:
        email = agent.extract_email(text)
        if not email:
            await _reply(update, "Not a valid email. Try again or type `cancel`.")
            if text.lower() == "cancel":
                _awaiting_recipient.discard(uid)
                drafts.clear_draft(uid)
                await _reply(update, "Draft canceled.")
            return
        _awaiting_recipient.discard(uid)
        draft = drafts.get_draft(uid) or {}
        draft["to"] = email
        drafts.set_draft(uid, draft)
        await _reply(update, drafts.format_draft(draft), drafts.draft_buttons())
        return

    if drafts.has_draft(uid):
        low = text.lower()
        if low in ("send", "yes", "ok", "send it"):
            await cmd_send(update, ctx)
            return
        if low in ("cancel", "no", "stop", "drop"):
            await cmd_cancel(update, ctx)
            return
        await _typing(update)
        try:
            revised = agent.revise_draft(drafts.get_draft(uid), text)
            drafts.set_draft(uid, revised)
            await _reply(update, drafts.format_draft(revised), drafts.draft_buttons())
        except Exception as e:
            log.error(traceback.format_exc())
            await _reply(update, f"Revise failed: {e}")
        return

    await _typing(update)
    try:
        parsed = agent.parse_intent(text)
    except Exception as e:
        log.error(traceback.format_exc())
        await _reply(update, f"Intent parse failed: {e}")
        return

    intent = parsed.get("intent", "unknown")
    params = parsed.get("params", {}) or {}
    log.info(f"intent={intent} params={params}")

    if intent == "compose":
        await _start_compose(update, uid, params.get("instruction") or text)
        return

    if intent == "reply":
        await _reply(update, "Reply flow not wired yet. Use Compose.")
        return

    handler = agent.INTENT_HANDLERS.get(intent)
    if not handler:
        await _reply(update, "Didn't understand. Tap `❓ Help`.")
        return

    try:
        await _send_cards(update, handler(params))
    except Exception as e:
        log.error(traceback.format_exc())
        await _reply(update, f"Error: {e}")


def main():
    app = Application.builder().token(config.TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("important", cmd_important))
    app.add_handler(CommandHandler("brief", cmd_brief))
    app.add_handler(CommandHandler("recent", cmd_recent))
    app.add_handler(CommandHandler("compose", cmd_compose))
    app.add_handler(CommandHandler("send", cmd_send))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    log.info(f"Bot starting. Allowed user: {config.ALLOWED_USER_ID}")
    app.run_polling()


if __name__ == "__main__":
    main()
