"""Public client discovery for the official native OneChat application."""
import frappe
from onechat import __version__

SOFTWARE_ID = "com.duocron.onechat"
REDIRECT = "duocron-onechat://oauth"
ROLES = {"OneChat Agent", "OneChat Admin", "OneChat Manager", "System Manager"}


def valid_client(doc):
    return (
        doc.software_id == SOFTWARE_ID
        and doc.client_id == doc.name
        and doc.token_endpoint_auth_method == "None"
        and doc.grant_type == "Authorization Code"
        and doc.response_type == "Code"
        and doc.default_redirect_uri == REDIRECT
        and (doc.redirect_uris or "").split() == [REDIRECT]
        and set((doc.scopes or "").split()) == {"all"}
        and {row.role for row in doc.allowed_roles} == ROLES
        and not doc.skip_authorization
    )


def existing():
    names = frappe.get_all("OAuth Client", filters={"software_id": SOFTWARE_ID}, pluck="name", limit_page_length=2)
    if len(names) != 1:
        return None
    doc = frappe.get_doc("OAuth Client", names[0])
    return doc if valid_client(doc) else None


def ensure():
    """Install/migrate only. Never register a client from a public request."""
    if not frappe.db.exists("DocType", "OAuth Client"):
        return False
    if frappe.db.exists("OAuth Client", {"software_id": SOFTWARE_ID}):
        return existing() is not None
    if not all(frappe.db.exists("Role", role) for role in ROLES):
        return False
    doc = frappe.get_doc({
        "doctype": "OAuth Client",
        "app_name": "OneChat Mobile",
        "software_id": SOFTWARE_ID,
        "software_version": "1.0.0",
        "default_redirect_uri": REDIRECT,
        "redirect_uris": REDIRECT,
        "grant_type": "Authorization Code",
        "response_type": "Code",
        "token_endpoint_auth_method": "None",
        "scopes": "all",
        "skip_authorization": 0,
        "allowed_roles": [{"role": role} for role in sorted(ROLES)],
    })
    doc.insert(ignore_permissions=True)
    return valid_client(doc)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def discover():
    """Only public metadata; no account information or credentials."""
    doc = existing()
    frappe.local.response_headers["Cache-Control"] = "no-store"
    return {
        "protocol": 1,
        "app_version": __version__,
        "ready": doc is not None,
        "client_id": doc.name if doc else None,
        "redirect_uri": REDIRECT,
    }
