"""The Hungarian section composers (:data:`COMPOSERS`) and the generic composer.

Dedicated composers for the AI sections of the default payment-demand and statement-of-claim templates
(rich output for the sample case in ``samples/``), some sections of the statement of defence and the
legal opinion, and any ``dokumentumok`` / ``mellekletek`` section; every other section gets
:func:`generic`, which quotes the most relevant passages and marks the data its instructions ask for.
Anything a section needs but the documents lack becomes a ``[[HIÁNYZÓ: …]]`` marker.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from verdictum.ai.demo.drafting.corpus import DATE_RE, Corpus, Hit, stems
from verdictum.ai.demo.drafting.hu_facts import (
    BANK_RE,
    NBSP,
    POSTAL_RE,
    REG_NO_RE,
    TAX_NO_RE,
    Facts,
    Party,
    amount_value,
    hu_date,
    sentence_end,
    thousands,
    with_article,
)
from verdictum.ai.demo.drafting.writer import Writer, _h, _v
from verdictum.ai.provider import DemoContext, Passage
from verdictum.ai.schemas.drafting import missing_markers


# =========================================================================== Hungarian sections
def _assertion(hit: Hit | None) -> bool:
    return (
        hit is not None
        and re.search(
            r"tájékoztatása szerint|állítása szerint|álláspontunk szerint|álláspontja szerint",
            hit.text,
            re.IGNORECASE,
        )
        is not None
    )


@dataclass
class Section:
    key: str
    title: str
    instructions: str
    objective: str | None
    ctx: DemoContext
    corpus: Corpus
    facts: Facts

    @property
    def client(self) -> str:
        return self.facts.client or "[[HIÁNYZÓ: az ügyfél neve]]"

    @property
    def opponent(self) -> str:
        return self.facts.opponent or "[[HIÁNYZÓ: az ellenérdekű fél neve]]"

    @property
    def firm_name(self) -> str:
        return str(self.ctx.extras.get("firm_name") or "az iroda")

    def deadline_days(self, default: int) -> int:
        match = re.search(r"(\d{1,2})\s*(?:napon|nap)", str(self.ctx.extras.get("lawyer_instructions") or ""))
        return int(match.group(1)) if match and 1 <= int(match.group(1)) <= 90 else default


Composer = Callable[[Section, Writer], None]
_DAYS = {8: "8 (nyolc)", 15: "15 (tizenöt)", 30: "30 (harminc)"}


# ====================================================================== payment demand (fizetési felszólítás)
def ff_addressee(s: Section, w: Writer) -> None:
    party = s.facts.opponent_party
    lines = [s.opponent]
    if party.representative is not None:
        rep = party.representative.text
        lines.append(f"{rep[:1].upper()}{rep[1:]} részére")
    lines.append(_v(party.seat, "a címzett székhelye"))
    lines.append("Tértivevényes ajánlott küldeményként")
    w.add("\n".join(lines), _h(party.seat), _h(party.representative))


def ff_subject(s: Section, w: Writer) -> None:
    invoice = s.facts.invoice_no
    if invoice is not None:
        w.add(
            f"Tárgy: Fizetési felszólítás – {with_article(invoice.text)} számú végszámla kiegyenlítése",
            invoice.hit,
        )
        return
    contract = s.facts.contract_no
    if contract is not None:
        w.add(
            f"Tárgy: Fizetési felszólítás – {with_article(contract.text)} számú szerződésből eredő tartozás",
            contract.hit,
        )
        return
    w.add("Tárgy: Fizetési felszólítás – [[HIÁNYZÓ: a követelés jogcíme (számla vagy szerződés száma)]]")


def ff_intro(s: Section, w: Writer) -> None:
    party = s.facts.client_party
    representative = s.facts.opponent_party.representative
    w.add("Tisztelt Hölgyem/Uram!" if representative else "Tisztelt Címzett!", _h(representative))
    w.add(
        f"Alulírott, {with_article(s.firm_name)} ügyvédje, {with_article(s.client)} (székhely: "
        f"{_v(party.seat, 'az ügyfél székhelye')}; cégjegyzékszám: "
        f"{_v(party.reg_no, 'az ügyfél cégjegyzékszáma')}; "
        "a továbbiakban: Ügyfelem) meghatalmazott jogi képviselőjeként, a mellékelt meghatalmazás alapján az "
        "alábbiakról tájékoztatom Önöket.",
        _h(party.seat),
        _h(party.reg_no),
    )


def _contract_sentence(s: Section, subject: str | None = None) -> tuple[str, list[Hit | None]]:
    facts = s.facts
    if subject is None:
        subject = f"Ügyfelem és {with_article(s.opponent)} (a továbbiakban: Társaság)"
    details = [
        f"szerződésszám: {_v(facts.contract_no, 'a szerződés száma')}",
        f"kelt: {_v(facts.contract_date, 'a szerződés kelte')}",
    ]
    joined = "; ".join(details)
    text = f"{subject} között vállalkozási szerződés jött létre ({joined}; a továbbiakban: Szerződés)"
    if facts.net_price is not None:
        price = facts.net_price.text
        text += f", amelyben a felek nettó {price} vállalkozói díjban állapodtak meg"
    return text + ".", [_h(facts.contract_no), _h(facts.contract_date), _h(facts.net_price)]


def ff_facts(s: Section, w: Writer) -> None:
    facts = s.facts
    text, hits = _contract_sentence(s)
    w.add(text, *hits)

    handover = facts.handover
    performance = (
        f"Ügyfelem a Szerződés szerinti munkát elvégezte, a műszaki átadás-átvételre {handover.text} napján "
        "került sor."
        if handover is not None
        else "Ügyfelem a Szerződés szerinti munkát elvégezte; az átadás-átvétel napja: "
        "[[HIÁNYZÓ: az átadás-átvétel "
        "napja]]."
    )
    hits = [_h(handover)]
    if facts.acceptance is not None:
        performance += (
            " A Társaság a munkát a hiánypótlási listában foglaltak teljesítésének feltételével vette át."
        )
        hits.append(facts.acceptance)
    w.add(performance, *hits)

    if facts.defects_fixed is not None:
        match = DATE_RE.search(facts.defects_fixed.text)
        when = match.group(0) if match else "a kitűzött határidőn belül"
        w.add(
            f"Ügyfelem tájékoztatása szerint a hiánypótlási listában szereplő hiányosságokat {when} "
            "kijavította.",
            facts.defects_fixed,
            needs_review=True,
            note=(
                "Az ügyfél nyilatkozatán alapul; a kijavítást rögzítő közös bejárási jegyzőkönyv beszerzendő."
            ),
        )

    invoice, amount, issued, due = (
        facts.invoice_no,
        facts.invoice_amount,
        facts.invoice_issued,
        facts.due_date,
    )
    if invoice is not None:
        details = [
            f"kiállítás: {issued.text}" if issued else None,
            f"fizetési határidő: {hu_date(due[0])}" if due else None,
        ]
        joined = "; ".join(d for d in details if d)
        w.add(
            f"Ügyfelem {with_article(invoice.text)} számú végszámlát bruttó "
            f"{_v(amount, 'a számla összege')} összegről állította ki{f' ({joined})' if joined else ''}.",
            invoice.hit,
            due[1] if due else None,
        )
    else:
        w.add(
            "Ügyfelem a teljesítést követően végszámlát állított ki: [[HIÁNYZÓ: a végszámla száma, kelte és "
            "összege]]."
        )

    if (
        facts.nonpayment is not None
        and not _assertion(facts.nonpayment)
        and "megtagad" not in facts.nonpayment.text
    ):
        w.add(
            "A Társaság a végszámla ellenértékét a fizetési határidő lejártáig nem fizette meg, és azt a mai "
            "napig sem "
            "egyenlítette ki.",
            facts.nonpayment,
        )
    elif facts.nonpayment is not None:
        w.add("A Társaság a végszámla teljes összegének megfizetését megtagadta.", facts.nonpayment)
    else:
        w.add(
            "Ügyfelem tájékoztatása szerint a Társaság a végszámla ellenértékét a mai napig nem fizette meg.",
            needs_review=True,
            note=(
                "Az ügyfél nyilatkozatán alapul; a nemfizetést a dokumentumok nem igazolják "
                "(folyószámla-kivonat)."
            ),
        )


def ff_objections(s: Section, w: Writer) -> None:
    facts = s.facts
    raised = False
    if facts.setoff is not None:
        raised = True
        w.add(
            f"A Társaság a teljesítési határidő elmulasztására hivatkozva {facts.setoff.text} összegű "
            "késedelmi "
            "kötbért számított be a végszámla összegébe.",
            facts.setoff.hit,
            facts.delay_claim,
        )
        if facts.extension is not None:
            w.add(
                "A beszámítást Ügyfelem nevében vitatom, mivel a kötbérkövetelés nem áll fenn: a kiviteli "
                "tervek "
                "késedelmes átadása miatt a teljesítési határidő a Szerződés alapján "
                f"{facts.extension.text.removesuffix('.')}-ig meghosszabbodott, így az átadás-átvétel "
                "határidőben "
                "történt.",
                facts.extension_clause,
                facts.extension.hit,
                _h(facts.plans_late),
                needs_review=True,
                note=(
                    "A tervek átadásának időpontja vitatott"
                    + (" (a Társaság korábbi átadásra hivatkozik)" if facts.plans_disputed else "")
                    + "; az átadás-átvételi elismervényt vagy az e-napló bejegyzést be kell szerezni."
                ),
            )
        else:
            w.add(
                "A beszámítást Ügyfelem nevében vitatom; a kötbérkövetelés alaptalanságát alátámasztó "
                "körülmény: "
                "[[HIÁNYZÓ: a határidő-módosítást vagy a késedelem kimentését igazoló adat]].",
            )
    if facts.defects_disputed is not None:
        raised = True
        w.add(
            "A Társaság arra is hivatkozik, hogy a hiánypótlási listában rögzített hiányosságok kijavítását "
            "Ügyfelem "
            "nem igazolta.",
            facts.defects_disputed,
        )
        w.add(
            "Ügyfelem álláspontja szerint a hiányosságokat határidőben kijavította; ennek igazolására "
            "[[HIÁNYZÓ: a hiánypótlás elvégzését igazoló közös bejárási jegyzőkönyv]] szükséges.",
            facts.defects_fixed,
            needs_review=True,
            note="A kijavítás igazolása hiányzik; a Szerződés közös bejárási jegyzőkönyvet ír elő.",
        )
    if not raised:
        w.add(
            "A rendelkezésre álló dokumentumok alapján a Társaság a követeléssel szemben kifogást nem "
            "terjesztett elő.",
            needs_review=True,
            note="Ellenőrizendő: a dokumentumokból kifogás nem azonosítható.",
        )


def ff_demand(s: Section, w: Writer) -> None:
    facts = s.facts
    days = s.deadline_days(8)
    invoice, amount, due = facts.invoice_no, facts.invoice_amount, facts.due_date
    principal = (
        f"{with_article(invoice.text)} számú végszámla szerinti {_v(amount, 'a tőkeösszeg')} tőkeösszeget"
        if invoice is not None
        else "[[HIÁNYZÓ: a tőkeösszeg és jogcíme]] tőkeösszeget"
    )
    start = (
        f"{hu_date(due[0] + timedelta(days=1))} napjától"
        if due
        else "[[HIÁNYZÓ: a késedelem kezdő napja]] napjától"
    )
    items = [
        f"a) {principal};",
        f"b) a tőkeösszeg után {start} a kifizetés napjáig járó, a Ptk. 6:155. §-a szerinti késedelmi "
        "kamatot;",
        "c) a behajtási költségátalányról szóló 2016. évi IX. törvény szerinti, 40 eurónak megfelelő "
        "forintösszegű "
        "behajtási költségátalányt.",
    ]
    w.add(
        "Mindezek alapján Ügyfelem nevében felszólítom a Társaságot, hogy a jelen levél kézhezvételétől "
        "számított "
        f"{_DAYS.get(days, str(days))} napon belül fizesse meg Ügyfelem részére\n" + "\n".join(items),
        _h(invoice),
        due[1] if due else None,
        facts.interest,
        facts.lump_sum,
    )
    reference = f", a közleményben {with_article(invoice.text)} számlaszám feltüntetésével" if invoice else ""
    w.add(
        f"A fenti összegeket Ügyfelem {_v(facts.bank, 'az ügyfél bankszámlaszáma')} számú bankszámlájára "
        "kérem "
        f"átutalni{reference}.",
        _h(facts.bank),
    )


def ff_attachments(s: Section, w: Writer) -> None:
    lines = ["Mellékletek:", "1. ügyvédi meghatalmazás (másolat)"]
    hits: list[Hit | None] = []
    for number, (label, hit) in enumerate(s.facts.documents, start=2):
        lines.append(f"{number}. {label} (másolat)")
        hits.append(hit)
    if not hits:
        lines.append("2. [[HIÁNYZÓ: a követelést igazoló okiratok]]")
    w.add("\n".join(lines), *hits)


# ======================================================================== statement of claim (keresetlevél)
def _attachment_numbers(s: Section) -> dict[str, str]:
    """``document_ref -> "A/n."`` (A/1. is the power of attorney)."""
    numbers: dict[str, str] = {}
    for index, (_, hit) in enumerate(s.facts.documents, start=2):
        numbers.setdefault(hit.unit.passage.document_ref, f"A/{index}.")
    return numbers


def _evidence(s: Section, *hits: Hit | None) -> str:
    numbers = _attachment_numbers(s)
    labels = dict((h.unit.passage.document_ref, label) for label, h in s.facts.documents)
    refs = list(dict.fromkeys(h.unit.passage.document_ref for h in hits if h is not None))
    items = [f"{labels.get(ref, 'okirat')} – {numbers[ref]} melléklet" for ref in refs if ref in numbers]
    return f" (Bizonyíték: {'; '.join(items)})" if items else ""


def _claim_value(s: Section) -> tuple[int | None, Hit | None]:
    amount = s.facts.invoice_amount
    if amount is None:
        return None, None
    return amount_value(amount.text), amount.hit


def soc_court(s: Section, w: Writer) -> None:
    value, value_hit = _claim_value(s)
    seat = s.facts.opponent_party.seat
    note = (
        "Az eljáró bíróság a pertárgyérték (hatáskör, Pp. 20. § – ellenőrizendő) és az alperes székhelye "
        "alapján határozandó meg."
    )
    if value is not None:
        level = "törvényszéki" if value > 30_000_000 else "járásbírósági"
        note += f" A dokumentált követelés összege alapján {level} hatáskör valószínű"
        note += f"; az alperes székhelye: {sentence_end(seat.text)}" if seat is not None else "."
    w.add(
        "[[HIÁNYZÓ: az eljáró bíróság megnevezése]] részére\nÜgyszám: (a bíróság tölti ki)",
        value_hit,
        _h(seat),
        needs_review=True,
        note=note,
    )


def _party_block(w: Writer, label: str, name: str, party: Party, extra: str | None) -> None:
    who = "a felperes" if label == "Felperes" else "az alperes"
    lines = [
        f"{label}: {name}",
        f"székhely: {_v(party.seat, f'{who} székhelye')}",
        f"cégjegyzékszám: {_v(party.reg_no, f'{who} cégjegyzékszáma')}",
        f"adószám: {_v(party.tax_no, f'{who} adószáma')}",
    ]
    if party.representative is not None:
        lines.append(f"képviseli: {party.representative.text}")
    if extra:
        lines.append(extra)
    w.add("\n".join(lines), _h(party.seat), _h(party.reg_no), _h(party.tax_no), _h(party.representative))


def soc_parties(s: Section, w: Writer) -> None:
    _party_block(
        w,
        "Felperes",
        s.client,
        s.facts.client_party,
        f"jogi képviselője: {s.firm_name} (meghatalmazás: A/1. melléklet)",
    )
    _party_block(w, "Alperes", s.opponent, s.facts.opponent_party, None)


def soc_right(s: Section, w: Writer) -> None:
    facts = s.facts
    contract = facts.contract_no
    basis = (
        f"{with_article(contract.text)} számú vállalkozási szerződésből eredő"
        if contract is not None
        else "a felek között létrejött vállalkozási szerződésből eredő"
    )
    w.add(
        f"A felperes az alperessel szemben {basis} vállalkozói díj és járulékai megfizetése iránt indít "
        "pert.",
        _h(contract),
    )
    amount = facts.invoice_amount
    if amount is not None and facts.invoice_no is not None:
        w.add(
            f"A pertárgy értéke {amount.text}, amely {with_article(facts.invoice_no.text)} "
            "számú végszámla kiegyenlítetlen bruttó összege; a késedelmi kamat és a perköltség a pertárgy "
            "értékébe nem "
            "számít bele.",
            amount.hit,
        )
    else:
        w.add("A pertárgy értéke: [[HIÁNYZÓ: a pertárgy értéke és számítási módja]].")


def soc_relief(s: Section, w: Writer) -> None:
    facts = s.facts
    amount, due = facts.invoice_amount, facts.due_date
    start = (
        f"{hu_date(due[0] + timedelta(days=1))} napjától"
        if due
        else "[[HIÁNYZÓ: a késedelmi kamat kezdő napja]] napjától"
    )
    w.add(
        "Kérem, hogy a Tisztelt Bíróság kötelezze az alperest, hogy 15 napon belül fizessen meg a "
        "felperesnek "
        f"{_v(amount, 'a tőkeösszeg')} tőkét, ennek {start} a kifizetés napjáig járó, a Ptk. 6:155. §-a "
        "szerinti "
        "késedelmi kamatát, 40 eurónak megfelelő forintösszegű behajtási költségátalányt, valamint a "
        "perköltséget.",
        _h(amount),
        due[1] if due else None,
        facts.interest,
    )


def soc_facts(s: Section, w: Writer) -> None:
    facts = s.facts
    number = 0

    def add(text: str, *hits: Hit | None, needs_review: bool = False, note: str | None = None) -> None:
        nonlocal number
        number += 1
        w.add(f"{number}. {text}{_evidence(s, *hits)}", *hits, needs_review=needs_review, note=note)

    text, hits = _contract_sentence(s, "A felperes és az alperes")
    add(text, *hits)
    if facts.handover is not None:
        add(
            f"A felperes a munkát elvégezte; a műszaki átadás-átvételre {facts.handover.text} napján került "
            "sor.",
            facts.handover.hit,
            facts.acceptance,
        )
    if facts.invoice_no is not None:
        due = facts.due_date
        add(
            f"A felperes {with_article(facts.invoice_no.text)} számú végszámlát bruttó "
            f"{_v(facts.invoice_amount, 'a számla összege')} összegről állította ki"
            + (f", {hu_date(due[0])} fizetési határidővel." if due else "."),
            facts.invoice_no.hit,
            due[1] if due else None,
        )
    if facts.nonpayment is not None:
        add("Az alperes a végszámla ellenértékét nem fizette meg.", facts.nonpayment)
    if facts.setoff is not None:
        add(
            f"Az alperes {facts.setoff.text} összegű késedelmi kötbérkövetelést számított be a végszámla "
            "összegébe.",
            facts.setoff.hit,
        )
        if facts.extension is not None:
            add(
                "A felperes álláspontja szerint a kiviteli tervek késedelmes átadása miatt a teljesítési "
                "határidő "
                f"{facts.extension.text.removesuffix('.')}-ig meghosszabbodott, ezért késedelem nem áll "
                "fenn.",
                facts.extension_clause,
                facts.extension.hit,
                _h(facts.plans_late),
                needs_review=True,
                note=(
                    "A tervátadás időpontja vitatott; átadás-átvételi elismervény vagy e-napló bejegyzés "
                    "szükséges."
                ),
            )
    if facts.defects_fixed is not None:
        add(
            "A felperes előadása szerint a hiánypótlási listában rögzített hiányosságokat határidőben "
            "kijavította.",
            facts.defects_fixed,
            needs_review=True,
            note="Bizonyítandó: a kijavítást rögzítő közös bejárási jegyzőkönyv nem áll rendelkezésre.",
        )
    if facts.demand_letter is not None:
        when = f" ({facts.demand_date.text})" if facts.demand_date else ""
        add(
            f"A felperes jogi képviselője útján fizetési felszólítást küldött az alperesnek{when}, amely "
            "eredménytelen "
            "maradt.",
            facts.demand_letter,
            _h(facts.demand_date),
        )
    if number == 0:
        w.add("[[HIÁNYZÓ: a keresetet megalapozó tények és bizonyítékok]]")


def soc_legal(s: Section, w: Writer) -> None:
    facts = s.facts
    w.add(
        "A felek között vállalkozási szerződés jött létre, amely alapján a felperes a mű elkészítésére, az "
        "alperes "
        "a vállalkozói díj megfizetésére köteles (Ptk. 6:238. § – ellenőrizendő). A felperes a munkát "
        "elvégezte és "
        "átadta, ezért a vállalkozói díj esedékessé vált.",
        _h(facts.contract_no),
        _h(facts.handover),
        needs_review=True,
        note="A díj esedékességére vonatkozó Ptk.-szakaszok pontos megjelölése ellenőrizendő.",
    )
    w.add(
        "Az alperes a fizetési határidő elmulasztásával késedelembe esett, ezért a tőkeösszeg után a Ptk. "
        "6:155. §-a "
        "szerinti késedelmi kamatot, továbbá a behajtási költségátalányról szóló 2016. évi IX. törvény "
        "szerinti "
        "behajtási költségátalányt is köteles megfizetni.",
        facts.interest,
        facts.due_date[1] if facts.due_date else None,
    )
    if facts.setoff is not None:
        w.add(
            "Az alperes által beszámított késedelmi kötbér (Ptk. 6:186. §) nem áll fenn, mert a teljesítési "
            "határidő a "
            "Szerződés alapján meghosszabbodott; nem létező követeléssel beszámítani nem lehet (Ptk. 6:49. § "
            "– "
            "ellenőrizendő).",
            facts.extension_clause,
            needs_review=True,
            note="A beszámítás és a kötbér szabályainak hivatkozása ellenőrizendő.",
        )


def soc_jurisdiction(s: Section, w: Writer) -> None:
    value, value_hit = _claim_value(s)
    seat = s.facts.opponent_party.seat
    if value is not None:
        level = "a törvényszék" if value > 30_000_000 else "a járásbíróság"
        comparison = "meghaladja" if value > 30_000_000 else "nem haladja meg"
        w.add(
            f"A pertárgy értéke ({thousands(value)}{NBSP}Ft) {comparison} a harmincmillió forintot, ezért a "
            f"per {level} hatáskörébe tartozik (Pp. 20. § – ellenőrizendő).",
            value_hit,
            needs_review=True,
            note="A hatásköri szabály ellenőrizendő.",
        )
    else:
        w.add("A hatáskör a pertárgy értékétől függ: [[HIÁNYZÓ: a pertárgy értéke]].")
    w.add(
        "Az illetékesség az alperes székhelyéhez igazodik (általános illetékesség); az alperes székhelye: "
        f"{sentence_end(_v(seat, 'az alperes székhelye'))}",
        _h(seat),
        s.facts.forum_clause,
        needs_review=True,
        note="Az illetékes bíróság megnevezése ellenőrizendő.",
    )


def soc_fee(s: Section, w: Writer) -> None:
    value, value_hit = _claim_value(s)
    w.add(
        "Az eljárási illeték összege [[HIÁNYZÓ: az eljárási illeték összege]], amelyet a felperes a "
        "keresetlevél "
        "benyújtásával egyidejűleg elektronikus úton fizet meg.",
        needs_review=True,
        note="Az illetéket az ügyvédnek kell kiszámítania.",
    )
    if value is not None:
        w.add(f"Az illeték alapja a pertárgy értéke: {thousands(value)}{NBSP}Ft.", value_hit)


def soc_other(s: Section, w: Writer) -> None:
    facts = s.facts
    if facts.demand_letter is not None:
        when = f" ({facts.demand_date.text})" if facts.demand_date else ""
        w.add(
            "A felperes a per megindítását megelőzően jogi képviselője útján írásban felszólította az "
            "alperest a "
            f"teljesítésre{when}; a felszólítás eredménytelen maradt.",
            facts.demand_letter,
            _h(facts.demand_date),
        )
    else:
        w.add("A per előtti egyeztetés: [[HIÁNYZÓ: a fizetési felszólítás és kézbesítésének napja]].")
    w.add(
        "A felperes jogi képviselővel jár el; a bírósággal jogi képviselője útján elektronikus úton tart "
        "kapcsolatot."
    )


def soc_attachments(s: Section, w: Writer) -> None:
    lines = ["A/1. ügyvédi meghatalmazás"]
    hits: list[Hit | None] = []
    numbers = _attachment_numbers(s)
    for label, hit in s.facts.documents:
        lines.append(f"{numbers[hit.unit.passage.document_ref]} {label}")
        hits.append(hit)
    lines.append(f"A/{len(s.facts.documents) + 2}. [[HIÁNYZÓ: az illeték megfizetésének igazolása]]")
    w.add("\n".join(lines), *hits)


# =========================================================================== shared / generic
def documents_reviewed(s: Section, w: Writer) -> None:
    documents = s.facts.documents
    if not documents:
        w.add("[[HIÁNYZÓ: a vizsgált dokumentumok]]")
        return
    w.add(
        "\n".join(f"{i}. {label}" for i, (label, _) in enumerate(documents, start=1)),
        *(h for _, h in documents),
    )
    w.add("A jogi vélemény kizárólag a fenti dokumentumokon és az ügyfél által közölt információkon alapul.")


# Data a template marks as possibly missing that the documents can visibly contain: the example marker is
# only emitted when no such value occurs in the passages.
_DETECTABLE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cégjegyzékszám", REG_NO_RE),
    ("adószám", TAX_NO_RE),
    ("székhely", POSTAL_RE),
    ("bankszámla", BANK_RE),
)


def instruction_markers(s: Section) -> list[str]:
    """The ``[[HIÁNYZÓ: …]]`` examples of the section instructions that the documents do not resolve."""
    result: list[str] = []
    for description in missing_markers(s.instructions):
        if not description or description == "…" or "short Hungarian" in description:
            continue
        lowered = description.lower()
        resolved = any(
            word in lowered and any(pattern.search(u.text) for u in s.corpus.units)
            for word, pattern in _DETECTABLE
        )
        if not resolved and description not in result:
            result.append(description)
    return result


def document_label(s: Section, passage: Passage) -> str:
    labels = {hit.unit.passage.document_ref: label for label, hit in s.facts.documents}
    label = labels.get(passage.document_ref, passage.filename)
    return label[:1].upper() + label[1:]


def revision_source(s: Section, passage: Passage) -> str:
    """How a revision paragraph names its source inside a sentence: ``a Vállalkozási szerződés
    (LB-VSZ-2026/004; A/2. melléklet, 2. oldal)`` — the document's name and exhibit, never a file name."""
    labels = {hit.unit.passage.document_ref: label for label, hit in s.facts.documents}
    label = labels.get(passage.document_ref)
    if label is None:
        return f"{with_article(passage.filename)} ({passage.page_label})"
    exhibit = _attachment_numbers(s).get(passage.document_ref)
    where = f"{exhibit} melléklet, {passage.page_label}" if exhibit else passage.page_label
    named = label if label.casefold().startswith(("a ", "az ")) else with_article(label)
    if named.endswith(")"):
        return f"{named[:-1]}; {where})"
    return f"{named} ({where})"


def generic(s: Section, w: Writer) -> None:
    # Template instructions may be written in English; their Hungarian legal terms (words with Hungarian
    # accents, e.g. "beszámítás", "kötbér") and the section title drive the passage selection.
    hungarian_terms = " ".join(re.findall(r"\b\w*[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]\w*\b", s.instructions))
    terms = stems(s.title) | stems(hungarian_terms)
    hits = s.corpus.relevant(terms, limit=3)
    for hit in hits:
        passage = hit.unit.passage
        w.add(f"{document_label(s, passage)} ({passage.page_label}) szerint: „{hit.quote()}”", hit)
    markers = instruction_markers(s)
    for marker in markers:
        w.add(f"[[HIÁNYZÓ: {marker}]]")
    if not hits and not markers:
        w.add(f"[[HIÁNYZÓ: a(z) „{s.title}” szakaszhoz szükséges adatok a dokumentumokban nem találhatók]]")


# ====================================================================== defence (ellenkérelem) / opinion
def defence_court(s: Section, w: Writer) -> None:
    w.add(
        "[[HIÁNYZÓ: az eljáró bíróság megnevezése]]\nÜgyszám: [[HIÁNYZÓ: a bírósági ügyszám]]",
        needs_review=True,
        note="A bíróság és az ügyszám a kézbesített keresetlevélből vagy végzésből töltendő ki.",
    )


def defence_parties(s: Section, w: Writer) -> None:
    _party_block(w, "Felperes", s.opponent, s.facts.opponent_party, None)
    _party_block(
        w,
        "Alperes",
        s.client,
        s.facts.client_party,
        f"jogi képviselője: {s.firm_name} (meghatalmazás: B/1. melléklet)",
    )


def defence_intro(s: Section, w: Writer) -> None:
    w.add(
        "Az alperes jogi képviselője útján a felperes keresetlevelére a Tisztelt Bíróság által kitűzött "
        "határidőn belül az alábbi írásbeli ellenkérelmet terjeszti elő. A keresetlevél kézbesítésének "
        "napja: "
        "[[HIÁNYZÓ: a keresetlevél kézbesítésének napja]]."
    )


def defence_objection(s: Section, w: Writer) -> None:
    w.add(
        "Az alperes a rendelkezésre álló dokumentumok alapján pergátló kifogást nem terjeszt elő.",
        needs_review=True,
        note="Ellenőrizendő: a dokumentumokból perakadály nem azonosítható.",
    )


def defence_request(s: Section, w: Writer) -> None:
    w.add(
        "Kérem, hogy a Tisztelt Bíróság a keresetet utasítsa el, és kötelezze a felperest az alperes "
        "perköltségének megfizetésére.",
        needs_review=True,
        note="Ellenőrizendő, hogy az alperes a követelés bármely részét elismeri-e.",
    )


def opinion_questions(s: Section, w: Writer) -> None:
    guidance = [
        line.strip(" -•\t")
        for line in str(s.ctx.extras.get("lawyer_instructions") or "").splitlines()
        if line.strip(" -•\t")
    ]
    intro = f"Jelen jogi véleményt {with_article(s.client)} megbízásából, az alábbi kérdésekben készítettük:"
    if guidance:
        questions = "\n".join(f"{i}. {q}" for i, q in enumerate(guidance[:10], start=1))
        w.add(f"{intro}\n{questions}")
    else:
        w.add(
            f"{intro}\n1. [[HIÁNYZÓ: a megbízó által feltett jogkérdések]]",
            needs_review=True,
            note="A vélemény tárgyát (kérdéseit) az ügyvédnek kell rögzítenie.",
        )


COMPOSERS: dict[tuple[str | None, str], Composer] = {
    ("fizetesi_felszolitas", "cimzett"): ff_addressee,
    ("fizetesi_felszolitas", "targy"): ff_subject,
    ("fizetesi_felszolitas", "bevezetes"): ff_intro,
    ("fizetesi_felszolitas", "tenyallas"): ff_facts,
    ("fizetesi_felszolitas", "kifogasok"): ff_objections,
    ("fizetesi_felszolitas", "felszolitas"): ff_demand,
    ("fizetesi_felszolitas", "mellekletek"): ff_attachments,
    ("keresetlevel", "birosag"): soc_court,
    ("keresetlevel", "felek"): soc_parties,
    ("keresetlevel", "erveny_jog"): soc_right,
    ("keresetlevel", "kereseti_kerelem"): soc_relief,
    ("keresetlevel", "tenyek"): soc_facts,
    ("keresetlevel", "jogi_indokolas"): soc_legal,
    ("keresetlevel", "hataskor_illetekesseg"): soc_jurisdiction,
    ("keresetlevel", "illetek"): soc_fee,
    ("keresetlevel", "egyeb_nyilatkozatok"): soc_other,
    ("keresetlevel", "mellekletek"): soc_attachments,
    ("ellenkerelem", "birosag"): defence_court,
    ("ellenkerelem", "felek"): defence_parties,
    ("ellenkerelem", "bevezetes"): defence_intro,
    ("ellenkerelem", "perakadaly"): defence_objection,
    ("ellenkerelem", "erdemi_ellenkerelem"): defence_request,
    ("jogi_velemeny", "kerdesek"): opinion_questions,
    (None, "dokumentumok"): documents_reviewed,
    (None, "mellekletek"): ff_attachments,
}
