"""The fictional demo data: the demo sets, their firms, users, cases, drafts and the illustrative history.

Every person, firm, company and address is fictional. The set ``hu`` holds the two Hungarian firms
(:data:`FIRM_A`, :data:`FIRM_B`; ``samples/``), the set ``in`` the Indian firm (:data:`FIRM_C`;
``samples/in``). Each set is complete when the ``seed.completed`` audit event of its marker firm exists.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from verdictum.legal_content.hu_taxonomy import HU_TAXONOMY
from verdictum.legal_content.in_templates import S138_COMPLAINT_EN, S138_COMPLAINT_MR
from verdictum.models import DEFAULT_LOCALE
from verdictum.schemas.cases import CaseCreate

COMPLETED_ACTION: Final = "seed.completed"

SEED_SETS: Final = ("hu", "in")
"""The demo sets: ``hu`` (the Hungarian firms, ``samples/``) and ``in`` (the Indian firm, ``samples/in``)."""


# =========================================================================== demo data (all fictional)
TAXONOMY: Final[tuple[tuple[str, str, str, str], ...]] = tuple(
    (item.kind, item.key, item.labels["hu"], item.labels["en"]) for item in HU_TAXONOMY
)
"""The Hungarian firms' categories ``(kind, key, label_hu, label_en)``, in display order: the Hungarian
profile's taxonomy (:data:`verdictum.legal_content.hu_taxonomy.HU_TAXONOMY`)."""

Moment = tuple[int, int, int]
"""A point of the illustrative history: ``(working days before the seed day, hour UTC, minute)``."""


@dataclass(frozen=True)
class HearingSpec:
    """A hearing of a demo case, dated relative to the seed day so that the diary always has past and coming
    hearings (India profile)."""

    days: int
    """Working days (Monday to Friday) from the seed day: negative for a past hearing, 0 for today."""
    time: str | None
    """The court's local time ``HH:MM`` (Asia/Kolkata), or ``None`` when not known."""
    purpose: str
    outcome: str | None = None
    """What happened (past hearings only)."""


@dataclass(frozen=True)
class UserSpec:
    email: str
    full_name: str
    role: str
    mfa: bool = False
    """Two-factor sign-in on, with a random TOTP secret stored only encrypted and never shown: the account
    shows an MFA-protected colleague in the user list and cannot be used to sign in."""
    last_login: Moment | None = None
    """Illustrative last sign-in (history only); ``None`` = never, or the real sign-in later."""
    locale: str = DEFAULT_LOCALE
    """Interface language (the Hungarian demo accounts open in English; Magyar is in the language menu)."""


@dataclass(frozen=True)
class CaseSpec:
    title: str
    reference_no: str
    case_type: str
    procedural_stage: str
    client_name: str | None
    opposing_party: str | None
    description: str
    created_by: str
    opened: Moment
    """Illustrative creation time (history only)."""
    touched: Moment | None = None
    """Illustrative last change (history only); ``None`` keeps the mapped time of the last real change."""
    members: tuple[tuple[str, str], ...] = ()
    """``(e-mail, case role)`` pairs besides the creator, who becomes the owner."""
    status: str = "open"
    content_language: str | None = None
    """Case language; ``None`` = the firm default (Hungarian firms: ``hu``)."""
    court: Mapping[str, str] | None = None
    """Court details (India profile): ``court_name`` to ``opposing_advocate``; ``filing_date`` is a fixed
    fictional ISO day."""
    hearings: tuple[HearingSpec, ...] = ()
    """The hearing diary (India profile), oldest first."""
    calendar: tuple[str, ...] = ()
    """Members (e-mails) who also put the case into their own calendar (India profile, FU-50); the creator
    of the hearings gets it by adding them."""

    def request(self) -> CaseCreate:
        """The ``POST /api/cases`` body (validated like a request)."""
        fields: dict[str, Any] = {
            "title": self.title,
            "reference_no": self.reference_no,
            "case_type": self.case_type,
            "procedural_stage": self.procedural_stage,
            "client_name": self.client_name,
            "opposing_party": self.opposing_party,
            "description": self.description,
        }
        if self.content_language is not None:
            fields["content_language"] = self.content_language
        if self.court is not None:
            fields.update(self.court)
        return CaseCreate.model_validate(fields)


@dataclass(frozen=True)
class FirmSpec:
    name: str
    slug: str
    monthly_ai_budget_usd: Decimal | None
    users: tuple[UserSpec, ...]
    invitations: tuple[tuple[str, str], ...]
    cases: tuple[CaseSpec, ...]
    founded: Moment
    """Illustrative time the firm, its users, categories and templates were set up (history only)."""
    legal_profile: str = "hu"
    default_content_language: str | None = None
    """``None`` = the profile default."""
    ocr_vision_fallback: bool | None = None
    """``None`` = the profile default (``hu``: on, ``in``: off)."""


ADMIN_A: Final = "admin@kovacs-tarsai.example"
LAWYER_A: Final = "lawyer@kovacs-tarsai.example"
ASSISTANT_A: Final = "assistant@kovacs-tarsai.example"
MFA_LAWYER_A: Final = "toth.marton@kovacs-tarsai.example"
ADMIN_B: Final = "admin@horvath-legal.example"

FIRM_A: Final = FirmSpec(
    name="Kovács & Társai Ügyvédi Iroda",
    slug="kovacs-tarsai",
    monthly_ai_budget_usd=Decimal("50.00"),
    users=(
        UserSpec(ADMIN_A, "Dr. Kovács Anna", "admin"),
        UserSpec(LAWYER_A, "Dr. Szabó Péter", "lawyer", last_login=(1, 14, 20)),
        UserSpec(ASSISTANT_A, "Nagy Eszter", "assistant", last_login=(2, 7, 5)),
        UserSpec(MFA_LAWYER_A, "Dr. Tóth Márton", "lawyer", mfa=True, last_login=(1, 6, 50)),
    ),
    invitations=(("gyakornok@kovacs-tarsai.example", "lawyer"),),
    founded=(34, 7, 40),
    cases=(
        CaseSpec(
            title="Ipari Gépház Kft. kontra Fémszerkezet Zrt. — szavatossági igény (fellebbezés)",
            reference_no="KT/2025/1187",
            case_type="gazdasagi",
            procedural_stage="masodfoku",
            client_name="Ipari Gépház Kft.",
            opposing_party="Fémszerkezet Zrt.",
            description=(
                "Hibás teljesítés miatti árleszállítási igény; az elsőfokú ítélet ellen benyújtott "
                "fellebbezés elbírálása lezárult."
            ),
            created_by=LAWYER_A,
            opened=(32, 8, 15),
            touched=(9, 13, 5),
            members=((ADMIN_A, "editor"),),
            status="closed",
        ),
        CaseSpec(
            title="Napfény Agrár Zrt. — környezetvédelmi bírság bírósági felülvizsgálata",
            reference_no="KT/2026/0367",
            case_type="kozigazgatasi",
            procedural_stage="elsofoku",
            client_name="Napfény Agrár Zrt.",
            opposing_party="Mintavárosi Kormányhivatal",
            description=(
                "Közigazgatási per a hatóság által kiszabott környezetvédelmi bírság ellen; a keresetlevél "
                "határidőben benyújtva, a tárgyalás kitűzésére várunk."
            ),
            created_by=MFA_LAWYER_A,
            opened=(26, 13, 30),
            touched=(7, 11, 25),
            members=((ADMIN_A, "editor"),),
        ),
        CaseSpec(
            title="Zöldfa Logisztika Kft. — munkaviszony munkáltatói felmondásának jogszerűsége",
            reference_no="KT/2026/0388",
            case_type="munkajog",
            procedural_stage="peren_kivuli",
            client_name="Zöldfa Logisztika Kft.",
            opposing_party=None,
            description=(
                "Jogi vélemény a raktárvezető munkaviszonyának munkáltatói felmondással történő "
                "megszüntetéséről: a felmondás indokolása, a felmondási idő és a végkielégítés kérdése."
            ),
            created_by=ADMIN_A,
            opened=(22, 9, 20),
            touched=(2, 14, 10),
            members=((ASSISTANT_A, "editor"),),
        ),
        CaseSpec(
            title="Dunapart Irodaház Kft. kontra Pixelműhely Bt. — bérleti díj behajtása",
            reference_no="KT/2026/0425",
            case_type="polgari",
            procedural_stage="vegrehajtas",
            client_name="Dunapart Irodaház Kft.",
            opposing_party="Pixelműhely Bt.",
            description=(
                "Hat havi elmaradt irodabérleti díj és közös költség behajtása; a jogerős fizetési meghagyás "
                "alapján a végrehajtási eljárás folyamatban van."
            ),
            created_by=LAWYER_A,
            opened=(12, 10, 5),
            touched=(1, 8, 45),
            members=((ASSISTANT_A, "editor"),),
        ),
    ),
)

FIRM_B: Final = FirmSpec(
    name="Horváth Legal Kft.",
    slug="horvath-legal",
    monthly_ai_budget_usd=None,
    users=(UserSpec(ADMIN_B, "Dr. Horváth Gábor", "admin", last_login=(3, 9, 30)),),
    invitations=(),
    founded=(31, 9, 0),
    cases=(
        CaseSpec(
            title="Kisvárosi Pékség Kft. — beszállítói keretszerződés felülvizsgálata",
            reference_no="HL/2026/0007",
            case_type="polgari",
            procedural_stage="peren_kivuli",
            client_name="Kisvárosi Pékség Kft.",
            opposing_party=None,
            description="A liszt beszállítói keretszerződés felmondási és kötbérszabályainak áttekintése.",
            created_by=ADMIN_B,
            opened=(23, 10, 0),
            touched=(4, 15, 10),
        ),
    ),
)

SAMPLE_CASE_CREATOR: Final = LAWYER_A
SAMPLE_CASE_MEMBERS: Final = ((ADMIN_A, "owner"), (ASSISTANT_A, "viewer"))

# Illustrative history of the sample case (moments: days before the seed day, hour and minute UTC).
SAMPLE_CASE_OPENED: Final[Moment] = (18, 8, 40)
SAMPLE_DOCUMENTS_UPLOADED: Final[Moment] = (18, 9, 5)
ANALYSIS_PLAN: Final[tuple[tuple[str, str | None, Moment], ...]] = (
    ("facts", None, (17, 10, 30)),
    ("issues", "Különösen a kötbért és a beszámítást vizsgáld.", (16, 13, 15)),
    ("evidence", None, (16, 14, 2)),
)
QUESTIONS: Final[tuple[tuple[str, str, Moment], ...]] = (
    (LAWYER_A, "Mikor történt a műszaki átadás-átvétel?", (13, 8, 55)),
    (LAWYER_A, "Mekkora a végszámla bruttó összege és mikor volt esedékes?", (11, 11, 20)),
    (ADMIN_A, "Volt írásos megrendelés a pótmunkára?", (8, 15, 40)),
)
PAYMENT_DEMAND_TITLE: Final = "Fizetési felszólítás – Lakóház Beruházó Zrt."
PAYMENT_DEMAND_INSTRUCTIONS: Final = "Hivatkozz a végszámla esedékességére és a késedelmi kamatra."
PAYMENT_DEMAND_CREATED: Final[Moment] = (10, 9, 10)
CLAIM_TITLE: Final = "Keresetlevél – vállalkozói díj megfizetése"
CLAIM_CREATED: Final[Moment] = (6, 10, 25)
REVISION_FEEDBACK: Final = (
    "Egészítsd ki a tényállást a szerződés 7.3. pontjával: csekély jelentőségű hiányok miatt a Megrendelő az "
    "átvételt nem tagadhatja meg."
)
REVISION_SECTIONS: Final = ("tenyek",)
REVISION_REQUESTED: Final[Moment] = (5, 13, 50)
MANUAL_EDIT_SECTION: Final = "mellekletek"
MANUAL_EDIT_MARKER: Final = "illeték"
MANUAL_EDIT_TEXT: Final = "az illeték megfizetését igazoló átutalási bizonylat"
"""The lawyer fills in the fee-payment exhibit (``[[HIÁNYZÓ: az illeték megfizetésének igazolása]]``); the
court marker of the first section stays open, so the current version still shows a flagged paragraph."""
MANUAL_EDIT_DONE: Final[Moment] = (4, 9, 35)

# Illustrative AI usage (history only): what three weeks of Claude use on the sample case could cost.
ILLUSTRATIVE_MODEL: Final = "claude-opus-5-5"
ILLUSTRATIVE_MODEL_LABEL: Final = f"{ILLUSTRATIVE_MODEL} (illustrative)"
ILLUSTRATIVE_DAYS: Final = 15
ILLUSTRATIVE_RANDOM_SEED: Final = 20260412
ILLUSTRATIVE_PROFILES: Final[Mapping[str, tuple[tuple[int, int], ...]]] = {
    # purpose: token ranges of one call (input, cache write, cache read, output)
    "qa": ((2_000, 5_500), (0, 0), (28_000, 62_000), (500, 1_600)),
    "analysis": ((60_000, 95_000), (20_000, 35_000), (0, 0), (5_000, 10_000)),
    "draft.generate": ((6_000, 12_000), (0, 0), (30_000, 52_000), (1_000, 2_600)),
    "draft.revise": ((5_000, 10_000), (0, 0), (30_000, 50_000), (900, 2_200)),
}


# ------------------------------------------------------------------------ the Indian demo firm (design 5.1)
# Names come from samples/source/in/case_facts_in.py (DEMO_FIRM, after the collision check); test_seed
# compares them. Everything is fictional. Illustrative moments are UTC working-day times (about 10:00 to
# 15:00 IST).
ADMIN_C: Final = "admin@deshpande-advocates.example"
ADVOCATE_C: Final = "advocate@deshpande-advocates.example"
CLERK_C: Final = "clerk@deshpande-advocates.example"

FIRM_C: Final = FirmSpec(
    name="Deshpande & Associates, Advocates",
    slug="deshpande-advocates",
    monthly_ai_budget_usd=Decimal("30.00"),
    legal_profile="in",
    default_content_language="en",
    ocr_vision_fallback=False,
    users=(
        UserSpec(ADMIN_C, "Adv. Meera Deshpande", "admin", locale="en"),
        UserSpec(ADVOCATE_C, "Adv. Rohan Patil", "lawyer", last_login=(1, 5, 35), locale="mr"),
        UserSpec(CLERK_C, "Sunita Jadhav", "assistant", last_login=(2, 9, 10), locale="hi"),
    ),
    invitations=(("junior@deshpande-advocates.example", "lawyer"),),
    founded=(30, 4, 30),
    cases=(
        CaseSpec(
            title="Joshi v. Namuna Motors (fictional) – defective vehicle",
            reference_no="DA/2026/0121",
            case_type="consumer",
            procedural_stage="filing",
            client_name="Prakash Joshi",
            opposing_party="Namuna Motors (fictional)",
            description=(
                "Consumer complaint about a new car with a recurring engine defect that the dealer neither "
                "repaired nor replaced; to be filed before the District Consumer Disputes Redressal "
                "Commission, Pune (to be verified)."
            ),
            created_by=ADVOCATE_C,
            opened=(24, 5, 15),
            touched=(6, 8, 40),
            members=((ADMIN_C, "editor"),),
            # The admin's calendar shows both diaries (the screenshots sign in as the admin).
            calendar=(ADMIN_C,),
            court={
                "court_name": "District Consumer Disputes Redressal Commission, Pune (fictional)",
                "court_case_number": "CC/412/2026",
                "cnr_number": "MHPU130004122026",
                "court_hall": "2",
                "filing_date": "2026-09-21",
                "opposing_advocate": "Adv. Nikhil Bapat",
            },
            hearings=(
                HearingSpec(
                    days=-8,
                    time="11:00",
                    purpose="Admission",
                    outcome="Complaint admitted; notice issued to the opposite party for the next date.",
                ),
                HearingSpec(days=3, time="11:00", purpose="Written version of the opposite party"),
            ),
        ),
        CaseSpec(
            title="State v. Amit Pawar – regular bail",
            reference_no="DA/2026/0129",
            case_type="criminal",
            procedural_stage="bail",
            client_name="Amit Pawar",
            opposing_party="State of Maharashtra",
            description=(
                "Regular bail application for the client, who was arrested in a cheating case; the charge "
                "sheet has not been filed yet."
            ),
            created_by=ADMIN_C,
            opened=(19, 9, 50),
            touched=(3, 10, 5),
            members=((CLERK_C, "editor"),),
            court={
                "court_name": "Court of Sessions, Pune (fictional)",
                "court_case_number": "Bail Application 1187/2026",
                "cnr_number": "MHPU010011872026",
                "judge_name": "Additional Sessions Judge, Court No. 12 (fictional)",
                "court_hall": "12",
                "filing_date": "2026-10-05",
                "opposing_advocate": "Additional Public Prosecutor (fictional)",
            },
            hearings=(
                HearingSpec(
                    days=-3,
                    time="14:30",
                    purpose="Say of the prosecution",
                    outcome="Adjourned: the prosecution sought time to file its say on the bail application.",
                ),
                HearingSpec(days=1, time="11:30", purpose="Arguments on bail"),
                HearingSpec(days=9, time=None, purpose="Order on the bail application"),
            ),
        ),
        CaseSpec(
            title="Mulshi Valley v. Kulkarni – summary suit (alternative remedy)",
            reference_no="DA/2026/0139",
            case_type="civil_recovery",
            procedural_stage="pre_litigation",
            client_name="Mulshi Valley Building Supplies Pvt. Ltd.",
            opposing_party="Vikram Kulkarni",
            description=(
                "Civil remedy beside the s.138 complaint: a summary suit under CPC Order XXXVII for the "
                "price of the goods with interest (to be verified)."
            ),
            created_by=ADVOCATE_C,
            opened=(9, 6, 20),
            touched=(2, 11, 30),
            members=((ADMIN_C, "editor"),),
        ),
    ),
)

IN_SAMPLE_CASE_CREATOR: Final = ADVOCATE_C
IN_SAMPLE_CASE_MEMBERS: Final = ((ADMIN_C, "owner"), (CLERK_C, "viewer"))
IN_SAMPLE_CASE_OPENED: Final[Moment] = (15, 4, 10)
IN_SAMPLE_DOCUMENTS_UPLOADED: Final[Moment] = (15, 4, 40)
IN_ANALYSIS_PLAN: Final[tuple[tuple[str, str | None, Moment], ...]] = (
    ("facts", None, (14, 5, 0)),
    ("issues", "Focus on the security-cheque defence and the alleged cash payment.", (13, 6, 30)),
    ("evidence", None, (13, 9, 0)),
)
IN_QUESTIONS: Final[tuple[tuple[str, str, Moment], ...]] = (
    (ADVOCATE_C, "When was the cheque returned unpaid, and for what reason?", (11, 5, 20)),
    (ADVOCATE_C, "When was the legal notice under section 138 sent, and when was it received?", (10, 6, 0)),
    (ADMIN_C, "Does the drawer claim that the cheque was given only as security?", (8, 9, 15)),
    (ADVOCATE_C, "उत्तर नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?", (7, 5, 45)),
)
COMPLAINT_TEMPLATE_EN: Final = S138_COMPLAINT_EN["name"]
COMPLAINT_TEMPLATE_MR: Final = S138_COMPLAINT_MR["name"]
COMPLAINT_TITLE: Final = "Complaint u/s 138 NI Act – Mulshi Valley v. Kulkarni"
COMPLAINT_INSTRUCTIONS: Final = "State that the complaint is filed within one month of the cause of action."
COMPLAINT_CREATED: Final[Moment] = (6, 5, 10)
COMPLAINT_FEEDBACK: Final = "Add that the drawer's reply admits receipt of the notice on 14.09.2026."
COMPLAINT_REVISION_SECTIONS: Final = ("dishonour_and_notice",)
COMPLAINT_REVISED: Final[Moment] = (5, 8, 30)
COMPLAINT_EDIT_SECTION: Final = "dishonour_and_notice"
COMPLAINT_EDIT_MARKER: Final = "tracking"
COMPLAINT_EDIT_TEXT: Final = (
    "India Post tracking report showing delivery on 14.09.2026 (obtained by the advocate)"
)
"""The advocate fills in the proof of service (``[[MISSING: India Post tracking report …]]``)."""
COMPLAINT_EDITED: Final[Moment] = (4, 6, 0)
COMPLAINT_MR_TITLE: Final = "फिर्याद – मुळशी व्हॅली विरुद्ध कुलकर्णी"
COMPLAINT_MR_CREATED: Final[Moment] = (3, 7, 20)
IN_ILLUSTRATIVE_DAYS: Final = 8
IN_ILLUSTRATIVE_RANDOM_SEED: Final = 20260930

FIRMS_OF_SET: Final[Mapping[str, tuple[FirmSpec, ...]]] = {"hu": (FIRM_A, FIRM_B), "in": (FIRM_C,)}
MARKER_FIRM: Final[Mapping[str, FirmSpec]] = {"hu": FIRM_A, "in": FIRM_C}
"""The firm whose ``seed.completed`` audit event marks a set as complete."""


def demo_users(sets: Iterable[str] = SEED_SETS) -> list[UserSpec]:
    return [user for name in sets for firm in FIRMS_OF_SET[name] for user in firm.users]


def demo_emails(sets: Iterable[str] = SEED_SETS) -> list[str]:
    """Every address the seed creates for ``sets``: users and invitations."""
    names = list(sets)
    users = [user.email for user in demo_users(names)]
    return users + [email for name in names for firm in FIRMS_OF_SET[name] for email, _ in firm.invitations]
