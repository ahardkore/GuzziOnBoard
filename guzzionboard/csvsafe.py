"""CSV cells that cannot become spreadsheet formulas.

Exports leave the application: a session becomes a spreadsheet, a report is
mailed to a workshop, a log is pasted into a forum. A cell whose text begins
with ``=``, ``+``, ``-`` or ``@`` is executed as a formula by Excel, LibreOffice
and Google Sheets, and some of those formulas can reach out (``=HYPERLINK``,
``=WEBSERVICE``, DDE on Windows). The text in these files does not always
originate here - a fault description comes from a third-party table, a channel
name comes from an XDF, a session name comes from the operator - so it is
treated as untrusted at the point of writing, not at the point of reading.

Numbers are left alone: a log full of ``-12.5`` °C readings must still import
as numbers, so only a leading sign that is *not* part of a number is quoted.
"""
from __future__ import annotations

#: Characters a spreadsheet treats as the start of a formula or a control cell.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _looks_numeric(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def cell(value) -> object:
    """One CSV cell, neutralised if it could be read as a formula.

    Returns numbers unchanged (so they stay numbers in the spreadsheet) and
    text unchanged unless it needs quoting, in which case a leading apostrophe
    makes the spreadsheet show the text as written.
    """
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = str(value)
    if text[:1] not in FORMULA_PREFIXES:
        return text
    if text[:1] in "+-" and _looks_numeric(text):
        return text
    return "'" + text


def row(values) -> list:
    """``cell`` applied across one row."""
    return [cell(value) for value in values]
