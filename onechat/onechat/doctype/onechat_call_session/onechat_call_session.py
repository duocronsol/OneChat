from frappe.model.document import Document


class OneChatCallSession(Document):
    """Private ledger; only the trusted call service may change its state."""
