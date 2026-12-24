"""Exact, issue-scoped WhatsApp destination for a manual call invitation.

An explicitly authorized issue identifies its own contact; uniqueness of a
phone across CRM records is not evidence of issue ownership. Generic inbound
calls still require a unique contact. Only the authenticated invitation token
and its sent message may resolve a duplicate on a customer callback.
"""
import re

import frappe


def contact_number(account, contact):
    """Return the exact active primary-account number, not a guessed match."""
    if not account or not contact:
        return None
    doctype = "OneChat Contact"
    row = frappe.db.get_value(doctype, contact,
        ["wa_number", "channel", "whatsapp_account", "disable", "opted_out"], as_dict=True)
    if (not row or row.disable or row.opted_out or row.channel != "WhatsApp"
        or row.whatsapp_account != account or not re.fullmatch(r"[0-9]{7,15}", row.wa_number or "")):
        return None
    # Consent belongs to the actual number/account, even if duplicate CRM
    # records disagree. Never send an invitation by selecting a non-opted-out
    # duplicate in preference to an opted-out record for that same endpoint.
    if frappe.db.exists(doctype, {"wa_number": row.wa_number, "channel": "WhatsApp",
        "whatsapp_account": account, "opted_out": 1}):
        return None
    return row.wa_number
