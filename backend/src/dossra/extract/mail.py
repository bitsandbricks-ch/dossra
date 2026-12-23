"""E-mails saved as .eml (Apple Mail, Thunderbird, Outlook "Speichern unter"): sender, recipients, subject, date,
the text of the message and the names of the attachments. Attachments themselves are not read.
Outlook's .msg format is not read yet (name and folder only).
"""

from __future__ import annotations

from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from .base import Extracted, ExtractError, Page, clean
from .text import strip_html

MAX_RECIPIENTS = 20


def extract_eml(data: bytes) -> Extracted:
    try:
        msg = BytesParser(policy=policy.default).parsebytes(data)
    except Exception as exc:  # noqa: BLE001 - the parser is lenient; this is a truly broken file
        raise ExtractError("E-Mail nicht lesbar: Datei ist beschädigt") from exc
    if not (msg.get("From") or msg.get("Subject") or msg.get("Date")):
        raise ExtractError("E-Mail nicht lesbar: keine E-Mail-Kopfzeilen")
    sender = _people(msg, "From")
    recipients = (_people(msg, "To") + _people(msg, "Cc"))[:MAX_RECIPIENTS]
    subject = clean(str(msg.get("Subject") or ""))
    sent = None
    try:
        sent = parsedate_to_datetime(str(msg["Date"])) if msg.get("Date") else None
    except (TypeError, ValueError):
        sent = None
    attachments = [clean(part.get_filename() or "") for part in msg.iter_attachments()
                   if isinstance(part, EmailMessage)]
    attachments = [a for a in attachments if a]

    head = [f"Von: {', '.join(sender)}" if sender else "", f"An: {', '.join(recipients)}" if recipients else "",
            f"Betreff: {subject}" if subject else "", f"Datum: {sent:%d.%m.%Y %H:%M}" if sent else "",
            f"Anhänge: {', '.join(attachments)}" if attachments else ""]
    text = "\n".join([line for line in head if line] + ["", _body(msg)])

    meta: dict = {}
    if sender:
        meta["sender"] = sender[0]
    if recipients:
        meta["recipients"] = recipients
    if subject:
        meta["subject"] = subject
    if sent:
        meta["sent"] = sent.date().isoformat()
    if attachments:
        meta["attachments"] = attachments
    return Extracted(pages=[Page("E-Mail", clean(text))], title=subject or None, meta=meta)


def _people(msg: EmailMessage, header: str) -> list[str]:
    """ "Anna Muster <anna@example.ch>" as "Anna Muster", or the address when there is no name."""
    out = []
    for name, addr in getaddresses([str(v) for v in msg.get_all(header, [])]):
        who = clean(name or addr)
        if who and who not in out:
            out.append(who)
    return out


def _body(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, ValueError):  # unknown charset
        content = (part.get_payload(decode=True) or b"").decode("latin-1", errors="replace")
    return strip_html(content) if part.get_content_subtype() == "html" else content
