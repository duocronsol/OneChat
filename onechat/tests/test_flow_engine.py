import json
from unittest.mock import MagicMock, patch

import frappe

from onechat.automation import engine, steps
from onechat.tests.compat import UnitTestCase


def node(node_id, kind, **config):
	return {
		"id": node_id,
		"type": "custom",
		"position": {"x": 0, "y": 0},
		"data": {"nodeType": kind, "config": config},
	}


def edge(source, target, handle=None):
	return {"id": f"{source}-{target}-{handle}", "source": source, "target": target, "sourceHandle": handle}


MENU = {
	"nodes": [
		node("start", "manual_trigger"),
		node("hello", "send_message", text="Hi {{first_name}}!"),
		node(
			"menu",
			"send_buttons",
			text="How can we help?",
			buttons=[{"id": "order", "title": "Track order"}, {"id": "human", "title": "Talk to us"}],
		),
		node(
			"ask", "ask_question", text="What is your order number?", save_as="order_no", answer_type="number"
		),
		node("thanks", "send_message", text="Looking up order {{answers.order_no}}"),
		node("handover", "handover", text="Connecting you to the team"),
	],
	"edges": [
		edge("start", "hello"),
		edge("hello", "menu"),
		edge("menu", "ask", "order"),
		edge("menu", "handover", "human"),
		edge("ask", "thanks", "answered"),
	],
}


class TestGraph(UnitTestCase):
	def test_trigger_and_handles(self):
		graph = engine.Graph(json.dumps(MENU))

		self.assertEqual(graph.trigger(), "start")
		self.assertEqual(graph.following("menu", "order", None), ["ask"])
		self.assertEqual(graph.following("menu", "other", None), [])
		self.assertTrue(graph.has_output("menu", "human"))


class TestSimulation(UnitTestCase):
	def run_chat(self, *replies):
		result = engine.simulate(json.dumps(MENU))
		transcript = [result]
		for reply in replies:
			result = engine.simulate(json.dumps(MENU), result["state"], reply)
			transcript.append(result)
		return transcript

	def texts(self, result):
		return [message["text"] for message in result["messages"]]

	def test_greets_and_waits_on_buttons(self):
		first = self.run_chat()[0]

		self.assertEqual(self.texts(first), ["Hi Test!", "How can we help?"])
		self.assertEqual(first["waiting"], {"node": "menu", "kind": "Reply"})
		self.assertEqual(
			[option["title"] for option in first["messages"][1]["options"]], ["Track order", "Talk to us"]
		)

	def test_button_branch_question_and_answer(self):
		chat = self.run_chat({"type": "button", "text": "Track order", "reply_id": "order"}, {"text": "4521"})

		self.assertEqual(self.texts(chat[1]), ["What is your order number?"])
		self.assertEqual(self.texts(chat[2]), ["Looking up order 4521"])
		self.assertTrue(chat[2]["done"])

	def test_typed_title_picks_the_button(self):
		chat = self.run_chat({"text": "talk to us"})

		self.assertEqual(self.texts(chat[1])[0], "Connecting you to the team")
		self.assertTrue(chat[1]["done"])

	def test_invalid_answer_is_retried(self):
		chat = self.run_chat(
			{"reply_id": "order", "type": "button", "text": "Track order"}, {"text": "not a number"}
		)

		self.assertFalse(chat[2]["done"])
		self.assertEqual(chat[2]["waiting"]["node"], "ask")

	def test_unknown_reply_nudges_then_waits(self):
		chat = self.run_chat({"text": "hello?"})

		self.assertFalse(chat[1]["done"])
		self.assertEqual(chat[1]["messages"][-1]["text"], "How can we help?")

	def test_loop_guard(self):
		graph = {
			"nodes": [
				node("start", "manual_trigger"),
				node("a", "set_variable", variables={}),
				node("b", "set_variable", variables={}),
			],
			"edges": [edge("start", "a"), edge("a", "b"), edge("b", "a")],
		}

		result = engine.simulate(json.dumps(graph))

		self.assertTrue(result["done"])
		self.assertEqual(result["messages"][-1]["from"], "error")

	def test_side_effects_are_described_not_run(self):
		graph = {
			"nodes": [node("start", "manual_trigger"), node("label", "add_label", label="VIP")],
			"edges": [edge("start", "label")],
		}
		result = engine.simulate(json.dumps(graph))

		self.assertEqual(result["messages"], [{"from": "system", "text": "Add the label VIP"}])
		self.assertTrue(result["done"])

	def test_order_flow_sees_the_order_and_routes_on_the_result(self):
		graph = {
			"nodes": [
				node("start", "order_placed"),
				node("order", "create_sales_order", save_as="order"),
				node("ok", "send_message", text="{{order.count}} items, total {{records.order.grand_total}}"),
				node("none", "send_message", text="No items"),
				node("submit", "submit_record", doctype="Sales Order", name="{{records.order.name}}"),
			],
			"edges": [
				edge("start", "order"),
				edge("order", "ok", "done"),
				edge("order", "none", "no_items"),
				edge("ok", "submit"),
			],
		}
		result = engine.simulate(json.dumps(graph))

		self.assertEqual(
			self.texts(result),
			[
				"Create a Sales Order for this WhatsApp order",
				"2 items, total 900",
				"Submit Sales Order (test)",
			],
		)
		self.assertTrue(result["done"])

	def test_record_steps_follow_the_type_saved_by_an_earlier_step(self):
		graph = {
			"nodes": [
				node("start", "order_placed"),
				node("quote", "create_from_order", doctype="Quotation", save_as="order"),
				node("submit", "submit_record", same_as_record=1, name="{{records.order.name}}"),
				node(
					"make",
					"make_record",
					same_as_record=1,
					doctype="Sales Order",
					name="{{records.order.name}}",
				),
			],
			"edges": [
				edge("start", "quote"),
				edge("quote", "submit", "done"),
				edge("submit", "make", "done"),
			],
		}
		result = engine.simulate(json.dumps(graph))

		self.assertEqual(
			self.texts(result),
			[
				"Create a Quotation for this WhatsApp order",
				"Submit Quotation (test)",
				"Make a Sales Order from Quotation (test)",
			],
		)


class TestAdvancedSteps(UnitTestCase):
	def test_values_emails_and_deletes_are_described_in_test_chat(self):
		graph = {
			"nodes": [
				node("start", "manual_trigger"),
				node(
					"keep", "set_variable", variables={"slot": "Evening", "who": "context.contact.first_name"}
				),
				node("say", "send_message", text="{{vars.who}}, delivery in the {{vars.slot}}"),
				node("mail", "send_email", to="team@example.com", subject="Slot {{vars.slot}}", message="Hi"),
				node("drop", "submit_record", action="delete", doctype="Sales Order", name="SO-1"),
			],
			"edges": [edge("start", "keep"), edge("keep", "say"), edge("say", "mail"), edge("mail", "drop")],
		}
		result = engine.simulate(json.dumps(graph))

		self.assertEqual(
			[message["text"] for message in result["messages"]],
			[
				"Test, delivery in the Evening",
				"Email team@example.com: Slot Evening",
				"Delete Sales Order SO-1",
			],
		)
		self.assertTrue(result["done"])

	def test_addresses_split_on_commas_and_spaces(self):
		self.assertEqual(steps.addresses("a@x.com, b@x.com;c@x.com"), ["a@x.com", "b@x.com", "c@x.com"])


class TestSummaries(UnitTestCase):
	def test_filter_values_understand_operators(self):
		self.assertEqual(steps.filter_value("> 0"), [">", "0"])
		self.assertEqual(steps.filter_value("!= Paid"), ["!=", "Paid"])
		self.assertEqual(steps.filter_value("in Overdue, Unpaid"), ["in", ["Overdue", "Unpaid"]])
		self.assertEqual(steps.filter_value("like %acme%"), ["like", "%acme%"])
		self.assertEqual(steps.filter_value("is not set"), ["is", "not set"])
		self.assertEqual(steps.filter_value("Paid"), "Paid")
		self.assertEqual(steps.filter_value(5), 5)

	def test_summary_lines_count_total_and_overflow(self):
		rows = [{"name": f"INV-{n}", "customer_name": "Acme", "outstanding_amount": 100} for n in range(4)]
		graph = {
			"nodes": [
				node("start", "manual_trigger"),
				node(
					"sum",
					"summarize_list",
					list="{{records.unpaid}}",
					line="{{row.customer_name}} {{row.outstanding_amount}} ({{row.name}})",
					separator="semicolon",
					total_field="outstanding_amount",
					limit=2,
				),
				node(
					"say",
					"send_message",
					text="{{vars.summary.count}} unpaid, {{vars.summary.total}}: {{vars.summary.text}}",
				),
			],
			"edges": [edge("start", "sum"), edge("sum", "say", "found")],
		}
		context = {
			"records": {"unpaid": rows},
			"contact": {"first_name": "T", "mobile_no": "1"},
			"answers": {},
			"vars": {},
		}
		run = engine.Run(frappe._dict(name="t"), engine.Graph(json.dumps(graph)), context, simulate=True)
		run.execute(["start"])

		self.assertEqual(
			run.outbox[-1]["text"], "4 unpaid, 400: Acme 100 (INV-0); Acme 100 (INV-1); + 2 more"
		)

	def test_template_values_have_no_line_breaks(self):
		self.assertEqual(steps.param_text("a\n b\n\nc"), "a · b · c")


class TestTableRows(UnitTestCase):
	def rows(self, context, **config):
		return steps.table_rows(frappe._dict(context=context), {"rows_field": "items", **config})

	def test_one_row_per_entry_with_row_values(self):
		context = {"order": engine.sample_order()}
		result = self.rows(
			context,
			rows_from="{{order.items}}",
			row_fields={"item_code": "{{row.item_code}}", "qty": "{{row.qty}}", "warehouse": ""},
		)

		self.assertEqual(
			result, {"items": [{"item_code": "SAMPLE-1", "qty": 2}, {"item_code": "SAMPLE-2", "qty": 1}]}
		)

	def test_no_table_means_no_rows(self):
		self.assertEqual(steps.table_rows(frappe._dict(context={}), {}), {})

	def test_a_value_that_is_not_a_list_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self.rows({"order": {"total": 900}}, rows_from="{{order.total}}", row_fields={"qty": "1"})


class TestSchedule(UnitTestCase):
	def test_cron_from_friendly_settings(self):
		self.assertEqual(engine.cron_of({"frequency": "daily", "time": "09:30"}), "30 9 * * *")
		self.assertEqual(
			engine.cron_of({"frequency": "weekly", "time": "18:00", "weekday": "1"}), "0 18 * * 1"
		)
		self.assertEqual(engine.cron_of({"frequency": "monthly", "time": "08:00", "day": "31"}), "0 8 28 * *")
		self.assertEqual(engine.cron_of({"frequency": "hourly", "time": "00:15"}), "15 * * * *")
		self.assertEqual(engine.cron_of({"frequency": "cron", "schedule": "*/5 * * * *"}), "*/5 * * * *")


ITEM_ORDER = {
	"nodes": [
		node("start", "message_received", match="any"),
		node(
			"order", "create_from_order", doctype="Sales Order", item_code="SHOE-1", qty="2", save_as="order"
		),
		node("done", "send_message", text="Draft {{records.order.name}}"),
	],
	"edges": [edge("start", "order"), edge("order", "done", "done")],
}


class TestItemOrder(UnitTestCase):
	def test_item_order_runs_without_a_cart(self):
		result = engine.simulate(json.dumps(ITEM_ORDER))

		self.assertEqual(
			[message["text"] for message in result["messages"]],
			["Create a Sales Order for 2 × SHOE-1", "Draft (test)"],
		)
		self.assertTrue(result["done"])

	def test_item_order_needs_no_order_trigger(self):
		from onechat.automation import flows

		errors = flows.validate_flow(json.dumps(ITEM_ORDER))["errors"]
		self.assertFalse([error for error in errors if "Create from order" in error])

		cart = json.loads(json.dumps(ITEM_ORDER))
		cart["nodes"][1]["data"]["config"].pop("item_code")
		errors = flows.validate_flow(json.dumps(cart))["errors"]
		self.assertTrue([error for error in errors if "Create from order" in error])


class TestOrderText(UnitTestCase):
	def pairs(self, text):
		return [pair for tokens in steps.order_chunks(text) for pair in steps.split_pairs(tokens)]

	def test_name_then_quantity(self):
		self.assertEqual(self.pairs("apple 2 orange 2"), [("apple", 2), ("orange", 2)])

	def test_quantity_then_name(self):
		self.assertEqual(self.pairs("2 apple 3 orange"), [("apple", 2), ("orange", 3)])

	def test_separators_units_and_x(self):
		self.assertEqual(
			self.pairs("apple x2, orange 3 kg and banana\nmango 1.5"),
			[("apple", 2), ("orange", 3), ("banana", 1), ("mango", 1.5)],
		)

	def test_whole_line_keeps_numbers_in_the_name(self):
		self.assertEqual(steps.whole_pair("3M 6000 full-face mask 2".split()), ("3M 6000 full-face mask", 2))
		self.assertEqual(steps.whole_pair("2 boxes".split()), ("boxes", 2))

	def test_items_list_feeds_the_order(self):
		graph = {
			"nodes": [
				node("start", "message_received", match="any"),
				node(
					"order",
					"create_from_order",
					doctype="Sales Order",
					items_from="{{vars.picked}}",
					save_as="order",
				),
				node("done", "send_message", text="{{records.order.items.1.item_code}}"),
			],
			"edges": [edge("start", "order"), edge("order", "done", "done")],
		}
		run = engine.Run(
			frappe._dict(name="t"),
			engine.Graph(json.dumps(graph)),
			{"vars": {"picked": {"lines": [{"item_code": "A", "qty": 2}, {"item_code": "B", "qty": 1}]}}},
			simulate=True,
		)
		steps.create_from_order(run, "order", engine.Graph.config(run.graph.nodes["order"]))
		self.assertEqual([row["item_code"] for row in run.context["records"]["order"]["items"]], ["A", "B"])
		self.assertEqual(run.outbox[-1]["text"], "Create a Sales Order for 2 × A, 1 × B")

	def test_filler_words_are_ignored(self):
		self.assertEqual(steps.without_filler("I want to order abena gloves please"), "abena gloves")
		self.assertEqual(steps.without_filler("order"), "")


class TestIssueScopedFlows(UnitTestCase):
	def issue_row(self, session_name=None):
		return frappe._dict(
			contact="CONTACT-1",
			whatsapp_account="WA-1",
			issue_access_state="Verified",
			issue_bot_session=session_name,
			status="Open",
		)

	def incoming_doc(self):
		return frappe._dict(
			name="MSG-1",
			type="Incoming",
			content_type="text",
			whatsapp_contact="CONTACT-1",
			whatsapp_account="WA-1",
			issue_conversation="ISSUE-1",
			issue_route_state="Linked",
			flags=frappe._dict(),
		)

	def test_managed_issue_message_starts_matching_flow(self):
		doc = self.incoming_doc()
		with (
			patch("onechat.inbox.issue_security.managed_for", return_value=True),
			patch.object(engine.frappe.db, "get_value", return_value=self.issue_row()),
			patch.object(engine.frappe.db, "savepoint"),
			patch.object(engine, "message_context", return_value={"text": "hello"}),
			patch.object(engine, "matching_flow", return_value="Routing Flow"),
			patch.object(engine, "issue_context", return_value={"name": "ISSUE-1"}),
			patch.object(engine, "start") as start,
			patch.object(engine.frappe, "log_error"),
		):
			engine.on_message(doc)

		start.assert_called_once()
		self.assertEqual(start.call_args.args[0], "Routing Flow")
		self.assertEqual(start.call_args.kwargs["contact"], "CONTACT-1")
		self.assertEqual(start.call_args.kwargs["account"], "WA-1")
		self.assertEqual(start.call_args.kwargs["issue_conversation"], "ISSUE-1")
		self.assertTrue(doc.flags.onechat_flow_handled)

	def test_managed_issue_message_resumes_waiting_flow(self):
		doc = self.incoming_doc()
		session = frappe._dict(status="Waiting", issue_conversation="ISSUE-1", contact="CONTACT-1", whatsapp_account="WA-1")
		with (
			patch("onechat.inbox.issue_security.managed_for", return_value=True),
			patch.object(engine.frappe.db, "get_value", return_value=self.issue_row("SESSION-1")),
			patch.object(engine.frappe.db, "savepoint"),
			patch.object(engine.frappe.db, "exists", return_value=True),
			patch.object(engine.frappe, "get_doc", return_value=session),
			patch.object(engine, "message_context", return_value={"text": "next"}),
			patch.object(engine, "resume") as resume,
			patch.object(engine, "matching_flow") as matching,
			patch.object(engine.frappe, "log_error"),
		):
			engine.on_message(doc)

		resume.assert_called_once_with(session, {"kind": "reply", "message": {"text": "next"}})
		matching.assert_not_called()
		self.assertTrue(doc.flags.onechat_flow_handled)

	def test_issue_flow_outbound_message_is_linked_and_authorized(self):
		session = frappe._dict(
			contact="CONTACT-1",
			phone="+1 555 123 4567",
			whatsapp_account="WA-1",
			issue_conversation="ISSUE-1",
		)
		run = engine.Run(
			frappe._dict(name="Routing Flow"),
			engine.Graph(json.dumps(MENU)),
			{"contact": {"name": "CONTACT-1", "mobile_no": "+1 555 123 4567"}},
			session=session,
		)
		payloads = []
		docs = []

		def make_doc(payload):
			payloads.append(payload)
			doc = frappe._dict(name=f"OUT-{len(payloads)}", flags=frappe._dict())
			doc.insert = MagicMock()
			docs.append(doc)
			return doc

		with patch.object(engine.frappe, "get_doc", side_effect=make_doc):
			run.send_to("+1 555 123 4567", message="Welcome")
			run.send_to("+1 555 999 0000", message="External notification")

		self.assertEqual(payloads[0]["issue_conversation"], "ISSUE-1")
		self.assertEqual(payloads[0]["issue_route_state"], "Linked")
		self.assertEqual(payloads[0]["whatsapp_contact"], "CONTACT-1")
		self.assertEqual(payloads[0]["reference_doctype"], "OneChat Conversation")
		self.assertEqual(payloads[0]["reference_name"], "ISSUE-1")
		self.assertTrue(docs[0].flags.onechat_issue_writer)
		self.assertNotIn("issue_conversation", payloads[1])
		self.assertFalse(docs[1].flags.get("onechat_issue_writer"))

	def test_issue_flow_session_sync_updates_issue_not_contact(self):
		session = frappe._dict(
			name="SESSION-1",
			contact="CONTACT-1",
			issue_conversation="ISSUE-1",
			flow="Routing Flow",
			status="Waiting",
		)
		issue = frappe._dict(
			contact="CONTACT-1",
			issue_access_state="Verified",
			issue_bot_session=None,
			status="Open",
		)
		with (
			patch.object(engine.frappe.db, "get_value", side_effect=[issue, "agent@example.com"]),
			patch.object(engine.frappe.db, "set_value") as set_value,
			patch("onechat.inbox.issue_events.publish") as publish,
		):
			engine.sync_contact(session)

		set_value.assert_called_once_with(
			"OneChat Conversation",
			"ISSUE-1",
			{"bot_flow": "Routing Flow", "issue_bot_session": "SESSION-1"},
			update_modified=False,
		)
		publish.assert_called_once_with("ISSUE-1")

	def test_start_run_accepts_verified_issue_and_persists_scope(self):
		flow = frappe._dict(name="Routing Flow", graph_json=json.dumps(MENU), run_count=0)
		issue = self.issue_row()
		session = frappe._dict(name="SESSION-1")
		session.insert = MagicMock(return_value=session)
		log = frappe._dict(name="LOG-1")
		run = frappe._dict(state={})
		run.execute = MagicMock()
		payload = {}

		def make_session(values):
			payload.update(values)
			return session

		with (
			patch.object(engine.frappe.db, "get_value", return_value=issue),
			patch.object(engine, "load_flow", return_value=flow),
			patch("onechat.calling.unified.require_chat_graph"),
			patch.object(engine, "contact_context", return_value={"mobile_no": "+1 555 123 4567"}),
			patch.object(engine, "issue_context", return_value={"name": "ISSUE-1"}),
			patch.object(engine, "stop_open_sessions") as stop,
			patch.object(engine.frappe, "get_doc", side_effect=make_session),
			patch.object(engine, "new_log", return_value=log),
			patch.object(engine, "Run", return_value=run),
			patch.object(engine, "finish"),
			patch.object(engine.frappe.db, "set_value"),
		):
			result = engine.start_run(
				"Routing Flow",
				{},
				contact="CONTACT-1",
				account="WA-1",
				issue_conversation="ISSUE-1",
			)

		self.assertIs(result, session)
		self.assertEqual(payload["issue_conversation"], "ISSUE-1")
		self.assertEqual(payload["whatsapp_account"], "WA-1")
		stop.assert_called_once_with(
			"CONTACT-1",
			"Another flow started",
			issue_conversation="ISSUE-1",
		)

	def test_control_is_not_a_flow_trigger(self):
		doc = self.incoming_doc()
		doc.issue_route_state = "Control"
		with patch("onechat.inbox.issue_security.managed_for", return_value=True), patch.object(engine, "start") as start:
			engine.on_message(doc)
		start.assert_not_called()

	def test_foreign_issue_session_cannot_be_resumed(self):
		doc = self.incoming_doc()
		session = frappe._dict(status="Waiting", issue_conversation="OTHER", contact="CONTACT-1", whatsapp_account="WA-1")
		with (
			patch("onechat.inbox.issue_security.managed_for", return_value=True),
			patch.object(engine.frappe.db, "get_value", return_value=self.issue_row("SESSION-1")),
			patch.object(engine.frappe.db, "savepoint"),
			patch.object(engine.frappe.db, "exists", return_value=True),
			patch.object(engine.frappe, "get_doc", return_value=session),
			patch.object(engine, "message_context", return_value={"text": "next"}),
			patch.object(engine, "resume") as resume,
			patch.object(engine, "start") as start,
		):
			engine.on_message(doc)
		resume.assert_not_called()
		start.assert_not_called()


class TestScopedFlowHandoff(UnitTestCase):
	def test_verified_issue_handoff_and_cross_issue_denial(self):
		from onechat.automation import composition
		from onechat.inbox import issue_store

		run = frappe._dict(
			waiting=None, state={}, simulate=False, contact="CONTACT-1",
			context={"contact": {"channel": "WhatsApp"}},
			flow=frappe._dict(name="Routing Flow"),
			session=frappe._dict(whatsapp_account="WA-1", issue_conversation="ISSUE-1"),
		)
		issue = frappe._dict(contact="CONTACT-1", whatsapp_account="WA-1", issue_access_state="Verified", status="Open")
		target = frappe._dict(name="Technical Support Flow")
		with (
			patch.object(composition, "published", return_value=(target, frappe._dict(graph_json=json.dumps(MENU)), 1, {"channel": "WhatsApp"})),
			patch("onechat.inbox.accounts.can_use", return_value=True),
			patch("onechat.inbox.visibility.can_see", return_value=False) as legacy,
			patch("onechat.workspace.session.can_read", return_value=True),
			patch.object(issue_store, "allowed", return_value=True),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "get_value", return_value=issue),
		):
			self.assertEqual(composition.next_target(run, target.name)[0], target)
			legacy.assert_not_called()
			issue.contact = "OTHER-CONTACT"
			with self.assertRaisesRegex(ValueError, "not compatible"):
				composition.next_target(run, target.name)
			issue.contact = "CONTACT-1"
			issue.whatsapp_account = "OTHER-ACCOUNT"
			with self.assertRaisesRegex(ValueError, "not compatible"):
				composition.next_target(run, target.name)
			issue.whatsapp_account = "WA-1"
			issue.status = "Resolved"
			with self.assertRaisesRegex(ValueError, "not compatible"):
				composition.next_target(run, target.name)
