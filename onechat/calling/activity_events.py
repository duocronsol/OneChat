"""Commit-gated, identifier-free call activity invalidation.

This is not a call offer. No SDP, caller identity, or call/contact ID travels
through this event. The list/thread endpoints reauthorize every read.
"""
import frappe

EVENT = "onechat_call_activity"
FIELDS = ("status", "contact", "account", "queue_team", "queue_user", "agent",
          "accepted_at", "ended_at", "first_agent_at", "ivr_first_prompt_at",
          "ivr_trace", "handoff_count", "transfer_count")


def changed(doc, previous):
    return previous is None or any(doc.get(k) != previous.get(k) for k in FIELDS)


def invalidate(doc, previous=None):
    try:
        if not changed(doc, previous):
            return
        from onechat.calling.agent import visible
        from onechat.inbox.visibility import app_users
        from onechat.workspace.session import can_use_app
        # Include the prior audience so a transfer/removal refreshes old views.
        for user in set(app_users()):
            try:
                if can_use_app(user) and (visible(doc, user) or
                                         (previous is not None and visible(previous, user))):
                    frappe.publish_realtime(EVENT, {}, user=user, after_commit=True)
            except Exception:
                continue
    except Exception:
        # Advisory events must never break the call transaction.
        return


def on_update(doc, method=None):
    try:
        invalidate(doc, doc.get_doc_before_save())
    except Exception:
        pass
