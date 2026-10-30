"""Messages for the personal control room: Gmail (IMAP, read-only), iMessage/SMS and WhatsApp Desktop.

Counts plus the latest conversations with a one-line preview. Nothing is marked as read: Gmail is
opened with EXAMINE and BODY.PEEK, and the Messages and WhatsApp databases are opened read-only.
Messages and WhatsApp live in protected folders, so the Python that runs Hearth needs Full Disk Access.
"""

import email.header
import email.policy
import email.utils
import html
import imaplib
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
CHAT_DB = HOME / "Library/Messages/chat.db"
ADDRESS_BOOKS = HOME / "Library/Application Support/AddressBook"
WHATSAPP_DB = HOME / "Library/Group Containers/group.net.whatsapp.WhatsApp.shared/ChatStorage.sqlite"
APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)
SHOWN = 25  # the page shows about four at a time and scrolls the rest
PREVIEW = 90


def full_disk_access_hint() -> str:
    python = Path(sys.executable).resolve()
    return ("System Settings → Privacy & Security → Full Disk Access → + → press ⌘⇧G and paste "
            f"{python} → turn it on, then restart Hearth. This gives that Python (and anything run with it) "
            "access to protected folders, so only do it on a Mac you trust.")


def _ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    conn.row_factory = sqlite3.Row
    return conn


def _apple_time(value) -> str | None:
    """Messages stores nanoseconds since 2001 (seconds on old Macs); WhatsApp stores seconds."""
    if not value:
        return None
    seconds = value / 1e9 if value > 1e12 else value
    return (APPLE_EPOCH + timedelta(seconds=seconds)).isoformat()


def _preview(text: str | None) -> str:
    text = " ".join((text or "").replace("￼", "").split())
    return text if len(text) <= PREVIEW else text[:PREVIEW - 1] + "…"


def attributed_text(blob: bytes | None) -> str:
    """Newer macOS keeps message text only in attributedBody, an NSArchiver stream: the string follows
    'NSString', a '+' marker and a length (one byte, or 0x81 + two / 0x82 + three little-endian bytes)."""
    if not blob:
        return ""
    i = blob.find(b"NSString")
    j = blob.find(b"+", i) if i >= 0 else -1
    if j < 0 or j + 1 >= len(blob):
        return ""
    n, start = blob[j + 1], j + 2
    if n == 0x81:
        n, start = int.from_bytes(blob[j + 2:j + 4], "little"), j + 4
    elif n == 0x82:
        n, start = int.from_bytes(blob[j + 2:j + 5], "little"), j + 5
    return blob[start:start + n].decode("utf-8", "replace")


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)[-9:]


def contact_names() -> dict[str, str]:
    """Phone numbers (last 9 digits) and email addresses to names, from the Contacts databases."""
    names: dict[str, str] = {}
    for db in ADDRESS_BOOKS.glob("**/AddressBook-v22.abcddb"):
        try:
            conn = _ro(db)
            people = {r["Z_PK"]: " ".join(x for x in (r["ZFIRSTNAME"], r["ZLASTNAME"]) if x) or r["ZORGANIZATION"]
                      for r in conn.execute("SELECT Z_PK, ZFIRSTNAME, ZLASTNAME, ZORGANIZATION FROM ZABCDRECORD")}
            for r in conn.execute("SELECT ZOWNER, ZFULLNUMBER FROM ZABCDPHONENUMBER"):
                if people.get(r["ZOWNER"]) and r["ZFULLNUMBER"]:
                    names[_digits(r["ZFULLNUMBER"])] = people[r["ZOWNER"]]
            for r in conn.execute("SELECT ZOWNER, ZADDRESS FROM ZABCDEMAILADDRESS"):
                if people.get(r["ZOWNER"]) and r["ZADDRESS"]:
                    names[r["ZADDRESS"].lower()] = people[r["ZOWNER"]]
            conn.close()
        except sqlite3.Error:
            continue
    return names


def imessage() -> dict:
    if not CHAT_DB.exists():
        return {"status": "setup", "setup": "Sign in to Messages on this Mac to see iMessage and SMS here."}
    try:
        conn = _ro(CHAT_DB)
        since = int((datetime.now(timezone.utc) - timedelta(days=30) - APPLE_EPOCH).total_seconds() * 1e9)
        unread = conn.execute("SELECT COUNT(*) FROM message WHERE is_read = 0 AND is_from_me = 0 AND item_type = 0 AND date > ?",
                              (since,)).fetchone()[0]
        chats = conn.execute("""
            SELECT c.ROWID AS id, c.display_name, c.chat_identifier, MAX(m.date) AS last,
                   SUM(CASE WHEN m.is_read = 0 AND m.is_from_me = 0 AND m.item_type = 0 AND m.date > ? THEN 1 ELSE 0 END) AS unread
            FROM chat c JOIN chat_message_join cmj ON cmj.chat_id = c.ROWID JOIN message m ON m.ROWID = cmj.message_id
            GROUP BY c.ROWID ORDER BY last DESC LIMIT ?""", (since, SHOWN)).fetchall()
        names = contact_names()
        items = []
        for c in chats:
            last = conn.execute("""SELECT m.text, m.attributedBody, m.is_from_me FROM message m
                JOIN chat_message_join cmj ON cmj.message_id = m.ROWID WHERE cmj.chat_id = ? AND m.item_type = 0
                ORDER BY m.date DESC LIMIT 1""", (c["id"],)).fetchone()
            who = c["chat_identifier"] or ""
            name = c["display_name"] or names.get(who.lower()) or names.get(_digits(who)) or who
            text = (last["text"] or attributed_text(last["attributedBody"])) if last else ""
            items.append({"id": c["id"], "name": name, "at": _apple_time(c["last"]), "unread": c["unread"] or 0,
                          "preview": _preview(text), "mine": bool(last and last["is_from_me"]),
                          "reply": f"imessage:{who}" if ("@" in who or who.lstrip("+").isdigit()) else ""})
        conn.close()
    except sqlite3.OperationalError as exc:
        if "unable to open" in str(exc) or "authorization" in str(exc):
            return {"status": "setup", "setup": "Hearth needs Full Disk Access to read Messages. " + full_disk_access_hint()}
        raise
    return {"status": "ok", "unread": unread, "items": items}


def whatsapp() -> dict:
    if not WHATSAPP_DB.parent.exists():
        return {"status": "setup", "setup": "Install WhatsApp Desktop from the Mac App Store and link it to your phone. "
                                            "WhatsApp has no API for personal accounts, so Hearth reads the desktop app's chat list."}
    try:
        conn = _ro(WHATSAPP_DB)
        rows = conn.execute("""SELECT Z_PK, ZPARTNERNAME, ZUNREADCOUNT, ZLASTMESSAGEDATE, ZLASTMESSAGETEXT FROM ZWACHATSESSION
            WHERE COALESCE(ZREMOVED, 0) = 0 AND COALESCE(ZHIDDEN, 0) = 0 AND ZLASTMESSAGEDATE IS NOT NULL
            ORDER BY ZLASTMESSAGEDATE DESC LIMIT ?""", (SHOWN,)).fetchall()
        unread = conn.execute("SELECT COALESCE(SUM(MAX(ZUNREADCOUNT, 0)), 0) FROM ZWACHATSESSION WHERE COALESCE(ZREMOVED, 0) = 0").fetchone()[0]
        conn.close()
    except sqlite3.OperationalError as exc:
        if "unable to open" in str(exc) or "authorization" in str(exc):
            return {"status": "setup", "setup": "Hearth needs Full Disk Access to read WhatsApp Desktop. " + full_disk_access_hint()}
        raise
    return {"status": "ok", "unread": unread, "items": [
        {"id": r["Z_PK"], "name": r["ZPARTNERNAME"] or "Unknown", "at": _apple_time(r["ZLASTMESSAGEDATE"]), "unread": max(r["ZUNREADCOUNT"] or 0, 0),
         "preview": _preview(r["ZLASTMESSAGETEXT"]), "mine": False} for r in rows]}


def _decode(value: str | None) -> str:
    return str(email.header.make_header(email.header.decode_header(value or ""))).strip()


def gmail(user: str, password: str) -> dict:
    if not user or not password:
        return {"status": "setup", "setup": "Create an app password at myaccount.google.com/apppasswords (needs 2-Step Verification), "
                                            "then add HEARTH_GMAIL_USER and HEARTH_GMAIL_APP_PASSWORD to .env and restart Hearth."}
    imap = imaplib.IMAP4_SSL("imap.gmail.com", timeout=20)
    try:
        imap.login(user, password)
        imap.select("INBOX", readonly=True)  # EXAMINE: reading here never marks mail as read

        def search(query: str) -> list[bytes]:
            typ, data = imap.uid("SEARCH", "X-GM-RAW", f'"{query}"')  # UIDs stay valid, so a click can fetch the mail
            return data[0].split() if typ == "OK" and data and data[0] else []

        primary = search("is:unread category:primary")
        items = []
        for uid in reversed(primary[-SHOWN:]):
            typ, data = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if typ != "OK" or not data or not isinstance(data[0], tuple):
                continue
            msg = email.message_from_bytes(data[0][1])
            name, addr = email.utils.parseaddr(_decode(msg["From"]))
            when = email.utils.parsedate_to_datetime(msg["Date"]) if msg["Date"] else None
            items.append({"id": uid.decode(), "name": name or addr, "at": when.isoformat() if when else None, "unread": 1,
                          "preview": _preview(_decode(msg["Subject"]) or "(no subject)"), "mine": False})
        linkedin = {"invitations": len(search("is:unread from:linkedin.com newer_than:30d subject:invitation")),
                    "messages": len(search("is:unread from:linkedin.com newer_than:30d (subject:message OR subject:messaged)")),
                    "all": len(search("is:unread from:linkedin.com newer_than:30d"))}
        return {"status": "ok", "unread": len(primary), "items": items, "linkedin": linkedin}
    except imaplib.IMAP4.error as exc:
        return {"status": "error", "error": f"Gmail refused the login ({exc}). Check the app password."}
    finally:
        try:
            imap.logout()
        except Exception:
            pass


# ---------- Reading one conversation (clicked on the page) ----------

THREAD = 60      # latest messages shown when a conversation is opened
LONGEST = 20000  # characters of an email body


def _sender(names: dict, who: str) -> str:
    return names.get((who or "").lower()) or names.get(_digits(who or "")) or who or ""


def imessage_thread(chat_id: int) -> dict:
    """The latest messages in one Messages conversation, oldest first. Reactions (tapbacks) are left out."""
    conn = _ro(CHAT_DB)
    chat = conn.execute("SELECT display_name, chat_identifier FROM chat WHERE ROWID = ?", (chat_id,)).fetchone()
    if not chat:
        conn.close()
        raise LookupError("No such conversation")
    rows = conn.execute("""
        SELECT m.text, m.attributedBody, m.is_from_me, m.date, m.cache_has_attachments AS files, h.id AS who
        FROM message m JOIN chat_message_join cmj ON cmj.message_id = m.ROWID LEFT JOIN handle h ON h.ROWID = m.handle_id
        WHERE cmj.chat_id = ? AND m.item_type = 0 AND COALESCE(m.associated_message_type, 0) = 0
        ORDER BY m.date DESC LIMIT ?""", (chat_id, THREAD)).fetchall()
    conn.close()
    names = contact_names()
    who = chat["chat_identifier"] or ""
    out = []
    for r in reversed(rows):
        text = (r["text"] or attributed_text(r["attributedBody"]) or "").replace("\ufffc", "").strip()
        if not text and not r["files"]:
            continue
        out.append({"mine": bool(r["is_from_me"]), "from": "" if r["is_from_me"] else _sender(names, r["who"]),
                    "at": _apple_time(r["date"]), "text": text, "attachment": bool(r["files"])})
    return {"title": chat["display_name"] or _sender(names, who), "messages": out,
            "reply": f"imessage:{who}" if ("@" in who or who.lstrip("+").isdigit()) else ""}


def whatsapp_thread(session_id: int) -> dict:
    conn = _ro(WHATSAPP_DB)
    chat = conn.execute("SELECT ZPARTNERNAME, ZCONTACTJID FROM ZWACHATSESSION WHERE Z_PK = ?", (session_id,)).fetchone()
    if not chat:
        conn.close()
        raise LookupError("No such conversation")
    rows = conn.execute("""SELECT ZTEXT, ZISFROMME, ZMESSAGEDATE, ZPUSHNAME FROM ZWAMESSAGE
        WHERE ZCHATSESSION = ? ORDER BY ZMESSAGEDATE DESC LIMIT ?""", (session_id, THREAD)).fetchall()
    conn.close()
    jid = chat["ZCONTACTJID"] or ""
    return {"title": chat["ZPARTNERNAME"] or "WhatsApp", "messages": [
        {"mine": bool(r["ZISFROMME"]), "from": "" if r["ZISFROMME"] else (r["ZPUSHNAME"] or ""), "at": _apple_time(r["ZMESSAGEDATE"]),
         "text": (r["ZTEXT"] or "").strip(), "attachment": not r["ZTEXT"]} for r in reversed(rows)],
        "reply": f"whatsapp://send?phone={jid.split('@')[0]}" if jid.endswith("@s.whatsapp.net") else ""}


def _plain(body: str) -> str:
    """An HTML email as readable text: drop styles and scripts, keep line breaks, unescape."""
    body = re.sub(r"(?is)<(style|script|head)[^>]*>.*?</\1>", "", body)
    body = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>|</li>", "\n", body)
    body = html.unescape(re.sub(r"<[^>]+>", "", body))
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", re.sub(r"[ \t\u00a0]+", " ", body)).strip()


def gmail_message(user: str, password: str, uid: str) -> dict:
    """One email's text, fetched with BODY.PEEK in a read-only mailbox: opening it here doesn't mark it read."""
    if not uid.isdigit():
        raise LookupError("No such message")
    imap = imaplib.IMAP4_SSL("imap.gmail.com", timeout=20)
    try:
        imap.login(user, password)
        imap.select("INBOX", readonly=True)
        typ, data = imap.uid("FETCH", uid, "(BODY.PEEK[])")
        if typ != "OK" or not data or not isinstance(data[0], tuple):
            raise LookupError("That email is no longer in the inbox")
        msg = email.message_from_bytes(data[0][1], policy=email.policy.default)
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    part = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if part is not None:
        text = part.get_content()
        if part.get_content_type() == "text/html":
            text = _plain(text)
    name, addr = email.utils.parseaddr(str(msg["From"] or ""))
    when = email.utils.parsedate_to_datetime(msg["Date"]) if msg["Date"] else None
    msgid = (msg["Message-ID"] or "").strip("<> ")
    return {"title": str(msg["Subject"] or "(no subject)"), "messages": [
        {"mine": False, "from": f"{name} <{addr}>" if name else addr, "at": when.isoformat() if when else None,
         "text": text.strip()[:LONGEST], "attachment": any(True for _ in msg.iter_attachments())}],
        "open": f"https://mail.google.com/mail/u/0/#search/rfc822msgid%3A{msgid}" if msgid else "https://mail.google.com/mail/u/0/#inbox"}
