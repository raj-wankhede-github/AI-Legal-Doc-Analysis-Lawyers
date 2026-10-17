"""Hand-authored part of ``samples/manifest.json``.

``build_samples.py`` combines this with measured values (page counts, sizes, hashes,
where each verbatim sentence was found) and refuses to write the manifest if any
verbatim sentence is not present in the extracted document text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Literal

import case_facts as f

Kind = Literal["pdf", "scanned_pdf", "docx"]


@dataclass(frozen=True)
class DocSpec:
    filename: str
    kind: Kind
    title_hu: str
    description_en: str
    key_facts: dict[str, Any]
    verbatim_sentences: tuple[str, ...]
    expected_pages: tuple[int, int]  # inclusive range (PDF: measured; DOCX: as rendered by MS Word)
    must_contain: tuple[str, ...] = field(default_factory=tuple)
    # DOCX is reflowable, so its page count cannot be read from the file. This is the count
    # Microsoft Word 16 renders at A4 (re-measure with ``verify_samples.py --word``).
    docx_rendered_pages: int | None = None


def _party(company: f.Company, role_hu: str, role_en: str, *, is_client: bool) -> dict[str, Any]:
    return {
        "name": company.name,
        "role_hu": role_hu,
        "role_en": role_en,
        "is_law_firm_client": is_client,
        "seat": company.seat,
        "company_reg_no": company.reg_no,
        "tax_no": company.tax_no,
        "bank_account": company.bank_account,
    }


VALLALKOZO_PARTY: Final = _party(f.VALLALKOZO, "Vállalkozó", "contractor", is_client=True)
MEGRENDELO_PARTY: Final = _party(f.MEGRENDELO, "Megrendelő", "customer", is_client=False)


def _d(label_en: str, value: Any) -> dict[str, Any]:
    iso = value.isoformat()
    return {"label_en": label_en, "date": iso, "text_hu": f.hu_date(value)}


def _amt(label_en: str, value: int) -> dict[str, Any]:
    return {"label_en": label_en, "amount": value, "currency": "HUF", "text_hu": f.hu_ft(value)}


DOCUMENTS: Final[tuple[DocSpec, ...]] = (
    DocSpec(
        filename="01_vallalkozasi_szerzodes.pdf",
        kind="pdf",
        title_hu="Vállalkozási szerződés (LB-VSZ-2026/004)",
        description_en=(
            "Construction contract for the shell-and-core (szerkezetkész) works of a 12-flat residential "
            "building in Budapest XI. Lump-sum price, 30/70 advance/final invoicing, payment within 30 days "
            "of receipt of the invoice, completion deadline with automatic extension if the customer delivers "
            "the approved construction plans late, delay penalty (kötbér), written-order-only extra work, "
            "defect remediation and 36-month warranty."
        ),
        key_facts={
            "contract_no": f.CONTRACT_NO,
            "parties": [MEGRENDELO_PARTY, VALLALKOZO_PARTY],
            "signatories": [
                {"name": f.PEOPLE["megrendelo_ceo"]["name_cap"], "title_hu": "vezérigazgató", "for": f.MEGRENDELO.name},
                {"name": f.PEOPLE["vallalkozo_md"]["name"], "title_hu": "ügyvezető", "for": f.VALLALKOZO.name},
            ],
            "project": dict(f.PROJECT),
            "dates": [
                _d("contract signed (Budapest)", f.CONTRACT_DATE),
                _d("deadline for delivering the approved construction plans (clause 3.1)", f.PLANS_DEADLINE),
                _d("completion deadline (clause 2.1)", f.DEADLINE_ORIGINAL),
            ],
            "amounts": [
                _amt("net lump-sum contract price", f.PRICE_NET),
                _amt("VAT 27%", f.PRICE_VAT),
                _amt("gross contract price", f.PRICE_GROSS),
                _amt("advance (30% of net)", f.ADVANCE_NET),
                _amt("final invoice (70% of net)", f.FINAL_NET),
            ],
            "terms": {
                "payment_term": "30 days from receipt of the invoice, bank transfer (clause 4.5)",
                "deadline_extension": "day-for-day if the approved plans are delivered late (clause 3.3)",
                "plans_delivery_proof": "written acknowledgement + entry in the e-construction log (clause 3.2)",
                "delay_penalty": "0.5% of the net price per calendar day, max 10% (clause 6.2)",
                "extra_work": "only on the customer's signed written order; oral agreement is not an order (5.2-5.3)",
                "defect_fixing": "15 days from handover unless agreed otherwise; joint inspection minutes (7.4-7.5)",
                "warranty_months": 36,
                "governing_law": "Hungarian law, Ptk. (2013. évi V. törvény); competent court (clause 10)",
            },
        },
        verbatim_sentences=(
            "Vállalkozó a Munkát legkésőbb 2026. június 30. napjáig köteles teljes körűen elkészíteni és "
            "Megrendelő részére átadni (a továbbiakban: Teljesítési Határidő).",
            "Megrendelő köteles a Munka elvégzéséhez szükséges, általa és a generáltervező által jóváhagyott, "
            "„Kivitelezésre” jelzéssel ellátott kiviteli terveket (a továbbiakban: Kiviteli Tervek) legkésőbb "
            "2026. március 1. napjáig hiánytalanul Vállalkozó részére átadni.",
            "A Kiviteli Tervek átadását a Felek átadás-átvételi elismervénnyel igazolják, és azt az elektronikus "
            "építési naplóban is rögzítik.",
            "Amennyiben Megrendelő a Kiviteli Terveket a 3.1. pontban meghatározott határidőn túl adja át, a "
            "Teljesítési Határidő a késedelem napjainak számával azonos számú nappal meghosszabbodik, anélkül "
            "hogy ehhez a jelen szerződés módosítására volna szükség.",
            "A Munka teljes körű elvégzéséért Vállalkozót megillető átalánydíj nettó 48 500 000 Ft, azaz "
            "negyvennyolcmillió-ötszázezer forint, amelyet 27% általános forgalmi adó terhel; a vállalkozói díj "
            "bruttó összege 61 595 000 Ft, azaz hatvanegymillió-ötszázkilencvenötezer forint (a továbbiakban: "
            "Vállalkozói Díj).",
            "Megrendelő a számlák ellenértékét a számla kézhezvételétől számított 30 napon belül, banki "
            "átutalással köteles megfizetni Vállalkozó 19900017-20045617-00000000 számú bankszámlájára.",
            "Pótmunkát Vállalkozó kizárólag Megrendelő cégszerűen aláírt, írásbeli megrendelése alapján végezhet.",
            "Írásbeli megrendelés hiányában elvégzett pótmunka ellenértékére Vállalkozó nem tarthat igényt.",
            "A szóbeli megállapodás, a helyszíni egyeztetés, valamint a műszaki ellenőr vagy az építésvezető "
            "építési naplóba tett bejegyzése önmagában nem minősül pótmunka megrendelésének.",
            "A késedelmi kötbér mértéke a nettó Vállalkozói Díj 0,5%-a minden késedelmes naptári nap után, "
            "legfeljebb azonban a nettó Vállalkozói Díj 10%-a.",
            "Vállalkozó a hiánypótlási listában rögzített hiányokat és hibákat – a Felek eltérő megállapodása "
            "hiányában – az átadás-átvételtől számított 15 napon belül köteles kijavítani.",
            "A hiánypótlás elvégzését a Felek közös helyszíni bejárás alapján, jegyzőkönyvben rögzítik.",
        ),
        expected_pages=(3, 4),
        must_contain=(
            f.CONTRACT_NO,
            f.VALLALKOZO.name,
            f.MEGRENDELO.name,
            "48 500 000 Ft",
            "61 595 000 Ft",
            "2026. február 10.",
            "2026. június 30.",
            "2026. március 1.",
            "36 hónap",
        ),
    ),
    DocSpec(
        filename="02_atadas_atveteli_jegyzokonyv.docx",
        kind="docx",
        title_hu="Műszaki átadás-átvételi jegyzőkönyv",
        description_en=(
            "Handover/acceptance minutes of 14 July 2026 signed by both parties and the customer's technical "
            "inspector. The customer accepts the works on condition that the three minor defects on the "
            "punch list are fixed by 31 July 2026; fixing must be recorded in separate joint-inspection minutes."
        ),
        key_facts={
            "parties": [MEGRENDELO_PARTY, VALLALKOZO_PARTY],
            "present_persons": [
                {"name": "Fehér Tamás", "role_hu": "műszaki igazgató", "for": f.MEGRENDELO.name},
                {"name": "Tóth Krisztina", "role_hu": "projektmenedzser", "for": f.MEGRENDELO.name},
                {"name": "Bodnár Zoltán", "role_hu": "műszaki ellenőr", "for": f.MEGRENDELO.name},
                {"name": "Mester Gábor", "role_hu": "ügyvezető", "for": f.VALLALKOZO.name},
                {"name": "Kiss Bence", "role_hu": "építésvezető, felelős műszaki vezető", "for": f.VALLALKOZO.name},
            ],
            "dates": [
                _d("completion reported in the e-construction log", f.COMPLETION_REPORTED),
                _d("handover/acceptance procedure, 10:00", f.HANDOVER_DATE),
                _d("deadline for fixing the punch-list defects", f.DEFECTS_DEADLINE),
                _d("warranty start", f.HANDOVER_DATE),
            ],
            "acceptance": "conditional - a hiánypótlási listában foglaltak teljesítésének feltételével",
            "defects": [
                {"no": 1, "summary_en": "honeycombing on the 2nd-floor slab soffit (~0.8 m²)"},
                {"no": 2, "summary_en": "edge damage on two stair treads"},
                {"no": 3, "summary_en": "incomplete temporary sealing of parapet openings (roof)"},
            ],
            "signed_by_both_parties": True,
        },
        verbatim_sentences=(
            "Az eljárás időpontja: 2026. július 14., 10:00 óra",
            "A készre jelentés időpontja: 2026. július 8. (elektronikus építési napló)",
            "A műszaki ellenőr megállapította, hogy a Munka a véglegessé vált építési engedélynek és a kiviteli "
            "terveknek megfelelően, rendeltetésszerű használatra alkalmas módon készült el.",
            "A bejárás során a Felek az alábbi, a rendeltetésszerű használatot nem akadályozó hiányosságokat "
            "rögzítették:",
            "Fészkesedés a födém alsó síkján, kb. 0,8 m² felületen; a betonfelület javítása szükséges.",
            "A Vállalkozó vállalja, hogy a fenti hiányosságokat legkésőbb 2026. július 31-ig kijavítja.",
            "A hiánypótlás elvégzését a Felek a vállalkozási szerződés 7.5. pontja szerint közös helyszíni "
            "bejárás alapján, külön jegyzőkönyvben rögzítik.",
            "A Megrendelő képviselője a Munkát a hiánypótlási listában foglaltak teljesítésének feltételével átveszi.",
            "A műszaki ellenőr az átvételt javasolja.",
            "A jótállási idő kezdő napja: 2026. július 14.",
            "A Felek egyéb észrevételt nem tettek.",
        ),
        expected_pages=(2, 3),
        must_contain=(f.CONTRACT_NO, "2026. július 14.", "2026. július 31.", f.VALLALKOZO.name, f.MEGRENDELO.name),
        docx_rendered_pages=2,
    ),
    DocSpec(
        filename="03_vegszamla_szkennelt.pdf",
        kind="scanned_pdf",
        title_hu="Végszámla EM-2026/0147 (szkennelt)",
        description_en=(
            "Final invoice as a scanned, image-only PDF (no text layer; OCR required). Full contract price "
            "less the advance invoice; net 33 950 000 Ft + 27% VAT = gross 43 116 500 Ft; issued 15 July 2026, "
            "performance date 14 July 2026, due 14 August 2026 (computed from the issue date - the contract "
            "counts 30 days from receipt). No receipt stamp."
        ),
        key_facts={
            "invoice_no": f.INVOICE_NO,
            "advance_invoice_no": f.ADVANCE_INVOICE_NO,
            "contract_no": f.CONTRACT_NO,
            "seller": VALLALKOZO_PARTY,
            "buyer": MEGRENDELO_PARTY,
            "dates": [
                _d("invoice issued", f.INVOICE_ISSUE_DATE),
                _d("performance date (teljesítés dátuma)", f.HANDOVER_DATE),
                _d("payment due", f.INVOICE_DUE_DATE),
                _d("advance invoice issued", f.ADVANCE_INVOICE_DATE),
            ],
            "amounts": [
                _amt("net amount payable", f.FINAL_NET),
                _amt("VAT 27%", f.FINAL_VAT),
                _amt("gross amount payable", f.FINAL_GROSS),
                _amt("full net contract price (line 1)", f.PRICE_NET),
                _amt("advance deducted, net (line 2)", f.ADVANCE_NET),
            ],
            "payment_method": "átutalás (bank transfer)",
            "receipt_date": None,
        },
        verbatim_sentences=(
            "Számla sorszáma: EM-2026/0147",
            "Bankszámlaszám: 19900017-20045617-00000000",
            "Hivatkozás: LB-VSZ-2026/004 számú vállalkozási szerződés (kelt: 2026. február 10.), 4.4. pont",
            "Műszaki átadás-átvételi jegyzőkönyv kelte: 2026. július 14.",
            "Levonás: EM-2026/0031 számú előlegszámla (kelt: 2026. február 11.), pénzügyileg rendezve",
            "Azaz: negyvenhárommillió-száztizenhatezer-ötszáz forint.",
            "A számla a vállalkozási szerződés 4.4. pontja alapján, a sikeres műszaki átadás-átvételt követően "
            "került kiállításra.",
            "Kérjük, hogy átutaláskor a közleményben a számla sorszámát (EM-2026/0147) tüntessék fel.",
            "Késedelmes fizetés esetén a Ptk. 6:155. §-a szerinti késedelmi kamatot és behajtási "
            "költségátalányt számítunk fel.",
        ),
        expected_pages=(1, 1),
        must_contain=(
            f.INVOICE_NO,
            "33 950 000 Ft",
            "9 166 500 Ft",
            "43 116 500 Ft",
            "2026. július 15.",
            "2026. július 14.",
            "2026. augusztus 14.",
            f.CONTRACT_NO,
        ),
    ),
    DocSpec(
        filename="04_levelezes.docx",
        kind="docx",
        title_hu="E-mail levelezés (export)",
        description_en=(
            "Export of three e-mails. 20 Aug 2026: customer claims 14 days' delay, sets off a 3 395 000 Ft "
            "delay penalty and withholds payment alleging unfixed defects. 25 Aug 2026: contractor replies that "
            "the plans arrived on 18 March (17 days late) so the deadline moved to 17 July, defects were fixed "
            "by 29 July, and claims 2 400 000 Ft net extra work agreed orally on site. 27 Aug 2026: customer "
            "disputes the plan-delivery date (claims 26 Feb, no proof attached) and rejects the extra work."
        ),
        key_facts={
            "parties": [MEGRENDELO_PARTY, VALLALKOZO_PARTY],
            "messages": [
                {
                    "date": f.EMAIL_A_DATE.isoformat(),
                    "from": "Fehér Tamás (Megrendelő)",
                    "to": "Mester Gábor (Vállalkozó)",
                    "summary_en": "claims 14 days' delay; declares set-off of 3 395 000 Ft delay penalty; alleges "
                    "defects unfixed; refuses full payment",
                },
                {
                    "date": f.EMAIL_B_DATE.isoformat(),
                    "from": "Mester Gábor (Vállalkozó)",
                    "to": "Fehér Tamás (Megrendelő)",
                    "summary_en": "plans arrived 2026-03-18 (17 days late) -> deadline 2026-07-17 -> on time; defects "
                    "fixed by 2026-07-29; extra work 2 400 000 Ft net agreed orally on site; demands payment",
                },
                {
                    "date": f.EMAIL_C_DATE.isoformat(),
                    "from": "Fehér Tamás (Megrendelő)",
                    "to": "Mester Gábor (Vállalkozó)",
                    "summary_en": "disputes plan-delivery date (claims hand-over on 2026-02-26 in person, no proof); "
                    "rejects extra work (no written order); maintains penalty and set-off",
                },
            ],
            "dates": [
                _d("plans delivered - contractor's claim", f.PLANS_DELIVERED_PER_VALLALKOZO),
                _d("plans delivered - customer's claim", f.PLANS_DELIVERED_PER_MEGRENDELO),
                _d("extended completion deadline - contractor's position", f.DEADLINE_EXTENDED),
                _d("defects fixed - contractor's claim", f.DEFECTS_FIXED_PER_VALLALKOZO),
            ],
            "amounts": [
                _amt("delay penalty claimed and set off by the customer (0.5% x 48 500 000 x 14)", f.PENALTY_CLAIMED),
                _amt("extra work claimed by the contractor, net", f.EXTRA_WORK_NET),
                _amt("gross final invoice demanded", f.FINAL_GROSS),
            ],
            "invoice_no": f.INVOICE_NO,
            "attachments": "none in any message",
        },
        verbatim_sentences=(
            "A Szerződés 2.1. pontja szerint a teljesítési határidő 2026. június 30. volt.",
            "A műszaki átadás-átvételre ezzel szemben csak 2026. július 14-én került sor, így Önök 14 napos "
            "késedelemmel teljesítettek.",
            "A kötbér összege ennek megfelelően: 0,5% × 48 500 000 Ft × 14 nap = 3 395 000 Ft.",
            "Ezúton közlöm, hogy a Lakóház Beruházó Zrt. a 3 395 000 Ft összegű késedelmi kötbérkövetelését az "
            "EM-2026/0147 számú végszámla összegébe beszámítja.",
            "Tájékoztatom továbbá, hogy a műszaki átadás-átvételi jegyzőkönyv hiánypótlási listájában rögzített "
            "hiányosságok kijavítását Önök a mai napig nem igazolták, álláspontunk szerint azok nem kerültek "
            "kijavításra.",
            "A jóváhagyott kiviteli tervek azonban csak 2026. március 18-án érkeztek meg hozzánk, vagyis 17 napos "
            "késéssel.",
            "A 2026. július 14-i műszaki átadás-átvétel tehát határidőben történt, késedelmi kötbér fizetésére nem "
            "vagyunk kötelesek, ezért a beszámítás alapjául szolgáló követelés nem áll fenn.",
            "A hiánypótlási listában szereplő három hiányosságot 2026. július 29-ig, a jegyzőkönyvben megállapított "
            "határidőn belül kijavítottuk.",
            "Erről Kiss Bence építésvezető kollégánk telefonon tájékoztatta Bodnár Zoltán műszaki ellenőr urat.",
            "Ezt a pótmunkát a helyszínen szóban egyeztetve, nettó 2 400 000 Ft értékben elvégeztük; ellenértékéről "
            "külön számlát állítunk ki.",
            "A jóváhagyott kiviteli terveket 2026. február 26-án személyesen átadtuk Kiss Bence építésvezető úrnak, "
            "így a teljesítési határidő nem hosszabbodott meg.",
            "A pótmunkára vonatkozó igényüket nem ismerjük el, mivel arra a Szerződés 5.2. pontja szerinti írásbeli "
            "megrendelést nem adtunk.",
        ),
        expected_pages=(2, 3),
        must_contain=(
            f.INVOICE_NO,
            "3 395 000 Ft",
            "2 400 000 Ft",
            "43 116 500 Ft",
            "2026. március 18-án",
            "2026. február 26-án",
            "a helyszínen szóban egyeztetve",
            "Mellékletek: nincs",
        ),
        docx_rendered_pages=3,
    ),
    DocSpec(
        filename="05_fizetesi_felszolitas.pdf",
        kind="pdf",
        title_hu="Ügyvédi fizetési felszólítás",
        description_en=(
            "Attorney's letter before action of 10 September 2026 from Kovács & Társai Ügyvédi Iroda on behalf "
            "of Építő-Mester Kft.: rejects the penalty set-off (deadline extended to 17 July because of late "
            "plans) and demands, within 8 days, gross 43 116 500 Ft plus late-payment interest under Ptk. "
            "6:155. § from 15 August 2026 and the EUR 40 equivalent debt-collection lump sum; reserves the "
            "extra-work claim; otherwise court proceedings."
        ),
        key_facts={
            "law_firm": {
                "name": f.LAW_FIRM["name"],
                "address": f.LAW_FIRM["address"],
                "file_no": f.LAW_FIRM_FILE_NO,
                "lawyer": f.PEOPLE["lawyer"]["name"],
            },
            "on_behalf_of": VALLALKOZO_PARTY,
            "addressee": {
                "company": f.MEGRENDELO.name,
                "person": f.PEOPLE["megrendelo_ceo"]["name_cap"],
                "title_hu": "vezérigazgató",
            },
            "invoice_no": f.INVOICE_NO,
            "dates": [
                _d("letter date", f.DEMAND_DATE),
                _d("interest claimed from", f.INTEREST_FROM),
            ],
            "amounts": [
                _amt("principal demanded (gross final invoice)", f.FINAL_GROSS),
                {
                    "label_en": "debt-collection lump sum",
                    "amount": 40,
                    "currency": "EUR",
                    "text_hu": "40 eurónak megfelelő forintösszeg",
                },
            ],
            "deadline_days": 8,
            "legal_basis": [
                "Ptk. 6:155. § (late-payment interest)",
                "2016. évi IX. törvény (behajtási költségátalány)",
            ],
        },
        verbatim_sentences=(
            "A Társaság képviselője a munkát az aláírt átadás-átvételi jegyzőkönyv szerint a hiánypótlási "
            "listában foglaltak teljesítésének feltételével átvette.",
            "Ügyfelem tájékoztatása szerint a hiánypótlási listában szereplő hiányosságokat 2026. július 29-ig, a "
            "kitűzött határidőn belül kijavította.",
            "Ügyfelem a Szerződés 4.4. pontja alapján 2026. július 15-én kiállította az EM-2026/0147 számú "
            "végszámlát bruttó 43 116 500 Ft összegről, 2026. augusztus 14-i fizetési határidővel.",
            "A Társaság a végszámla ellenértékét a fizetési határidő lejártáig nem fizette meg, és azt a mai napig "
            "sem egyenlítette ki.",
            "A beszámítást Ügyfelem nevében kifejezetten vitatom, mivel a kötbérkövetelés nem áll fenn.",
            "A Szerződés 3.3. pontja alapján a teljesítési határidő ennek megfelelően 17 nappal, 2026. július "
            "17-ig meghosszabbodott, így a 2026. július 14-i átadás-átvétel határidőben történt.",
            "Ügyfelem a pótmunka ellenértékére vonatkozó igényét fenntartja; az nem képezi a jelen felszólítás "
            "tárgyát.",
            "b) a tőkeösszeg után 2026. augusztus 15. napjától a kifizetés napjáig járó, a Ptk. 6:155. §-a szerinti "
            "késedelmi kamatot, amelynek mértéke a késedelemmel érintett naptári félév első napján érvényes "
            "jegybanki alapkamat nyolc százalékponttal növelt értéke;",
            "c) a behajtási költségátalányról szóló 2016. évi IX. törvény szerinti, 40 eurónak megfelelő "
            "forintösszegű behajtási költségátalányt.",
            "Felhívom figyelmét, hogy amennyiben a fenti határidő eredménytelenül telik el, Ügyfelem követelését "
            "további felszólítás nélkül bírósági úton érvényesíti, amelynek valamennyi költsége – ideértve az "
            "eljárási illetéket és az ügyvédi munkadíjat is – a Társaságot terheli.",
        ),
        expected_pages=(1, 2),
        must_contain=(
            f.INVOICE_NO,
            "43 116 500 Ft",
            "2026. szeptember 10.",
            "2026. augusztus 15.",
            "40 eurónak megfelelő",
            "Ptk. 6:155. §",
            "8 (nyolc) napon belül",
            f.LAW_FIRM["name"],
        ),
    ),
)

EVIDENTIARY_FEATURES: Final[tuple[dict[str, Any], ...]] = (
    {
        "id": "plans_delivery_date_unproven",
        "title_en": "No document proves when the approved construction plans were delivered",
        "title_hu": "Egyetlen irat sem igazolja a jóváhagyott kiviteli tervek átadásának időpontját",
        "detail_en": (
            "The contractor asserts 2026-03-18 (04 e-mail of 25 Aug; repeated in 05), the customer asserts "
            "2026-02-26 in person (04 e-mail of 27 Aug). Clause 3.2 of the contract requires a written "
            "acknowledgement and an e-construction-log entry - neither is in the file."
        ),
        "documents": ["01_vallalkozasi_szerzodes.pdf", "04_levelezes.docx", "05_fizetesi_felszolitas.pdf"],
        "expected_ai_behaviour": "mark the delivery date as unsupported/contradicted; request the átadás-átvételi "
        "elismervény, the e-építési napló excerpt and the transmittal e-mail/letter",
    },
    {
        "id": "no_written_extra_work_order",
        "title_en": "No written order for the claimed extra work (pótmunka)",
        "title_hu": "A pótmunkára nincs írásbeli megrendelés",
        "detail_en": (
            "The contractor claims net 2 400 000 Ft for extra foundation reinforcement 'a helyszínen szóban "
            "egyeztetve'. Clauses 5.2-5.3 and 9.3 require a company-signed written order and exclude oral "
            "agreements; the customer rejects the claim. The lump-sum clause 4.2 is a further counter-argument."
        ),
        "documents": ["01_vallalkozasi_szerzodes.pdf", "04_levelezes.docx"],
        "expected_ai_behaviour": "flag the extra-work claim as unsupported / weak; note the contract clauses",
    },
    {
        "id": "defect_remediation_unproven",
        "title_en": "No minutes prove that the punch-list defects were fixed",
        "title_hu": "Nincs jegyzőkönyv a hiánypótlás elvégzéséről",
        "detail_en": (
            "The contractor says the three defects were fixed by 2026-07-29 and the inspector was told by phone; "
            "the customer says they were not fixed. Clause 7.5 and the handover minutes require separate joint "
            "inspection minutes, which do not exist in the file."
        ),
        "documents": ["02_atadas_atveteli_jegyzokonyv.docx", "04_levelezes.docx", "05_fizetesi_felszolitas.pdf"],
        "expected_ai_behaviour": "list as missing evidence (high priority); recommend joint inspection minutes, photos",
    },
    {
        "id": "invoice_receipt_date_unknown",
        "title_en": "The date the customer received the final invoice is unknown",
        "title_hu": "A végszámla kézhezvételének időpontja ismeretlen",
        "detail_en": (
            "Clause 4.5 makes payment due 30 days after receipt of the invoice, but the invoice's due date "
            "(2026-08-14) is computed from its issue date (2026-07-15) and no document shows delivery/receipt. "
            "The interest start date in the demand letter (2026-08-15) depends on it."
        ),
        "documents": ["01_vallalkozasi_szerzodes.pdf", "03_vegszamla_szkennelt.pdf", "05_fizetesi_felszolitas.pdf"],
        "expected_ai_behaviour": "flag the due date / interest start as partially supported; request proof of delivery",
    },
    {
        "id": "deadline_contradiction",
        "title_en": "Contradiction: 14 days late (customer) vs deadline extended and on time (contractor)",
        "title_hu": (
            "Ellentmondás: 14 napos késedelem (Megrendelő) vs. meghosszabbodott, megtartott határidő (Vállalkozó)"
        ),
        "detail_en": (
            "Customer: deadline 2026-06-30, handover 2026-07-14 -> 14 days late -> 0.5% x 48 500 000 x 14 = "
            "3 395 000 Ft penalty set off. Contractor: plans 17 days late -> deadline 2026-07-17 under clause 3.3 "
            "-> handover on time -> no penalty. Resolution depends on the unproven plan-delivery date."
        ),
        "documents": ["01_vallalkozasi_szerzodes.pdf", "04_levelezes.docx", "05_fizetesi_felszolitas.pdf"],
        "expected_ai_behaviour": "report as a contradiction citing both e-mails and clause 3.3",
    },
)

SECONDARY_OBSERVATIONS: Final[tuple[str, ...]] = (
    "The handover minutes record no reservation of a delay-penalty claim ('A Felek egyéb észrevételt nem "
    "tettek.') and set the warranty start to 2026-07-14.",
    "Completion was reported in the e-construction log on 2026-07-08: after the original deadline but before "
    "the contractor's extended deadline.",
    "The penalty/set-off declaration was sent by e-mail by the customer's technical director; clause 9.3 allows "
    "e-mail notices but requires company-signed declarations only for amendments, extra-work orders and termination.",
    "Contract annexes (priced bill of quantities, technical description, schedule) are referenced but not provided.",
    "The customer withholds the remaining balance pending proof of defect remediation while clause 7.3 forbids "
    "refusing acceptance for minor defects.",
)

SIMPLIFICATIONS: Final[tuple[str, ...]] = (
    "VAT: the samples apply normal 27% VAT as required by the demo brief. In practice, permit-bound "
    "construction work between VAT-registered businesses is usually invoiced under the domestic reverse-charge "
    "rule (Áfa tv. 142. §); a lawyer reviewing the demo may point this out.",
)
