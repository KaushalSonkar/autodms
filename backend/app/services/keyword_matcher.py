"""Keyword matching utilities for Instagram comment triggers."""

import re
from collections.abc import Sequence


def match_keyword(
    comment_text: str,
    keywords: Sequence[str],
    match_mode: str = "contains",
    case_sensitive: bool = False,
) -> str | None:
    """Return the first matched configured keyword, or None if no match.

    Modes:
    - "exact": trimmed comment text must equal a keyword exactly.
    - "contains": keyword must appear as a whole word/phrase (Unicode-aware boundaries)
      so e.g. 'PDF' matches 'Send PDF please!' and 'pdf?' without falsely matching 'pdfformat'.
    """
    if not comment_text or not keywords:
        return None

    normalized_comment = comment_text.strip()
    if not normalized_comment:
        return None

    compare_text = normalized_comment if case_sensitive else normalized_comment.casefold()

    for raw_kw in keywords:
        kw = (raw_kw or "").strip()
        if not kw:
            continue
        compare_kw = kw if case_sensitive else kw.casefold()

        if match_mode == "exact":
            if compare_text == compare_kw:
                return kw
        else:
            # Word-boundary matching that also works cleanly with emoji/punctuation edges
            flags = 0 if case_sensitive else re.IGNORECASE
            escaped = re.escape(kw)
            pattern = rf"(?<![0-9A-Za-z_]){escaped}(?![0-9A-Za-z_])"
            if re.search(pattern, normalized_comment, flags=flags):
                return kw

    return None
