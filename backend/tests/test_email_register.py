"""The form of address of the e-mails the backend writes (OB-27, the product owner's decision of 2026-11-16).

The interface addresses Hindi readers with the formal आप and Marathi readers with the formal आपण
(``frontend/src/i18n/__tests__/terminology.test.ts``); the e-mails do the same. Every module-level table of
e-mail texts (a dict from language code to a dataclass of strings) of the modules below is checked, so a table
added later is covered without changing this test.
"""

from __future__ import annotations

import dataclasses
import re
from types import ModuleType

import pytest

from verdictum.services import budget_alerts, draft_emails, email_change_notices, hearing_reminders

MODULES = (budget_alerts, draft_emails, email_change_notices, hearing_reminders)

# A Devanagari word ends before anything that is not a Devanagari letter or sign.
_END = r"(?![ऀ-ॣ०-ॿ])"
_START = r"(?<![ऀ-ॣ०-ॿ])"
MARATHI_INFORMAL = re.compile(
    _START + r"(तू|तुम्ही|तुमचा|तुमची|तुमचे|तुमच्या|तुम्हाला|तुम्हांला|तुझा|तुझी|तुझे|तुझ्या|तुला)" + _END
)
HINDI_INFORMAL = re.compile(_START + r"(तुम|तू|तुम्हारा|तुम्हारी|तुम्हारे|तुम्हें|तेरा|तेरी|तेरे)" + _END)


def _tables(module: ModuleType) -> list[tuple[str, dict[str, object]]]:
    return [
        (name, value)
        for name, value in vars(module).items()
        if isinstance(value, dict)
        and "mr" in value
        and "hi" in value
        and all(dataclasses.is_dataclass(item) for item in value.values())
    ]


def _texts(table: dict[str, object], language: str) -> list[tuple[str, str]]:
    item = table[language]
    assert dataclasses.is_dataclass(item) and not isinstance(item, type)
    return [
        (field.name, value)
        for field in dataclasses.fields(item)
        if isinstance(value := getattr(item, field.name), str)
    ]


TABLES = [
    (module.__name__.rsplit(".", 1)[1], name, table) for module in MODULES for name, table in _tables(module)
]


def test_every_e_mail_module_has_a_table_of_texts() -> None:
    assert {module for module, _, _ in TABLES} == {module.__name__.rsplit(".", 1)[1] for module in MODULES}


@pytest.mark.parametrize(("module", "name", "table"), TABLES, ids=[f"{m}.{n}" for m, n, _ in TABLES])
def test_marathi_e_mails_use_the_formal_address(module: str, name: str, table: dict[str, object]) -> None:
    texts = _texts(table, "mr")
    informal = [
        (field, MARATHI_INFORMAL.findall(text)) for field, text in texts if MARATHI_INFORMAL.search(text)
    ]
    assert informal == []


@pytest.mark.parametrize(("module", "name", "table"), TABLES, ids=[f"{m}.{n}" for m, n, _ in TABLES])
def test_hindi_e_mails_use_the_formal_address(module: str, name: str, table: dict[str, object]) -> None:
    texts = _texts(table, "hi")
    informal = [(field, HINDI_INFORMAL.findall(text)) for field, text in texts if HINDI_INFORMAL.search(text)]
    assert informal == []


def test_the_marathi_e_mails_address_the_reader_with_apan() -> None:
    marathi = " ".join(text for _, _, table in TABLES for _, text in _texts(table, "mr"))
    assert re.search(r"आपण|आपल", marathi)
    assert re.search(r"आप", " ".join(text for _, _, table in TABLES for _, text in _texts(table, "hi")))


def test_the_check_finds_the_informal_forms() -> None:
    """The patterns catch the forms OB-27 replaced, not the formal ones or a word that only begins alike."""
    for informal in ("तुमचा मसुदा तयार आहे", "तुम्ही Verdictum मध्ये", "मध्ये तुमच्या तपासणीसाठी", "तुम्हाला हा ई-मेल"):
        assert MARATHI_INFORMAL.search(informal), informal
    for formal in ("आपला मसुदा तयार आहे", "आपण Verdictum मध्ये", "आपल्याला हा ई-मेल", "तुलना"):
        assert not MARATHI_INFORMAL.search(formal), formal
    assert HINDI_INFORMAL.search("तुम Verdictum में")
    assert not HINDI_INFORMAL.search("आप Verdictum में तुरंत")
