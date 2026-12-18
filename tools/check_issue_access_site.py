"""Exercise actual permission hooks, list queries and issue-owner boundaries."""

import secrets
from unittest.mock import patch

import frappe
from check_isolated_security_site import SITE, fixture_agents, insert

from onechat.inbox import conversations, visibility
from onechat.inbox import issue_security as sec
from onechat.inbox import issue_store as s


def deny(fn):
	try:
		fn()
	except frappe.PermissionError:
		return
	raise AssertionError("Expected denial")


def run():
	assert frappe.local.site == SITE and frappe.session.user == "Administrator"
	assert not frappe.db.count("OneChat User")
	try:
		fixture_agents()
		a, b, c = visibility.app_users()[:3]
		tag = "access-" + secrets.token_hex(8)
		account = insert(
			"OneChat Account", tag, account_name=tag, status="Active", channel="WhatsApp", phone_id=tag
		)
		contact = insert(
			s.CONTACT,
			tag,
			contact_name="Shared customer",
			whatsapp_account=account,
			channel="WhatsApp",
			disable=0,
			assigned_to=a,
		)
		legacy = insert(
			s.CONTACT,
			tag + "-legacy",
			contact_name="Legacy customer",
			whatsapp_account=account,
			channel="WhatsApp",
			disable=0,
			assigned_to=a,
		)
		with (
			patch.object(s.numbers, "hidden", return_value=[]),
			patch.object(s.accounts, "blocked", return_value=set()),
			patch.object(frappe, "publish_realtime"),
		):
			one = s.create(contact, account, "Billing", assigned_to=a)
			two = s.create(contact, account, "Support", assigned_to=b)

			def msg(suffix, ct, key=None, state="Unrouted"):
				return insert(
					s.MESSAGE,
					tag + suffix,
					whatsapp_contact=ct,
					whatsapp_account=account,
					type="Incoming",
					content_type="text",
					message="Synthetic " + suffix,
					issue_conversation=key,
					issue_route_state=state,
				)

			m1 = msg("-billing", contact, one.name, "Linked")
			m2 = msg("-support", contact, two.name, "Linked")
			m3 = msg("-review", contact, None, "Review")
			old = msg("-legacy", legacy)
			orphan = msg("-orphan", contact)
			corrupt = msg("-mismatch", contact, one.name, "Linked")
			frappe.db.set_value(
				s.MESSAGE, corrupt, "whatsapp_account", "wrong-account", update_modified=False
			)
			note = insert(
				"OneChat Note",
				tag + "-note",
				reference_doctype=s.CONTACT,
				reference_docname=contact,
				title="Billing",
				content="Private",
				issue_conversation=one.name,
			)
			f = insert(
				"File",
				tag + "-file",
				file_name="synthetic.txt",
				file_url="/private/files/synthetic-" + tag + ".txt",
				is_private=1,
				attached_to_doctype=s.MESSAGE,
				attached_to_name=m1,
				owner=b,
			)
			ambiguous = insert(
				"File",
				tag + "-oldfile",
				file_name="old.txt",
				file_url="/private/files/old-" + tag + ".txt",
				is_private=1,
				attached_to_doctype=s.CONTACT,
				attached_to_name=contact,
				owner=a,
			)
			assert sec.ready() and sec.managed(contact) and not sec.managed(legacy)
			legacy_outbound = frappe.get_doc(
				{
					"doctype": s.MESSAGE,
					"name": tag + "-legacy-outbound",
					"type": "Outgoing",
					"content_type": "text",
					"message": "This must not be sent through a legacy writer",
					"to": "+15555550123",
					"whatsapp_contact": contact,
					"whatsapp_account": account,
					"reference_doctype": s.CONTACT,
					"reference_name": contact,
				}
			)
			deny(lambda: legacy_outbound.insert(ignore_permissions=True))
			frappe.clear_cache()
			frappe.set_user(a)
			assert visibility.can_see(legacy) and not visibility.can_see(contact)
			deny(lambda: conversations.messages(contact))
			assert set(
				frappe.get_list(
					s.MESSAGE, filters={"name": ["in", [m1, m2, m3, old, orphan, corrupt]]}, pluck="name"
				)
			) == {m1, old}
			assert frappe.get_doc(s.MESSAGE, m1).has_permission("read")
			assert not frappe.get_doc(s.MESSAGE, m2).has_permission("read")
			assert not frappe.get_doc(s.MESSAGE, m3).has_permission("read")
			assert not frappe.get_doc(s.MESSAGE, corrupt).has_permission("read")
			assert set(
				frappe.get_list(s.ISSUE, filters={"name": ["in", [one.name, two.name]]}, pluck="name")
			) == {one.name}
			note_doc = frappe.get_doc("OneChat Note", note)
			assert sec.note_scope(note_doc, a, "read") is True
			assert note_doc.has_permission("read")
			assert sec.file_scope(frappe.get_doc("File", f), a, "read")
			assert not sec.file_scope(frappe.get_doc("File", ambiguous), a, "read")
			frappe.set_user(b)
			assert set(
				frappe.get_list(
					s.MESSAGE, filters={"name": ["in", [m1, m2, m3, old, orphan, corrupt]]}, pluck="name"
				)
			) == {m2}
			assert not frappe.get_doc("OneChat Note", note).has_permission("read")
			assert not sec.file_permission(frappe.get_doc("File", f), "read", b)
			assert not frappe.get_doc("File", f).has_permission("read")
			deny(lambda: sec.prevent_share(frappe._dict(share_doctype="File", share_name=f)))
			deny(lambda: sec.prevent_share(frappe._dict(share_doctype=s.MESSAGE, share_name=m1)))
			from onechat.inbox import issue_workspace as api

			assert {r["name"] for r in api.list_issues()["rows"]} == {two.name}
			assert {r.name for r in api.thread(two.name)["messages"]} == {m2}
			deny(lambda: api.thread(one.name))
			assert api.can_alert(two.name) and not api.can_alert(one.name)
			assert f not in frappe.get_list("File", filters={"name": f}, pluck="name")
			frappe.set_user("Administrator")
			# An old explicit share can override Frappe controller denial.
			# Inventory it before activation; do not silently destroy legacy shares.
			insert("DocShare", tag + "-share", share_doctype=s.MESSAGE, share_name=m1, user=b, read=1)
			assert sec.cutover_inventory()["scoped_shares"] == 1
			frappe.db.delete("DocShare", {"name": tag + "-share"})
			s.set_owner(one.name, "Administrator", c)
			frappe.set_user(a)
			assert not frappe.get_doc(s.MESSAGE, m1).has_permission("read")
			frappe.set_user(c)
			assert frappe.get_doc(s.MESSAGE, m1).has_permission("read")
			frappe.set_user("Administrator")
			from onechat.inbox import issue_selector as selector

			for i in range(9):
				s.create(contact, account, "Additional issue " + str(i), assigned_to=c)
			pending = msg("-select", contact, None, "Review")
			page = selector.offer(contact, account, pending)
			assert len(page["choices"]) == 9 and page["page"] == 1
			nxt = next(x["id"] for x in page["choices"] if x["title"] == "More conversations")
			next_page = selector.consume(contact, account, nxt)
			assert next_page["action"] == "page" and next_page["page"] == 2
			deny(lambda: selector.consume(contact, account, nxt))
			deny(lambda: selector.consume(contact, account, page["choices"][0]["id"]))
			prev = next(x["id"] for x in next_page["choices"] if x["title"] == "Previous conversations")
			first_page = selector.consume(contact, account, prev)
			assert first_page["page"] == 1
			new_token = next(x["id"] for x in first_page["choices"] if x["title"] == "Start new conversation")
			result = selector.consume(contact, account, new_token)
			assert result["action"] == "create"
			assert frappe.db.get_value(s.MESSAGE, pending, "issue_conversation") == result["issue"]
			print(
				"Paginated selector, one-use navigation, stale sibling denial and new issue from selection PASS"
			)
			import json

			from onechat.inbox import issue_ingress as ingress

			continued = msg("-continued", contact)
			assert ingress.route(continued, contact, account)["issue"] == result["issue"]
			# A fresh uncorrelated conversation must not inherit the previous selection.
			selector.clear_selection(contact, account)
			inbound = msg("-incoming", contact)
			result = ingress.route(inbound, contact, account)
			assert result["action"] == "menu" and len(result["menu"]["options"]) <= 10
			choice = next(x for x in result["menu"]["options"] if x["title"] == "Start new conversation")
			callback = msg("-callback", contact)
			frappe.db.set_value(
				s.MESSAGE,
				callback,
				{"content_type": "button", "buttons": json.dumps({"reply_id": choice["id"]})},
				update_modified=False,
			)
			accepted = ingress.route(callback, contact, account)
			assert accepted["action"] == "create"
			assert frappe.db.get_value(s.MESSAGE, inbound, "issue_conversation") == accepted["issue"]
			assert frappe.db.get_value(s.MESSAGE, callback, "issue_route_state") == "Control"
			assert ingress.route(callback, contact, account)["reason"] == "already_handled"
			replay = msg("-replay", contact)
			frappe.db.set_value(
				s.MESSAGE,
				replay,
				{"content_type": "button", "buttons": json.dumps({"reply_id": choice["id"]})},
				update_modified=False,
			)
			assert ingress.route(replay, contact, account)["reason"] == "invalid_or_expired_choice"
			assert frappe.db.get_value(s.MESSAGE, replay, "issue_route_state") == "Control"
			frappe.db.set_value(s.MESSAGE, m2, "message_id", tag + "-provider-id", update_modified=False)
			reaction = msg("-reaction", contact)
			frappe.db.set_value(
				s.MESSAGE,
				reaction,
				{"content_type": "reaction", "reply_to_message_id": tag + "-provider-id"},
				update_modified=False,
			)
			count = frappe.db.get_value(s.ISSUE, two.name, "issue_unread_count")
			assert ingress.route(reaction, contact, account) == {"action": "reaction", "issue": two.name}
			assert frappe.db.get_value(s.ISSUE, two.name, "issue_unread_count") == count
			print(
				"Private provider ingress adapter: ambiguous menu, control callback, replay denial and reaction scope PASS"
			)
			print(
				"Actual Frappe issue/message/note/file list and document hooks, legacy fencing, uploader denial and reassignment PASS"
			)
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_cache()
	assert not frappe.db.count("OneChat User")
