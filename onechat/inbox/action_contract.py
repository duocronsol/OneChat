"""Declarative custom-action contract.

Only trusted server-side code can register handlers. Configuration and caller
input cannot provide a Python method, URL, script, or expression.
"""

import re
from dataclasses import dataclass

KEY = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAX_TEXT = 2000


class ActionError(ValueError):
	pass


@dataclass(frozen=True)
class ActionField:
	key: str
	label: str
	required: bool = True
	max_length: int = MAX_TEXT

	def __post_init__(self):
		if not KEY.fullmatch(self.key) or not 1 <= self.max_length <= MAX_TEXT:
			raise ActionError("Invalid action field.")


@dataclass(frozen=True)
class ActionSpec:
	key: str
	label: str
	fields: tuple[ActionField, ...] = ()

	def __post_init__(self):
		if not KEY.fullmatch(self.key) or not self.label.strip():
			raise ActionError("Invalid action specification.")
		if len({field.key for field in self.fields}) != len(self.fields):
			raise ActionError("Duplicate action field.")

	def public(self):
		return {
			"key": self.key,
			"label": self.label,
			"fields": [
				{
					"key": field.key,
					"label": field.label,
					"required": field.required,
					"max_length": field.max_length,
				}
				for field in self.fields
			],
		}

	def validate(self, payload):
		if not isinstance(payload, dict):
			raise ActionError("Action input must be an object.")
		if set(payload) - {field.key for field in self.fields}:
			raise ActionError("Unexpected action input.")
		out = {}
		for field in self.fields:
			value = payload.get(field.key, "")
			if not isinstance(value, str):
				raise ActionError(f"{field.label} must be text.")
			value = value.strip()
			if field.required and not value:
				raise ActionError(f"{field.label} is required.")
			if len(value) > field.max_length:
				raise ActionError(f"{field.label} is too long.")
			out[field.key] = value
		return out
