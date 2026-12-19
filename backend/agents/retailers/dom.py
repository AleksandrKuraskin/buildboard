"""Lightweight stdlib HTMLParser-based DOM tree for retailer HTML parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


@dataclass
class DOMNode:
    """Lightweight DOM node parsed from HTML."""

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[DOMNode] = field(default_factory=list)
    text_parts: list[str] = field(default_factory=list)
    parent: DOMNode | None = field(default=None, repr=False)

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def get_raw_text(self) -> str:
        """Return raw concatenated text inside this node (including <script> content)."""
        return "".join(self.text_parts)

    def get_text(self, separator: str = " ") -> str:
        parts: list[str] = []

        def collect(node: DOMNode) -> None:
            if node.tag in ("script", "style", "noscript", "svg"):
                return
            for text in node.text_parts:
                cleaned = text.strip()
                if cleaned:
                    parts.append(cleaned)
            for child in node.children:
                collect(child)

        collect(self)
        return re.sub(r"\s+", " ", separator.join(parts)).strip()

    def iter_descendants(self):
        for child in self.children:
            yield child
            yield from child.iter_descendants()

    def find_all(
        self,
        tag: str | None = None,
        *,
        attrs: dict[str, str] | None = None,
        attr_contains: dict[str, str] | None = None,
        class_contains: str | None = None,
    ) -> list[DOMNode]:
        results: list[DOMNode] = []
        for node in self.iter_descendants():
            if tag and node.tag != tag:
                continue
            if attrs and not all(node.attrs.get(k) == v for k, v in attrs.items()):
                continue
            if attr_contains and not all(
                v in node.attrs.get(k, "") for k, v in attr_contains.items()
            ):
                continue
            if class_contains and class_contains not in node.attrs.get("class", ""):
                continue
            results.append(node)
        return results

    def find_first(
        self,
        tag: str | None = None,
        *,
        attrs: dict[str, str] | None = None,
        attr_contains: dict[str, str] | None = None,
        class_contains: str | None = None,
    ) -> DOMNode | None:
        matches = self.find_all(
            tag,
            attrs=attrs,
            attr_contains=attr_contains,
            class_contains=class_contains,
        )
        return matches[0] if matches else None


class DOMTreeBuilder(HTMLParser):
    """Stdlib HTMLParser that constructs a queryable DOMNode tree."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = DOMNode(tag="document")
        self._stack: list[DOMNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        node = DOMNode(tag=tag_lower, attrs=attr_map, parent=self._stack[-1])
        self._stack[-1].children.append(node)
        if tag_lower not in VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == tag_lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if data and self._stack:
            self._stack[-1].text_parts.append(data)


def parse_dom(html_text: str) -> DOMNode:
    """Parse an HTML document into a DOMNode tree."""
    builder = DOMTreeBuilder()
    builder.feed(html_text)
    builder.close()
    return builder.root
