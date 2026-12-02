"""Exclusive inbound IVR target using existing OneChat access boundaries."""


def registered(user, account=None):
    import frappe
    from onechat.calling.graph import identifier
    from onechat.inbox import accounts
    from onechat.workspace.session import can_use_app
    return bool(identifier(user) and user not in ("Administrator", "Guest")
        and frappe.db.exists("OneChat User", {"user":user,"enabled":1})
        and frappe.db.get_value("User",user,"enabled")
        and can_use_app(user) and (not account or accounts.can_use(account,user)))


def target(doc):
    value = getattr(doc, "queue_user", None)
    return value if isinstance(value, str) and value else None


def target_matches(doc, user):
    return not (getattr(doc, "status", None) == "Queued" and target(doc) and target(doc) != user)


def eligible(doc, user):
    from onechat.calling.reservations import available_agent
    from onechat.inbox import visibility
    from onechat.workspace.session import can_read
    return bool(target_matches(doc,user) and doc.contact and registered(user,doc.account)
        and available_agent(user) and visibility.can_see(doc.contact,user)
        and can_read("OneChat Contact",doc.contact,user))
