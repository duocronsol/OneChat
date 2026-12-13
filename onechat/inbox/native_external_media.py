"""First-party native external file operations.

No new public file route, arbitrary URL, anonymous upload or permission bypass.
These operations are disabled unless explicitly enabled on a qualified site.
"""
import base64
import hashlib

import frappe
from frappe import _
from frappe.utils.file_manager import save_file

from onechat.collaboration import media_policy
from onechat.inbox import accounts, contact_accounts, conversations
from onechat.inbox import native_external_media_policy as policy
from onechat.workspace import numbers
from onechat.workspace.session import can_read, require, require_app_user

CONTACT = "OneChat Contact"
MESSAGE = "OneChat Message"


def enabled():
    return frappe.conf.get("onechat_native_external_media") is True


@frappe.whitelist(methods=["POST"])
def capability():
    require_app_user()
    return {"enabled": bool(enabled() and can_read(MESSAGE))}


def guard(contact, ptype):
    require_app_user()
    if not enabled():
        frappe.throw(_("Native external attachments are unavailable."), frappe.PermissionError)
    require(MESSAGE, ptype)
    conversations.check_visible(contact)


def scoped_message(contact, name):
    if not isinstance(name, str) or not 1 <= len(name) <= 140:
        frappe.throw(_("Attachment is unavailable."), frappe.PermissionError)
    rows = frappe.get_list(
        MESSAGE, filters={"name": name, "whatsapp_contact": contact},
        fields=["name", "whatsapp_account", "attach", "message_id"],
        limit_page_length=1,
    )
    if not rows or rows[0].whatsapp_account in (set(numbers.hidden()) | accounts.blocked()):
        frappe.throw(_("Attachment is unavailable."), frappe.PermissionError)
    return rows[0]


def reserve_attempt(contact, nonce):
    # A best-effort one-day duplicate submission fence, including uncertain
    # provider outcomes. A cache restart can lose this fence; never auto-retry
    # external sends from the client. No content or credentials in the key.
    identity = frappe.as_json([frappe.local.site, frappe.session.user, contact, nonce])
    key = "onechat:native-media:" + hashlib.sha256(identity.encode()).hexdigest()
    cache = frappe.cache()
    if not cache.set(cache.make_key(key), "1", nx=True, ex=86400):
        frappe.throw(_("This attachment attempt was already submitted. Refresh the conversation."))


@frappe.whitelist(methods=["POST"])
def send(contact: str, filename: str, encoded: str, nonce: str, caption="", voice_note=0, reply_to=None):
    guard(contact, "create")
    if frappe.db.get_value(CONTACT, contact, "channel") not in (None, "", "WhatsApp"):
        frappe.throw(_("Native external upload currently supports WhatsApp only."))
    try:
        policy.request_nonce(nonce)
        if voice_note not in (0, 1, False, True, "0", "1"):
            raise ValueError("Invalid voice note.")
        item, kind = policy.prepare(filename, encoded, caption, int(voice_note) == 1)
    except ValueError as exc:
        frappe.throw(str(exc))
    hidden = set(numbers.hidden()) | accounts.blocked()
    # Reuse the existing reply-account selection and 24-hour checks before
    # writing a private File or contacting the provider.
    account = accounts.pick(contact, contact_accounts.reply_account(contact, sorted(hidden)))
    if account in hidden:
        frappe.throw(_("Sending account is unavailable."), frappe.PermissionError)
    accounts.require_whatsapp(account)
    contact_accounts.require_window(contact, account)
    if reply_to:
        quoted = scoped_message(contact, reply_to)
        if quoted.whatsapp_account != account or not quoted.message_id:
            frappe.throw(_("Quoted message belongs to another sending account."))
    reserve_attempt(contact, nonce)
    saved = save_file(item["filename"], base64.b64decode(item["payload"]), CONTACT, contact, is_private=1)
    if not saved.is_private or not policy.local_attachment_path(saved.file_url) or not saved.file_url.startswith("/private/files/"):
        frappe.throw(_("The attachment could not be stored privately."))
    return conversations.send(contact=contact, message=caption.strip(), attach=saved.file_url,
        content_type=kind, reply_to=reply_to, account=account)


@frappe.whitelist(methods=["POST"])
def fetch(contact: str, name: str, max_bytes: int = media_policy.MAX_BYTES):
    guard(contact, "read")
    message = scoped_message(contact, name)
    try:
        limit = policy.mobile_limit(max_bytes)
    except ValueError as exc:
        frappe.throw(str(exc))
    if not policy.local_attachment_path(message.attach):
        frappe.throw(_("Open this attachment in the existing workspace."))
    # Only an actual File tied to this exact message or its visible contact
    # can be opened. Never accept a file URL, filename or file ID from a caller.
    rows = frappe.get_all("File", filters={"file_url": message.attach},
        fields=["name", "attached_to_doctype", "attached_to_name"], limit_page_length=100)
    match = next((row for row in rows if (row.attached_to_doctype, row.attached_to_name)
        in ((MESSAGE, name), (CONTACT, contact))), None)
    if not match:
        frappe.throw(_("Open this attachment in the existing workspace."))
    file = frappe.get_doc("File", match.name)
    file.check_permission("read")
    if not isinstance(file.file_size, int) or not 0 < file.file_size <= limit:
        frappe.throw(_("Attachment exceeds the mobile viewing limit."))
    try:
        content = file.get_content(encodings=[])
    except TypeError:
        content = file.get_content()
    if isinstance(content, str):
        content = content.encode()
    if not isinstance(content, bytes) or len(content) != file.file_size or len(content) > limit:
        frappe.throw(_("Attachment content could not be verified."))
    try:
        item = media_policy.validate(file.file_name, base64.b64encode(content).decode("ascii"))
    except ValueError:
        frappe.throw(_("Open this attachment in the existing workspace."))
    # No File URL or internal storage location crosses the native bridge.
    return {k: item[k] for k in ("filename", "mime", "size_bytes", "voice_note", "payload")}
