"""Authorized site checks after the extension schema and initial allocation.

Existing numbers remain unchanged; edit/duplicate tests are rolled back.
No real calls, user deletion, or provider traffic.
"""
import frappe
from onechat.calling import extensions as e
from onechat.calling.direct_agent import registered
from onechat.workspace.session import is_admin


def execute():
    assert frappe.session.user == "Administrator"
    rows = e.directory()["rows"]
    expected = {u for u in frappe.get_all("OneChat User", filters={"enabled": 1},
                pluck="user", limit_page_length=0) if registered(u)}
    assert {r["user"] for r in rows} == expected
    assert all(e.PATTERN.fullmatch(r["extension"]) for r in rows)
    assert len({r["extension"] for r in rows}) == len(rows)
    assert e.ensure_all() == len(rows)
    assert e.directory()["rows"] == rows
    print("stable_unique_extensions", len(rows))
    try:
        if len(rows) >= 2:
            first, second = rows[:2]
            try:
                e.set_extension(first["user"], second["extension"])
            except frappe.ValidationError:
                pass
            else:
                raise AssertionError("Duplicate extension accepted")
            assert frappe.db.get_value(e.DOCTYPE, first["user"], "extension") == first["extension"]
            used = set(frappe.get_all(e.DOCTYPE, pluck="extension", limit_page_length=0))
            free = next(n for n in e.candidates(first["user"]) if n not in used)
            assert e.set_extension(first["user"], free)["extension"] == free
            assert frappe.db.get_value(e.DOCTYPE, first["user"], "extension") == free
            print("admin_edit_and_collision_check", True)
        ordinary = next((r["user"] for r in rows if not is_admin(r["user"])), None)
        if ordinary:
            frappe.set_user(ordinary)
            assert not e.directory()["admin"]
            assert sum(r["self"] for r in e.directory()["rows"]) == 1
            assert not frappe.has_permission(e.DOCTYPE, "write")
            try:
                e.set_extension(ordinary, "2000")
            except frappe.PermissionError:
                pass
            else:
                raise AssertionError("Non-admin edit accepted")
            print("non_admin_edit_denied", True)
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert e.directory()["rows"] == rows
    print("temporary_edits_rolled_back", True)
