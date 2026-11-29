"""The acknowledgement phrases the page types back must be the server's.

Every dangerous action is armed by typing or echoing an exact sentence, and the
server compares it verbatim. The page gets the sentence from the API
(`/api/programming`, `/api/tuning`), but it also carries two literals as
fallbacks for the case where that call failed.

A fallback that drifts by one word is the worst kind of bug: the button looks
enabled, the operator confirms a sentence the page displays, the server rejects
it as a mismatch, and the message says the *operator* typed something wrong.
These tests pin the fallbacks to the Python constants, so changing a phrase in
`safety.py` fails here instead of silently breaking the write path.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from guzzionboard.programming import ProgrammingService
from guzzionboard.safety import SafetyGate
from guzzionboard.tuning import TUNING_ACKNOWLEDGEMENT

APP_JS = Path(__file__).resolve().parents[1] / "web" / "app.js"

#: Sentence-shaped literals in the page: "I have …", "I confirm …".
SENTENCE = re.compile(r"'(I (?:have|confirm)[^']*)'")


def _page_sentences() -> list[str]:
    return SENTENCE.findall(APP_JS.read_text(encoding="utf-8"))


def test_every_acknowledgement_the_page_hard_codes_is_a_server_constant():
    allowed = {
        SafetyGate.PROGRAMMING_ACKNOWLEDGEMENT,
        SafetyGate.UNVERIFIED_WRITER_ACKNOWLEDGEMENT,
        ProgrammingService.EXTERNAL_BACKUP_ACKNOWLEDGEMENT,
        TUNING_ACKNOWLEDGEMENT,
    }
    stray = [sentence for sentence in _page_sentences() if sentence not in allowed]
    assert not stray, (
        "web/app.js carries acknowledgement text the server does not accept: "
        f"{stray}"
    )


@pytest.mark.parametrize("constant", [
    SafetyGate.UNVERIFIED_WRITER_ACKNOWLEDGEMENT,
    ProgrammingService.EXTERNAL_BACKUP_ACKNOWLEDGEMENT,
])
def test_the_dangerous_fallbacks_are_present_verbatim(constant):
    assert constant in APP_JS.read_text(encoding="utf-8")


def test_the_gate_still_requires_the_sentence_itself():
    """The parity above is only worth something if the check is a real one.

    Surrounding whitespace is stripped (a paste from a terminal), but the
    wording is compared exactly: a different case or a missing word is a
    refusal, and the message quotes the sentence that is expected.
    """
    from guzzionboard.safety import SafetyViolation

    gate = SafetyGate()
    phrase = SafetyGate.PROGRAMMING_ACKNOWLEDGEMENT
    for wrong in (phrase.lower(), phrase.replace("verified", ""), ""):
        with pytest.raises(SafetyViolation):
            gate.enable_programming(wrong)
    assert gate.programming_acknowledgement == ""
    assert gate.allow_programming is False

    gate.enable_programming("  " + phrase + "\n")
    assert gate.programming_acknowledgement == phrase
    assert gate.allow_programming is True
