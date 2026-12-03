"""Render notification text without HTML markup or duplicate recipients."""
import re
from html.parser import HTMLParser


class PlainText(HTMLParser):
    blocks = {"p", "div", "li", "ul", "ol", "tr", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}
    suppressed = {"script", "style"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.suppressed:
            self.hidden += 1
        if not self.hidden and tag == "br":
            self.parts.append("\n")
        elif not self.hidden and tag in self.blocks and self.parts and not self.parts[-1].endswith("\n"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.suppressed:
            self.hidden = max(0, self.hidden-1)
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain_text(value):
    value = str(value if value is not None else "")
    parser = PlainText()
    parser.feed(value)
    parser.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def recipients(numbers):
    """Canonicalize ordinary formatted international numbers before dedupe."""
    result = []
    for number in numbers:
        value = re.sub(r"[\s().-]", "", str(number or "")).removeprefix("+")
        if re.fullmatch(r"[0-9]{7,15}", value) and value not in result:
            result.append(value)
    return result


# Positional parameters belong to the configured Fields table.
PARAMETER = re.compile(r"\{\{\s*([0-9]+)\s*\}\}")


def has_parameters(value):
    return bool(PARAMETER.search(str(value or "")))


def render_parameters(body, values):
    """Single pass: do not substitute placeholders inside field values."""
    def replace(match):
        index = int(match.group(1))
        if not 1 <= index <= len(values):
            return match.group(0)
        value = values[index - 1]
        return str(value) if value is not None else match.group(0)
    return PARAMETER.sub(replace, str(body or ""))
