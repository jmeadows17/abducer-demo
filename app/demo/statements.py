# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Markdown and KaTeX handling for task text.

Task text is Markdown with ``$...$`` mathematics and is typeset. Recorded model
text is shown verbatim as escaped plain text: it uses Unicode mathematics and
characters such as ``<`` and ``_`` that Markdown would misread.
"""
from __future__ import annotations

import html
import re

MATH_DELIMITERS = [
    {'left': '$$', 'right': '$$', 'display': True},
    {'left': '$', 'right': '$', 'display': False},
]
_MATH = re.compile(r'\$\$(.+?)\$\$|(?<![\\$])\$(.+?)(?<![\\$])\$', re.S)


def typeset(text: str) -> str:
    """Markdown with its mathematics made safe for the Markdown HTML pass.

    Raw inequalities inside mathematics can otherwise be read as an HTML tag
    and swallow the rest of a paragraph; a vertical bar ends a table cell.
    """
    def protect(match):
        display = match[1] is not None
        value = (match[1] if display else match[2]).replace('<', r'\lt ').replace('>', r'\gt ').replace('|', r'\vert ')
        return ('$$' + value + '$$') if display else ('$' + value + '$')
    return _MATH.sub(protect, text)


def math(symbol: str) -> str:
    """One TeX expression as inline Markdown mathematics."""
    return typeset('$' + symbol + '$')


def plain(text) -> str:
    """Recorded text, escaped for HTML, keeping its paragraphs."""
    return html.escape(str(text)).replace('\n', '<br>')
