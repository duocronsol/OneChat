"""Site-local dial plan foundation. No PSTN or media signaling."""
import hashlib
import re

import frappe
from frappe import _

DOCTYPE = "OneChat Extension"
MINIMUM = 2000
MAXIMUM = 8999
SIZE = MAXIMUM - MINIMUM + 1
PATTERN = re.compile(r"[2-8][0-9]{3}\Z")


def validate_number(value):
    if not isinstance(value, str) or not PATTERN.fullmatch(value):
        frappe.throw(_("Extensions must be four digits, from 2000 to 8999."))
    return value


def candidates(user):
    offset = int(hashlib.sha256(user.encode()).hexdigest()[:16], 16) % SIZE
    for i in range(SIZE):
        yield str(MINIMUM + (offset+i) % SIZE)


def lock_agent(user):
    from onechat.calling.direct_agent import registered
    if not registered(user):
        frappe.throw(_("Agent is unavailable."), frappe.PermissionError)
    # Serialize allocations and changes for the same agent; the unique
    # database constraint handles competition between different agents.
    if not frappe.db.get_value("OneChat User", {"user":user}, "name", for_update=True):
        frappe.throw(_("Agent is unavailable."), frappe.PermissionError)
    if not registered(user):
        frappe.throw(_("Agent is unavailable."), frappe.PermissionError)


def assign(user, number=None):
    if not frappe.db.table_exists(DOCTYPE):
        return None
    lock_agent(user)
    old = frappe.db.get_value(DOCTYPE, user, "extension", for_update=True)
    if old and number is None:
        return old
    if number is not None:
        number = validate_number(number)
        if old == number:
            return old
    for candidate in ([number] if number else candidates(user)):
        if frappe.db.exists(DOCTYPE, {"extension": candidate}):
            continue
        frappe.db.savepoint("onechat_extension")
        try:
            if old:
                doc = frappe.get_doc(DOCTYPE, user)
                doc.extension = candidate
                doc.save(ignore_permissions=True)
            else:
                frappe.get_doc({"doctype":DOCTYPE,"user":user,
                    "extension":candidate}).insert(ignore_permissions=True)
            return candidate
        except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
            frappe.db.rollback(save_point="onechat_extension")
            if number:
                break
    frappe.throw(_("Extension is already assigned or no numbers remain."))


def ensure_all():
    """Fresh-install/migration backfill; existing mappings never rotate."""
    if not frappe.db.table_exists(DOCTYPE):
        return 0
    from onechat.calling.direct_agent import registered
    count = 0
    for user in frappe.get_all("OneChat User",filters={"enabled":1},
                               pluck="user",order_by="name asc",limit_page_length=0):
        if registered(user):
            assign(user)
            count += 1
    return count


def ensure_agent(doc, method=None):
    if not doc.enabled or not frappe.db.table_exists(DOCTYPE) or frappe.flags.in_import:
        return
    from onechat.calling.direct_agent import registered
    if registered(doc.user):
        frappe.db.savepoint("onechat_extension_provision")
        try:
            assign(doc.user)
        except Exception:
            frappe.db.rollback(save_point="onechat_extension_provision")
            frappe.log_error(title="OneChat extension provisioning", message="Automatic extension allocation failed; check migration diagnostics.")


def remove_agent(doc, method=None):
    # Explicit removal of an agent releases its registry row. Disabling an
    # agent retains the extension; it is hidden from the directory.
    if frappe.db.table_exists(DOCTYPE) and frappe.db.exists(DOCTYPE, doc.user):
        frappe.delete_doc(DOCTYPE, doc.user, ignore_permissions=True)


def guard():
    from onechat.workspace.session import require_app_user
    require_app_user()
    from onechat.calling.direct_agent import registered
    if frappe.session.user != "Administrator" and not registered(frappe.session.user):
        frappe.throw(_("Agent is unavailable."), frappe.PermissionError)


@frappe.whitelist(methods=["GET", "POST"])
def directory():
    guard()
    from onechat.calling.direct_agent import registered
    from onechat.workspace.session import is_admin
    if not frappe.db.table_exists(DOCTYPE) or not frappe.db.has_column(DOCTYPE,"internal_dnd"):
        return {"rows":[], "admin":False, "calling_ready":False}
    from onechat.calling.call_presence import busy_states, presence
    busy = busy_states()
    admin=is_admin()
    from onechat.calling.internal_waiting import enabled as waiting_enabled
    waiting=waiting_enabled()
    external_ready=frappe.db.has_column(DOCTYPE,"external_dialable")
    rows = []
    for row in frappe.get_all("OneChat User",filters={"enabled":1},
            fields=["user","full_name","availability"],order_by="full_name asc",
            limit_page_length=0):
        if not registered(row.user):
            continue
        fields=frappe.db.get_value(DOCTYPE,row.user,["extension","internal_dnd",*(["external_dialable"] if admin and external_ready else [])],as_dict=True)
        dnd=bool(fields and fields.internal_dnd)
        number=fields.extension if fields else None
        rows.append({"user":row.user,"name":row.full_name or row.user,
                     "extension":number,"availability":row.availability,
                     "call_presence":presence(row.availability,dnd,row.user in busy),
                     "call_detail":busy.get(row.user),
                     "can_wait":bool(waiting and not dnd and row.availability=="Available" and busy.get(row.user) in ("On call","On hold")),
                     "self":row.user==frappe.session.user,
                     **({"internal_dnd":dnd} if row.user==frappe.session.user else {}),
                     **({"external_dialable":bool(fields and fields.get("external_dialable"))} if admin and external_ready else {})})
    from onechat.calling.internal_signal import ready
    return {"rows":rows,"admin":admin,"external_dialable_supported":bool(admin and external_ready),"calling_ready":bool(ready() and registered(frappe.session.user))}


@frappe.whitelist(methods=["POST"])
def set_extension(user: str, extension: str):
    from onechat.workspace.session import require_admin
    require_admin()
    return {"extension":assign(user, validate_number(extension))}


@frappe.whitelist(methods=["POST"])
def set_internal_dnd(enabled):
    """Agent's own incoming internal calls only. Does not change inbox/WhatsApp availability."""
    from onechat.calling.call_presence import parse_flag
    from onechat.calling.reservations import lock_user
    guard()
    user=frappe.session.user
    try:
        value=parse_flag(enabled)
    except ValueError:
        frappe.throw(_("Choose a valid Do Not Disturb setting."))
    lock_user(user)
    lock_agent(user)
    doc=frappe.get_doc(DOCTYPE,user,for_update=True)
    if bool(doc.internal_dnd)!=value:
        doc.internal_dnd=int(value)
        doc.save(ignore_permissions=True)
    return {"internal_dnd":bool(doc.internal_dnd)}

@frappe.whitelist(methods=["POST"])
def set_external_dialable(user:str, enabled):
    from onechat.workspace.session import require_admin
    from onechat.calling.call_presence import parse_flag
    require_admin()
    try:
        value=parse_flag(enabled)
    except ValueError:
        frappe.throw(_("Choose a valid external extension setting."))
    if not frappe.db.has_column(DOCTYPE,"external_dialable"):
        frappe.throw(_("External extension routing requires a site update."))
    lock_agent(user)
    doc=frappe.get_doc(DOCTYPE,user,for_update=True)
    if bool(doc.external_dialable)!=value:
        doc.external_dialable=int(value)
        doc.save(ignore_permissions=True)
    return {"external_dialable":bool(doc.external_dialable)}


def external_target(extension):
    """Trusted IVR-only resolver; do not expose an unauthenticated lookup API."""
    if not isinstance(extension,str) or not PATTERN.fullmatch(extension):
        return None
    if not frappe.db.table_exists(DOCTYPE) or not frappe.db.has_column(DOCTYPE,"external_dialable"):
        return None
    return frappe.db.get_value(DOCTYPE,{"extension":extension,"external_dialable":1},"user",for_update=True)
