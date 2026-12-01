"""Leitura de pedidos copiados do WhatsApp (sem internet, por regras).

Princípio: **nunca chutar**. Tudo que não for certo vai para conferência com o motivo. O resultado só
preenche a folha "Pedidos do Dia"; nada é salvo sem a confirmação de uma pessoa.

Formatos aceitos (texto colado):
* WhatsApp Web/Desktop: ``[10:02, 15/11/2026] Nome: texto``
* Exportação Android:   ``15/11/2026 10:02 - Nome: texto``
* Exportação iPhone:    ``[15/11/2026, 10:02:33] Nome: texto``
* Texto solto (sem remetente): vira uma mensagem sem remetente — o comprador é escolhido na conferência.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from app.models.enums import ProductKind

# ---------------------------------------------------------------- mensagens

_INVISIBLE = re.compile("[‎‏‪-‮⁦-⁩﻿]")
_WEB = re.compile(r"^\[(\d{1,2}:\d{2})(?::\d{2})?,\s*(\d{1,2}/\d{1,2}/\d{2,4})\]\s*([^:]+?):\s?(.*)$")
_ANDROID = re.compile(r"^(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2})\s+-\s+([^:]+?):\s?(.*)$")
_IOS = re.compile(r"^\[(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2})(?::\d{2})?\]\s*([^:]+?):\s?(.*)$")


@dataclass
class Message:
    sender: str | None
    date: date | None
    time: str | None
    text: str


def _parse_date(value: str) -> date | None:
    try:
        d, m, y = (int(p) for p in value.split("/"))
        if y < 100:
            y += 2000
        return date(y, m, d)
    except ValueError:
        return None


def split_messages(raw: str) -> list[Message]:
    """Separa o texto colado em mensagens (linhas sem cabeçalho continuam a mensagem anterior)."""
    messages: list[Message] = []
    for line in _INVISIBLE.sub("", raw).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        header = None
        if m := _WEB.match(stripped):
            header = (m.group(3), _parse_date(m.group(2)), m.group(1), m.group(4))
        elif (m := _IOS.match(stripped)) or (m := _ANDROID.match(stripped)):
            header = (m.group(3), _parse_date(m.group(1)), m.group(2), m.group(4))
        if header:
            sender, msg_date, time, text = header
            messages.append(Message(sender=sender.strip().lstrip("~").strip(), date=msg_date, time=time, text=text))
        elif messages:
            messages[-1].text += "\n" + line
        elif stripped:
            messages.append(Message(sender=None, date=None, time=None, text=line))
    for msg in messages:
        msg.text = msg.text.strip()
    return [m for m in messages if m.text]


# ---------------------------------------------------------------- normalização

def _norm(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return text.lower()


_UNITS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
          "oito": 8, "nove": 9}
_TEENS = {"dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15,
          "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19}
_TENS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70,
         "oitenta": 80, "noventa": 90}
_ALL_WORDS = {**_UNITS, **_TEENS, **_TENS, "cem": 100}
_NUMBER_WORDS = re.compile(
    r"\b(" + "|".join(sorted(_TENS, key=len, reverse=True)) + r")\s+e\s+(" + "|".join(_UNITS) + r")\b"
    r"|\b(" + "|".join(sorted(_ALL_WORDS, key=len, reverse=True)) + r")\b"
)


def _words_to_digits(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        if m.group(1):
            return str(_TENS[m.group(1)] + _UNITS[m.group(2)])
        return str(_ALL_WORDS[m.group(3)])
    return _NUMBER_WORDS.sub(repl, text)


# Trechos com números que NÃO são quantidade.
_NOT_QUANTITY = [
    re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"),                  # datas 15/11, 15/11/26
    re.compile(r"\b\d{1,2}\s*[:h]\s*\d{2}\b"),                         # horários 11:30, 11h30
    re.compile(r"\b\d{1,2}\s*h(?:oras?|rs?)?\b"),                       # 11h, 11 horas
    re.compile(r"r\$\s*\d+(?:[.,]\d+)?|\b\d+(?:[.,]\d+)?\s*(?:reais|real|conto)\b"),  # dinheiro
    re.compile(r"\b\d+\s*[ºª°]?\s*opc(?:ao|oes)\b|\bopc(?:ao|oes)\s*(?:n[ºo°.]?\s*)?\d+\b"),  # "1 opção", "opção 2"
    re.compile(r"\b\d+\s*[ºª°]"),                                      # ordinais 1º
    re.compile(r"\d{6,}"),                                              # telefones / códigos
    re.compile(r"\b\d+\s*(?:kg|g|ml|l|litros?)\b"),                     # medidas
    re.compile(r"\b(?:lote|quadra|rua|n[ºo°]|numero|apto?|bloco)\s*\d+\b"),  # endereços
]

# Palavras-chave dos itens (texto já normalizado, sem acento).
_KEYWORDS: list[tuple[str, re.Pattern[str]]] = [
    (ProductKind.CAFE_MANHA, re.compile(r"\bcafes?\s+(?:da\s+)?manha\b|\bdesjejum\b")),
    (ProductKind.CAFE_TARDE, re.compile(r"\bcafes?\s+(?:da\s+)?tarde\b|\blanches?\s+(?:da\s+)?tarde\b")),
    ("CAFE_AMBIGUO", re.compile(r"\bcafes?\b|\blanches?\b")),
    (ProductKind.BEBIDA, re.compile(
        r"\brefri(?:s|gerantes?)?\b|\bcocas?(?:[\s-]+colas?)?\b|\bguarana?s?\b|\bfantas?\b|\bpepsis?\b"
        r"|\bkuats?\b|\bsucos?\b|\baguas?\b|\blatas?\b|\bbebidas?\b")),
    (ProductKind.MARMITA, re.compile(
        r"\balmoc(?:o|os|ar)\b|\bjant(?:a|as|ar|ares)\b|\bmarmit(?:a|as|ex|exs|inha|inhas)\b"
        r"|\bquentinhas?\b|\brefeic(?:ao|oes)\b|\bpratos?\b|\bcomidas?\b|\bpfs?\b")),
]

_RISK = re.compile(
    r"\b(mais|acrescent\w*|adicion\w*|aument\w*|cancel\w*|tir(?:a|ar|e|ou)|retir\w*|menos|troc\w*|amanha|ontem"
    r"|desconsider\w*|errad\w*|erro|corrig\w*|correcao|ao inves|so que|na verdade|ignora\w*)\b"
)
_MEDIA = re.compile(
    r"midia oculta|<midia|audio omitido|arquivo de midia|<anexado|\.opus\b|\bptt-|^audio$|^\s*[ -⯿]?\s*audio"
    r"|\bimagem ocultada\b|\bfigurinha omitida\b|\bmensagem de voz\b"
)

_NUMBER = re.compile(r"\b0*(\d{1,4})\b")
_SEGMENT_SPLIT = re.compile(r"\n|;|,|\.(?=\s)|\s+e\s+(?=\d)|\s+\+\s+|/(?=\s*\d)")

MAX_REASONABLE = 500

KIND_LABEL: dict[str, str] = {
    ProductKind.MARMITA: "Almoço/Janta",
    ProductKind.CAFE_MANHA: "Café da manhã",
    ProductKind.CAFE_TARDE: "Café da tarde",
    ProductKind.BEBIDA: "Refrigerante/bebida",
}


@dataclass
class Extraction:
    quantities: dict[str, int] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    mentioned_dates: list[date] = field(default_factory=list)
    is_media: bool = False

    def add(self, kind: str, qty: int) -> None:
        self.quantities[kind] = self.quantities.get(kind, 0) + qty


def _find_kinds(segment: str) -> list[tuple[int, str]]:
    """(posição, tipo) das palavras-chave do trecho, sem sobreposição (café da manhã ≠ café ambíguo)."""
    found: list[tuple[int, int, str]] = []
    for kind, pattern in _KEYWORDS:
        for m in pattern.finditer(segment):
            if any(s <= m.start() < e for s, e, _ in found):
                continue
            found.append((m.start(), m.end(), kind))
    return sorted((s, k) for s, _, k in found)


def extract_items(text: str, reference_year: int | None = None) -> Extraction:
    """Encontra quantidades por item numa mensagem."""
    result = Extraction()
    norm = _norm(text)

    if _MEDIA.search(norm.strip()):
        result.is_media = True
        result.reasons.append("áudio/mídia — escute no WhatsApp e digite a quantidade")
        return result

    for d in re.findall(r"\b(\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b", norm):
        parts = d.split("/")
        if len(parts) == 2 and reference_year:
            d = f"{d}/{reference_year}"
        parsed = _parse_date(d) if len(d.split("/")) == 3 else None
        if parsed:
            result.mentioned_dates.append(parsed)

    # Observações entre parênteses (ex.: "(só macarrão e feijão)") não são quantidades.
    result.notes = [n.strip() for n in re.findall(r"\(([^)]*)\)", text) if n.strip()]
    work = re.sub(r"\([^)]*\)", " ", norm)
    work = _words_to_digits(work)
    for pattern in _NOT_QUANTITY:
        work = pattern.sub(" ", work)

    risk = sorted({m.group(1) for m in _RISK.finditer(work)})
    if risk:
        result.reasons.append(f"contém \"{', '.join(risk)}\" — pode ser acréscimo, troca ou cancelamento")

    message_has_keyword = bool(_find_kinds(work))
    orphan_numbers: list[int] = []
    for segment in _SEGMENT_SPLIT.split(work):
        numbers = [(m.start(), int(m.group(1))) for m in _NUMBER.finditer(segment)]
        kinds = _find_kinds(segment)
        if not numbers:
            continue
        if len(numbers) == 1 and len(kinds) <= 1:
            qty = numbers[0][1]
            if kinds:
                _assign(result, kinds[0][1], qty)
            else:
                orphan_numbers.append(qty)
            continue
        # Vários números/itens no mesmo trecho: cada número fica com o item que vem logo depois dele
        # (ou logo antes, se não houver depois).
        used: set[int] = set()
        for pos, qty in numbers:
            after = [(p, k) for p, k in kinds if p > pos and p not in used]
            before = [(p, k) for p, k in kinds if p < pos and p not in used]
            chosen = after[0] if after else (before[-1] if before else None)
            if chosen is None:
                orphan_numbers.append(qty)
                continue
            used.add(chosen[0])
            _assign(result, chosen[1], qty)

    for qty in orphan_numbers:
        if message_has_keyword or len(orphan_numbers) > 1:
            result.reasons.append(f"número {qty} sem item identificado — confira")
        else:
            result.add(ProductKind.MARMITA, qty)
            result.reasons.append("item não informado — considerado Almoço/Janta")

    for kind, qty in result.quantities.items():
        if qty > MAX_REASONABLE:
            result.reasons.append(f"quantidade muito alta ({qty} de {KIND_LABEL.get(kind, kind)})")
        if qty == 0:
            result.reasons.append(f"quantidade zero de {KIND_LABEL.get(kind, kind)}")
    if not result.quantities and not result.reasons and _find_kinds(work):
        result.reasons.append("menciona itens mas sem quantidade — confira")
    return result


def _assign(result: Extraction, kind: str, qty: int) -> None:
    if kind == "CAFE_AMBIGUO":
        result.reasons.append(f"\"{qty} café/lanche\" sem dizer se é da manhã ou da tarde — "
                              "digite em Café da manhã ou Café da tarde")
        return
    result.add(kind, qty)
