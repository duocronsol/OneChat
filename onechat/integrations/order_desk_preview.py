"""Opt-in, same-site view of already-authorized Order Desk cases."""

import frappe
from frappe import _

from onechat import integrations
from onechat.workspace.session import require_app_user

NAME = "order_desk_preview"


def ready():
	installed = set(frappe.get_installed_apps())
	if not {"onechat", "helpdesk", "erpnext", "order_desk"} <= installed:
		return False
	companies = frappe.conf.get("order_desk_onechat_companies")
	return (
		isinstance(companies, list)
		and 0 < len(companies) <= 50
		and all(isinstance(x, str) and x and len(x) <= 140 and x == x.strip() for x in companies)
	)


def spec():
	return {
		"name": NAME,
		"label": _("Order Cases"),
		"app": "order_desk",
		"ready": "onechat.integrations.order_desk_preview.ready",
		"icon": "lucide-package-check",
		"category": _("Support"),
		"description": _("See authorized order cases and their current stage."),
		"features": [_("Read-only case references. No intake, messages, or order creation.")],
		"sites_help": _("Requires a same-site Order Desk installation and approved company scope."),
	}


@frappe.whitelist(methods=["GET"])
def cases(contact: str, after: str | None = None):
	require_app_user()
	if not integrations.find(NAME):
		frappe.throw(_("Order case context is unavailable."), frappe.PermissionError)
	# The optional adapter owns conversation, company, customer and ticket
	# checks. It executes under the same user and returns only safe previews.
	return frappe.get_attr("order_desk.onechat_context.conversation_orders")(contact, after)
