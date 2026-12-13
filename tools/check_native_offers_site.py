"""Synthetic direct-call redirect/native claim integration; never uses providers."""

import secrets
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from check_isolated_security_site import SITE, fixture_agents, insert
from frappe.utils import add_to_date, now_datetime

from onechat.calling import agent, ledger, native_offers, queue_redirect, reservations
from onechat.inbox import visibility


def rejects(fn):
	try:
		fn()
	except (frappe.PermissionError, frappe.ValidationError):
		return
	raise AssertionError("Expected call denial")


def use(user, browser="first"):
	frappe.set_user(user)
	sid = "synthetic-" + browser
	frappe.local.session.sid = sid
	frappe.local.request = SimpleNamespace(cookies={"sid": sid})


def run():
	assert frappe.local.site == SITE
	assert set(frappe.get_installed_apps()) == {"frappe", "onechat"}
	assert frappe.session.user == "Administrator"
	assert not frappe.db.count("OneChat User")
	assert not frappe.conf.get("onechat_native_offer_pilot")
	assert queue_redirect.ready()
	tables = ("User", "OneChat User", "OneChat Account", "OneChat Contact", ledger.CALL)
	before = {dt: frappe.db.count(dt) for dt in tables}
	tag = "native-" + secrets.token_hex(6)
	token, wrong = secrets.token_hex(32), secrets.token_hex(32)
	now = now_datetime()
	original, second = secrets.token_hex(32), secrets.token_hex(32)
	try:
		fixture_agents()
		first, target, other = visibility.app_users()[:3]
		account = insert(
			"OneChat Account",
			tag,
			account_name=tag,
			channel="WhatsApp",
			status="Active",
			phone_id="123456789",
			voice_enabled=1,
			voice_reservation=1,
		)
		for index, name in enumerate((original, second)):
			contact = insert(
				"OneChat Contact",
				f"{tag}-{index}",
				contact_name="Fixture",
				whatsapp_account=account,
				channel="WhatsApp",
				disable=0,
			)
			insert(
				ledger.CALL,
				name,
				call_key=name,
				account=account,
				call_id=f"{tag}-{index}",
				phone_id="123456789",
				peer=f"fixture-{index}",
				contact=contact,
				status="Connected" if index == 0 else "Queued",
				agent=first if index == 0 else None,
				queue_user=None if index == 0 else first,
				queue_since=now,
				answer_deadline=add_to_date(now, seconds=120),
				queue_source="IVR",
				started_at=now,
				prepared=1,
				provider_accepted=1,
			)
		frappe.local.onechat_visibility_mode = visibility.ALL
		frappe.local.onechat_account_teams = {}
		with ExitStack() as stack:
			for path in (
				"onechat.calling.notify.incoming",
				"frappe.publish_realtime",
				"onechat.calling.flow_assignment.schedule",
			):
				stack.enter_context(patch(path))
			provider = stack.enter_context(patch.object(agent, "send"))
			media = stack.enter_context(
				patch.object(agent, "control", return_value={"sdp": "v=0", "ok": True})
			)
			use(first)
			rejects(lambda: native_offers.discover(token))
			stack.enter_context(
				patch.dict(
					frappe.conf,
					{
						"onechat_native_offer_pilot": True,
						"encryption_key": frappe.conf.encryption_key or "s" * 44,
					},
				)
			)
			assert not native_offers.discover(token)["offers"]
			assert queue_redirect.redirect(second, "agent", target)["ok"]
			assert frappe.db.get_value(ledger.CALL, original, "status") == "Connected"
			assert not native_offers.discover(token)["offers"]
			use(other)
			assert not native_offers.discover(token)["offers"]
			use(target)
			(row,) = native_offers.discover(token)["offers"]
			assert set(row) == {"id", "proof"} and row["id"] == second
			rejects(lambda: native_offers.claim(wrong, second, row["proof"]))
			use(target, "new-session")
			rejects(lambda: native_offers.claim(token, second, row["proof"]))
			use(target)
			with patch.object(native_offers.time, "time", return_value=int(row["proof"].split(".")[0]) + 1):
				rejects(lambda: native_offers.claim(token, second, row["proof"]))
			browser = reservations.reserve(second)
			rejects(lambda: native_offers.claim(token, second, row["proof"]))
			assert reservations.cancel(second, browser["token"])["ok"]
			(row,) = native_offers.discover(token)["offers"]
			lease = native_offers.claim(token, second, row["proof"])
			assert lease["required"]
			rejects(lambda: reservations.reserve(second))
			rejects(lambda: native_offers.claim(token, second, row["proof"]))
			rejects(lambda: agent.answer(second, "v=0", lease["token"], wrong))
			media.assert_not_called()
			outcome = agent.answer(second, "v=0", lease["token"], token)
			assert outcome["call"]["status"] == "Connected"
			assert frappe.db.get_value(ledger.CALL, original, "status") == "Connected"
			assert not native_offers.discover(token)["offers"]
			provider.assert_not_called()
			assert {call.args[0].name for call in media.call_args_list} == {second}
			print("direct_redirect_bound_offer_one_winner_two_connected_legs PASS")
	finally:
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.rollback()
	assert all(frappe.db.count(dt) == count for dt, count in before.items())
	print("synthetic_call_and_session_data_rolled_back PASS")
