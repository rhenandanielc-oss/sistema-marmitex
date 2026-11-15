"""Leitura de pedidos do WhatsApp (somente regras, sem IA)."""

from datetime import date

import pytest

from app.services.contacts_service import match_key, normalize_name, phone_digits
from app.services.order_parser import extract_items, split_messages

M, CM, CT, BEB = "MARMITA", "CAFE_MANHA", "CAFE_TARDE", "BEBIDA"


def test_user_example_formal():
    text = ("Almoço 15/11/26\n11 almoço ( frango assado) .na obra\n19 almoço (frango assado) na casa\n"
            "01 almoço ( só macarrão e feijão. Por favor) na casa")
    r = extract_items(text, reference_year=2026)
    assert r.quantities == {M: 31}
    assert date(2026, 11, 15) in r.mentioned_dates
    assert any("macarrão" in n for n in r.notes)


def test_user_example_option_is_not_quantity():
    r = extract_items("1 opção\nSão 13 almoços, tudo alojamento")
    assert r.quantities == {M: 13}


@pytest.mark.parametrize("text, expected", [
    ("15 marmitas", {M: 15}),
    ("quinze marmitex", {M: 15}),
    ("vinte e dois almoço", {M: 22}),
    ("12 janta", {M: 12}),
    ("10 almoço e 8 janta", {M: 18}),
    ("5 cafe da manha", {CM: 5}),
    ("5 café da manhã e 20 almoço", {CM: 5, M: 20}),
    ("3 café da tarde", {CT: 3}),
    ("20 almoço + 2 refri", {M: 20, BEB: 2}),
    ("2 coca", {BEB: 2}),
    ("bom dia, hoje 14 almoços por favor", {M: 14}),
])
def test_quantities(text, expected):
    assert extract_items(text).quantities == expected


def test_ambiguous_cafe_is_flagged():
    r = extract_items("20 almoço e 4 cafe")
    assert r.quantities.get(M) == 20
    assert r.reasons


def test_increment_word_flagged():
    r = extract_items("mais 3 almoço")
    assert r.reasons


def test_media_flagged():
    r = extract_items("<Mídia oculta>")
    assert r.is_media or r.reasons
    assert not r.quantities


def test_money_and_time_are_not_quantities():
    r = extract_items("12 almoço, entregar 11:30, total R$ 240,00")
    assert r.quantities == {M: 12}


def test_orphan_number_assumed_meal_with_reason():
    r = extract_items("hoje 18")
    assert r.quantities == {M: 18}
    assert r.reasons


def test_greeting_has_no_order():
    r = extract_items("Bom dia! Tudo bem?")
    assert not r.quantities and not r.reasons


def test_split_whatsapp_web_copy():
    raw = ("[11:02, 15/11/2026] Raimundo Obras: 20 almoço\n"
           "[11:05, 15/11/2026] +55 11 98888-7777: 3 marmita\nfrango\n")
    msgs = split_messages(raw)
    assert [m.sender for m in msgs] == ["Raimundo Obras", "+55 11 98888-7777"]
    assert msgs[1].text == "3 marmita\nfrango"
    assert msgs[0].date == date(2026, 11, 15)


def test_split_android_export():
    msgs = split_messages("15/11/2026 10:40 - Construtora Alfa: 30 almoço")
    assert msgs[0].sender == "Construtora Alfa" and msgs[0].time == "10:40"


def test_split_plain_text_single_message():
    msgs = split_messages("12 almoço")
    assert len(msgs) == 1 and msgs[0].sender is None


def test_phone_and_names():
    assert phone_digits("+55 11 98888-7777") == "11988887777"
    assert phone_digits("Raimundo") is None
    assert normalize_name("  João  da OBRA ") == "joao da obra"
    assert match_key("+55 (11) 98888-7777") == "tel:11988887777"
    assert match_key("Raimundo Obras") == "nome:raimundo obras"
