"""Release defaults for locally qualified calling features.

Absent keys no longer require a hidden pilot activation. An explicit
false/zero (or invalid value) remains a rollback, not an authorization
grant. Provider/account policy and signed media proofs remain separate.
"""
import frappe


def released(key):
    value = frappe.conf.get(key)
    return value is None or value is True or type(value) is int and value == 1
