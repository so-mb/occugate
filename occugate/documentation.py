"""Render README.md as the in-app and printable user guide."""

from base64 import b64encode
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
import re
from string import Template
from struct import unpack_from
from urllib.parse import unquote

import streamlit as st
from markdown_it import MarkdownIt
from markdown_it.token import Token


ASSETS = Path(__file__).with_name("docs")
README_PATH = ASSETS.parents[1] / "README.md"
LEGACY_ANCHORS = {
    "set-up-locally": "local-setup",
    "connect-mockaroo-optional": "mockaroo-setup",
}


@dataclass
class _Section:
    """A guide section with its anchor, token offset, and subsection links."""

    anchor: str
    title: str
    start: int
    links: list[tuple[str, str]] = field(default_factory=list)


def _embed_screenshots(tokens: list[Token]) -> None:
    """Embed README screenshots for offline viewing and reserve their dimensions."""
    for token in tokens:
        for child in token.children or ():
            if child.type != "image":
                continue
            source = unquote(str(child.attrGet("src")))
            path = (README_PATH.parent / source).resolve()
            if not (
                path.is_relative_to(ASSETS.resolve())
                and path.suffix == ".png"
                and path.is_file()
            ):
                continue
            png = path.read_bytes()
            width, height = unpack_from(">II", png, 16)
            child.attrSet(
                "src", f"data:image/png;base64,{b64encode(png).decode('ascii')}"
            )
            child.attrSet("width", str(width))
            child.attrSet("height", str(height))


def _sidebar_link(anchor: str, label: str) -> str:
    """Link to a guide heading and escape its label after dropping `` (optional)``."""
    return f'<a href="#{anchor}">{escape(label.removesuffix(" (optional)"))}</a>'


def _render_readme(source: str) -> tuple[str, str, str]:
    """Derive the title, sidebar, and article from the same Markdown headings."""
    markdown = MarkdownIt("commonmark", {"html": False})
    tokens = markdown.parse(source)
    _embed_screenshots(tokens)
    title = ""
    if tokens and tokens[0].type == "heading_open" and tokens[0].tag == "h1":
        tokens[0].attrSet("id", "guide-title")
        title = markdown.renderer.render(tokens[:3], markdown.options, {})
        tokens = tokens[3:]

    sections = []
    used_anchors = {"guide-title"}
    for index, token in enumerate(tokens):
        if (
            token.type != "heading_open"
            or token.level != 0
            or token.tag not in ("h2", "h3")
        ):
            continue
        label = "".join(child.content for child in tokens[index + 1].children or ())
        slug = "-".join(re.sub(r"[^\w\s-]", "", label.lower()).split())
        base = LEGACY_ANCHORS.get(slug, slug) or "section"
        anchor, suffix = base, 1
        while anchor in used_anchors:
            anchor = f"{base}-{suffix}"
            suffix += 1
        used_anchors.add(anchor)
        token.attrSet("id", anchor)
        if token.tag == "h2":
            sections.append(_Section(anchor, label, index))
        elif sections:
            sections[-1].links.append((anchor, label))

    navigation = []
    intro_end = sections[0].start if sections else len(tokens)
    article = [markdown.renderer.render(tokens[:intro_end], markdown.options, {})]
    for index, section in enumerate(sections):
        if section.links:
            links = "".join(
                f"<li>{_sidebar_link(*link)}</li>" for link in section.links
            )
            navigation.append(
                f"<details open><summary>{escape(section.title)}</summary><ul>{links}</ul></details>"
            )
        else:
            navigation.append(_sidebar_link(section.anchor, section.title))
        end = sections[index + 1].start if index + 1 < len(sections) else len(tokens)
        content = markdown.renderer.render(
            tokens[section.start : end], markdown.options, {}
        )
        article.append(
            f'<section class="guide-section" aria-labelledby="{section.anchor}">{content}</section>'
        )

    return title, "\n".join(navigation), "\n".join(article)


_title, _navigation, _sections = _render_readme(README_PATH.read_text(encoding="utf-8"))
_template = Template((ASSETS / "docs.html").read_text(encoding="utf-8"))
_guide = st.components.v2.component(
    "occugate_documentation",
    html=_template.substitute(title=_title, navigation=_navigation, sections=_sections),
    css=(ASSETS / "docs.css").read_text(encoding="utf-8"),
    js=(ASSETS / "docs.js").read_text(encoding="utf-8"),
    isolate_styles=False,
)


def render_documentation() -> None:
    """Show the guide without initializing a simulation or contacting Mockaroo."""
    _guide(key="documentation_guide")
