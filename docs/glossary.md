# Glossary

This glossary explains the Hungarian legal and product terms used in the Verdictum user interface,
the sample case, the default templates and this documentation. It also explains the technical terms
that recur in the docs.

> **Not legal advice.** The English glosses are working translations that help non-Hungarian readers
> follow the product and the docs. They are not authoritative legal definitions. The statutory
> references are given as they appear in the product's templates and demo content, which **have not
> yet been reviewed by a Hungarian lawyer** (see [requirements-traceability.md](requirements-traceability.md),
> NF-12). Verify every provision against the official text before relying on it.

**Where the UI text lives.** The Hungarian UI strings come from
`frontend/src/i18n/locales/hu/*.json`, and the English counterparts are in `.../en/*.json`. The interface
opens in English by default; the Hungarian terms below are what users see after choosing *Magyar* in the
language dropdown.

**How the tables are organised.** Terms are grouped by topic. Within each group they appear roughly
in the order a user meets them.

## 1. Navigation and general UI

| Hungarian (UI) | English | Notes / where it appears |
|---|---|---|
| Irányítópult | Dashboard | Start page (`/`) |
| Ügyek | Cases | Case list (`/cases`) |
| Sablonok | Templates | Template list. Every firm user can read it; administrators can edit. |
| Adminisztráció | Administration | Navigation group for firm administrators |
| Felhasználók | Users | Admin page with users and invitations |
| Használat és költségek | Usage and costs | Admin AI usage and cost report |
| Naplózás | Audit log | Admin security and activity log |
| Feladatok | (Background) jobs | Admin job monitor; *Újraindítás* retries a failed job |
| Beállítások | Settings | Firm settings and categories |
| Fiók biztonsága | Account security | Profile, password, MFA, sessions |
| Kijelentkezés | Sign out | |
| DEMÓ MÓD | Demo mode | Header badge shown when the offline demo AI provider is active |
| MI (mesterséges intelligencia) | AI (artificial intelligence) | The UI uses both "MI" and "AI" |
| „Minden MI által generált tartalom ügyvédi felülvizsgálatot igényel.” | "All AI-generated content requires review by a lawyer." | The permanent notice in the navigation |

## 2. Accounts, roles and security

| Hungarian (UI) | English | Notes |
|---|---|---|
| Bejelentkezés | Sign-in | |
| Meghívó | Invitation | One-time link, valid for 72 hours. There is no public registration. |
| Kétlépcsős azonosítás | Two-step verification (MFA) | TOTP codes from an authenticator app |
| Hitelesítő alkalmazás / hitelesítő kód | Authenticator app / verification code | A 6-digit code that changes every 30 seconds |
| Helyreállítási kód | Recovery code | 10 single-use codes in the `xxxx-xxxx` format, shown once |
| Munkamenet / Aktív munkamenetek | Session / active sessions | Can be revoked per device |
| Zárolva / Zárolás feloldása | Locked / unlock | Temporary lock after five failed sign-ins (15 minutes, doubling with each further failure up to 4 hours); an administrator can unlock |
| Havi MI-keret | Monthly AI budget | In USD. Empty means unlimited; `0` disables AI. |
| Adminisztrátor | Administrator | Firm role `admin` |
| Ügyvéd | Lawyer | Firm role `lawyer`; can create cases |
| Asszisztens | Assistant | Firm role `assistant`; works only in cases they were added to |
| Tulajdonos | Owner | Case role `owner`: manages members, edits or deletes the case, finalises drafts |
| Szerkesztő | Editor | Case role `editor`: uploads, runs AI, drafts, revises, exports |
| Megtekintő | Viewer | Case role `viewer`: read-only |
| Nem tag | Not a member | Shown to firm administrators for cases they are not members of |
| Ügyvédi titoktartás | Attorney's duty of confidentiality | Professional secrecy under the Attorneys Act (2017. évi LXXVIII. törvény). It motivates the product's isolation and encryption design. |

## 3. Cases, procedure and categories

| Hungarian | English | Notes |
|---|---|---|
| Ügy | Case, matter | The unit of work in Verdictum |
| Ügy megnevezése | Case name, matter title | E.g. "Építő-Mester Kft. kontra Lakóház Beruházó Zrt." *Kontra* means "versus". |
| Ügyszám | Case reference number | In Verdictum, the firm's own matter reference (e.g. `KT/2026/0412`). Courts assign their own case numbers. |
| Ügyfél | Client | The firm's client in the matter |
| Ellenérdekű fél | Opposing party | The party with adverse interests |
| Ügytípus | Case type | Firm-defined category, e.g. *Polgári jog* (civil law), *Munkajog* (employment law), *Gazdasági jog* (business/commercial law) |
| Eljárási szakasz | Procedural stage | E.g. *Peren kívüli szakasz* (pre-litigation, out-of-court stage), *Elsőfokú eljárás* (first-instance proceedings) |
| Cél | Objective | What a template produces, e.g. *Fizetési felszólítás* (payment demand), *Keresetlevél* (statement of claim), *Ellenkérelem* (statement of defence), *Jogi vélemény* (legal opinion) |
| Kategóriák | Categories (taxonomy) | Admin manager for case types, stages and objectives, with Hungarian and English labels. Each firm defines its own; a new firm starts with none and needs at least one active case type and procedural stage before its first case. |
| Nyitott / Lezárt / Archivált | Open / closed / archived | Case statuses |
| Munkafolyamat | Workflow | Five-step progress on the case overview tab |
| Áttekintés · Dokumentumok · Elemzés · Kérdések és válaszok · Tervezetek · Tagok | Overview · Documents · Analysis · Questions and answers · Drafts · Members | The case tabs |

## 4. Documents, sources and grounding

| Hungarian (UI) | English | Notes |
|---|---|---|
| Dokumentum, irat(ok) | Document(s), case papers | *Irat* is the usual legal word for a document in a file. |
| Feltöltés | Upload | PDF and DOCX |
| Feldolgozásra vár / Feldolgozás alatt / Kész / Hiba | Awaiting processing / processing / ready / failed | Document statuses in the documents tab |
| Szövegfelismerés (OCR) | Optical character recognition | Tesseract with Hungarian and English language data |
| Szövegréteg · OCR · AI-átírás · Word-bekezdések | Text layer · OCR · AI transcription · Word paragraphs | How a page's text was obtained. *AI-átírás* is the optional Claude vision fallback. |
| „N. oldal” | "Page N" | Page label for PDF pages, e.g. *3. oldal* |
| „¶ a–b” | "Paragraphs a–b" | Label for a block of paragraphs in a Word document, e.g. *¶ 12–18* |
| Szövegfelismerés nem érhető el | OCR not available | Warning: Tesseract is missing. Common on developer machines; the Docker image includes it. |
| Bizonytalan szövegfelismerés | Low-confidence OCR | Warning: check amounts, dates and names against the original |
| Lehetséges másolat | Possible duplicate | The same file already exists in the case |
| (Irat)szakasz | Passage | A chunk of a page's text that the AI may cite. In the drafting screens, *szakasz* also means a template or draft **section**; see section 5. |
| Forrás / Források | Source / sources | |
| Forrásszakasz | Source passage | Title of the source drawer |
| Hivatkozott idézet | Cited quote | |
| Ellenőrzött idézet / Nem ellenőrzött idézet | Verified quote / unverified quote | Result of the server-side quote check |
| Ismeretlen forrás | Unknown source | The model referred to a passage that was not in the request |
| Forrással alátámasztva | Supported by a source | Support status `supported` |
| Ellenőrizendő idézet | Quote to be checked | Support status `unverified` |
| Nincs forrás / Forrás nélkül | No source | Support status `no_source` |
| Forrásellenőrzés | Source check | Review banner above analysis results |
| Részleges elemzés | Partial analysis | Not every passage fitted into the AI context; the banner says how many were used |
| Megnyitás a dokumentumban | Open in document | Jumps from a source to the page viewer |
| Eredeti letöltése | Download original | |

## 5. Analysis, questions and drafting vocabulary

| Hungarian (UI) | English | Notes |
|---|---|---|
| MI-elemzés | AI analysis | The guided three-step analysis |
| 1. Tények és felek | 1. Facts and parties | Step 1 |
| 2. Jogi kérdések | 2. Legal issues | Step 2 |
| 3. Bizonyítékok és hiányok | 3. Evidence and gaps | Step 3 |
| Ügyvédi iránymutatás | Lawyer's guidance | Optional instructions for a run or a draft (up to 4,000 characters) |
| Elemzés indítása / Újrafuttatás | Start analysis / re-run | Each run creates a new, separately stored result and incurs AI cost |
| Futtatási előzmények | Run history | Every run of a step is kept; the latest successful run is shown by default |
| Javasolt sorrend | Recommended order | Notice shown when a later step is started before the earlier ones have run |
| Tényállás | Statement of facts, factual matrix | Also a section of several templates |
| Felek és érintettek | Parties and persons concerned | |
| Események időrendje | Chronology | |
| Releváns összegek | Relevant amounts | |
| A felek állításai és követelései | The parties' assertions and claims | Shown as assertions, not established facts |
| Nyitott kérdések | Open questions | |
| Előzetes jogi értékelés | Preliminary legal assessment | |
| Jogszabályi háttér | Legal basis | Provisions suggested by the model. The UI asks the lawyer to check each one. |
| Erős / Közepes / Gyenge pozíció / Bizonytalan | Strong / moderate / weak position / unclear | Position strength of an issue |
| Alátámasztott / Részben alátámasztott / Nem alátámasztott / Ellentmondásos | Supported / partly supported / unsupported / contradicted | Evidence status of an assertion |
| Hiányzó bizonyítékok | Missing evidence | Sorted by *Magas / Közepes / Alacsony prioritás* (high / medium / low priority) |
| Ellentmondások | Contradictions | Between documents |
| Kérdések és válaszok | Questions and answers (Q&A) | Chat-style questions with numbered citations |
| Tervezet | Draft | A document produced from a template; also the first draft status |
| Felülvizsgálat alatt / Végleges | In review / final | Draft statuses. Only a case owner can set *Végleges*. |
| Sablon | Template | |
| Szakasz | Section | A template or draft section. Compare *iratszakasz* (passage) in section 4. |
| MI által írt / Sablonszöveg (Rögzített szöveg) | AI-written / template text (fixed text) | The two section kinds |
| Helyőrző | Placeholder | Only six are allowed, e.g. `{{case.reference_no}}`, `{{today}}`, `{{firm.name}}` |
| `[[HIÁNYZÓ: …]]` | `[[MISSING: …]]` | Marker for a fact the AI could not find in the documents. The paragraph is always flagged. |
| Hiányzó információk / Hiányzó adatok | Missing information / missing data | Listed in the review panel and in the Word export |
| Felülvizsgálandó | Needs review | Badge on a flagged draft paragraph. In the review legend, *Sárga: ellenőrizendő* ("yellow: to be checked") explains the yellow left border. |
| Kézzel módosítva | Manually edited | Paragraph badge |
| Következő megjelölt bekezdés | Next flagged paragraph | Review navigation |
| Átdolgozás MI-vel / Visszajelzés az MI-nek | Revise with AI / feedback for the AI | The revision panel |
| Verziótörténet / Összehasonlítás | Version history / compare | Word-level diff between two versions |
| MI-generálás / MI-átdolgozás / Kézi szerkesztés | AI generation / AI revision / manual edit | How a version was created |
| Exportálás Word-be | Export to Word | Editable `.docx` of the displayed version |
| „MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges” | "AI-assisted draft – review by a lawyer required" | Notice printed in every exported document |
| (ellenőrizendő) | (to be verified) | Tag on uncertain statutory references in the demo content |

## 6. Legal terms in the sample case and the default templates

The sample case (`samples/`, entirely **fictional**) is a construction payment dispute. A contractor
claims its final invoice; the customer sets off a delay penalty and withholds payment over alleged
defects.

| Hungarian | English | Notes |
|---|---|---|
| Vállalkozási szerződés | Contract for work (works contract) | Regulated in the Civil Code, Book 6 (Ptk. 6:238. § et seq.) |
| Vállalkozó / Megrendelő | Contractor / customer (the party ordering the work) | The roles of the two companies in the sample case |
| Vállalkozói díj / átalánydíj | Contractor's fee / lump-sum fee | |
| Előleg / előlegszámla | Advance payment / advance invoice | |
| Végszámla | Final invoice | The sample's invoice `EM-2026/0147` is a scanned, image-only PDF |
| Teljesítésigazolás | Certificate of performance | Confirms that the work was completed |
| Műszaki átadás-átvétel | Technical handover and acceptance | |
| Jegyzőkönyv | Minutes, written record | E.g. the handover minutes |
| Hiánypótlás | Remedying (listed) deficiencies | In construction: fixing the defects listed at handover. In civil procedure the same word means correcting the formal defects of a submission. |
| Hibás teljesítés | Defective performance | |
| Késedelem | Delay, default | |
| Kötbér / késedelmi kötbér | Contractual penalty / penalty for delay | A penalty agreed in the contract |
| Beszámítás | Set-off | |
| Pótmunka | Additional work, extra work | Work outside the original scope. In the sample it is disputed because there was no written order. |
| Késedelmi kamat | Default interest, late-payment interest | |
| Behajtási költségátalány | Fixed compensation for recovery costs | EUR 40, under Act IX of 2016 |
| Fizetési felszólítás | Payment demand, letter before action | Default template *Fizetési felszólítás (ügyvédi)* |
| Fizetési meghagyás | Order for payment | A separate summary procedure (Act L of 2009) |
| Keresetlevél | Statement of claim | Default template *Keresetlevél vállalkozói díj megfizetése iránt*. Its structure follows Pp. 170. § (content of the statement of claim). |
| (Írásbeli) ellenkérelem | (Written) statement of defence | Default template *Írásbeli ellenkérelem* |
| Jogi vélemény | Legal opinion | Default template *Munkajogi jogi vélemény* (employment-law legal opinion) |
| Határozott kereseti kérelem | Specific relief sought | The claimant's precise request to the court |
| Az érvényesíteni kívánt jog / pertárgy értéke | The right to be enforced / value of the matter in dispute | |
| Hatáskör és illetékesség | Subject-matter and territorial jurisdiction | Which court level, and which court |
| Illeték | Court fee (stamp duty) | |
| Bíróság · törvényszék · járásbíróság | Court · regional court · district court | *Tisztelt Bíróság!* ("Honourable Court") is the formal salutation |
| Perakadály / pergátló kifogás | Procedural bar / objection that a procedural bar prevents the action | Section of the defence template |
| Viszontkereset | Counterclaim | |
| Tényelőadás | Factual submissions | |
| Bizonyíték / bizonyítási teher | Evidence / burden of proof | |
| Tanú / tanúvallomás | Witness / witness testimony | |
| Mellékletek | Annexes, exhibits | |
| Fenntartások | Reservations, caveats | Fixed section of the legal-opinion template |
| Kelt | Dated | The date line of a document, e.g. *Kelt: Budapest, 2026. február 10.* |
| Műszaki ellenőr | Technical inspector (the customer's site supervisor) | |
| Felelős műszaki vezető (FMV) / építésvezető | Responsible technical manager / site manager | |
| E-napló (elektronikus építési napló) | Electronic construction log | |
| Jogalap nélküli gazdagodás | Unjust enrichment | Mentioned in the demo content as an alternative legal basis for the extra work |
| Fiktív mintadokumentum – kizárólag bemutató és tesztelési célra | Fictitious sample document, for demonstration and testing only | Printed on every page of the sample documents |

## 7. Legislation and citation format

| Abbreviation | Full name | English |
|---|---|---|
| Ptk. | Polgári Törvénykönyv (2013. évi V. törvény) | Civil Code (Act V of 2013) |
| Pp. | Polgári perrendtartás (2016. évi CXXX. törvény) | Code of Civil Procedure (Act CXXX of 2016) |
| Mt. | Munka Törvénykönyve (2012. évi I. törvény) | Labour Code (Act I of 2012). Named in the shared system prompt and in the employment-law opinion template. |
| Áfa tv. | 2007. évi CXXVII. törvény az általános forgalmi adóról | VAT Act (Act CXXVII of 2007) |
| 2016. évi IX. törvény | Act on the fixed amount of debt-collection costs | Basis of the EUR 40 *behajtási költségátalány* |
| 2009. évi L. törvény | Act on the order-for-payment procedure | Basis of the *fizetési meghagyás* |
| 191/2009. (IX. 15.) Korm. rendelet | Government decree on construction contracting activity | Referred to in the sample contract |
| tv. · Korm. rendelet · § | törvény · kormányrendelet · szakasz | Act · government decree · section |

**How to read a citation**

- **"Ptk. 6:238. §"** means Civil Code, Book 6, Section 238.
- **"Pp. 170. §"** means Code of Civil Procedure, Section 170.
- **"…-a szerinti"** means "pursuant to …", e.g. "a Ptk. 6:155. §-a szerinti késedelmi kamat" is
  "default interest pursuant to Section 6:155 of the Civil Code".
- **"Szerződés 4.4–4.5. pont"** refers to clauses 4.4–4.5 of the contract.

## 8. Companies, identifiers and formats

| Hungarian | English | Notes |
|---|---|---|
| Kft. | *korlátolt felelősségű társaság*: limited liability company | |
| Zrt. | *zártkörűen működő részvénytársaság*: private company limited by shares | |
| Nyrt. | *nyilvánosan működő részvénytársaság*: public company limited by shares | |
| Bt. / Kkt. | *betéti társaság* / *közkereseti társaság*: limited partnership / general partnership | The demo analysis recognises these suffixes (with Kft., Zrt. and Nyrt.) when it lists the parties (`backend/verdictum/ai/demo/analysis.py`). |
| Ügyvédi iroda | Law firm | |
| Ügyvezető / vezérigazgató | Managing director / chief executive officer | |
| Cégjegyzékszám (Cg.) | Company registration number | Format `01-09-987654` (court code, company form, serial number). The sample values are fictitious. |
| Adószám | Tax number | Format `12345678-1-12`. The sample values fail the checksum on purpose. |
| Helyrajzi szám (hrsz.) | Land-registry parcel number | |
| Áfa / fordított adózás | VAT / reverse-charge VAT | The sample uses normal 27% VAT as a documented simplification |
| Ft, HUF, forint | Hungarian forint | Amounts are written with spaces as thousands separators: *43 116 500 Ft* |
| „2026. július 14.” | 14 July 2026 | Hungarian date order is year, month, day. The analysis shows only as much precision as the source gives (*2026. július*, *2026*). |
| „…” | Hungarian quotation marks | Used in the UI, for example around the quote in a source chip's tooltip |

## 9. Technical terms used in the documentation

| Term | Meaning in Verdictum |
|---|---|
| Firm, tenant | One law firm's isolated workspace. Every tenant table carries a `firm_id`. |
| RLS (Row-Level Security) | PostgreSQL policies that return only rows of the current tenant (`app.firm_id`), enabled and forced on 13 tenant tables. This is the second line of defence behind the application's own filters. The SQLite development database has no RLS. |
| Passage, chunk | A slice of a page's text (at most 1,200 characters) with exact offsets. The unit the AI cites. |
| Passage bundle, refs `D1…`/`S1…` | The escaped XML-like block of case passages sent to the model. `D` numbers documents and `S` numbers passages. The refs map to database ids only on the server. |
| Grounding / verification | The server-side check that each quote really occurs in the cited passage (`backend/verdictum/ai/verification.py`) |
| Support status | `supported`, `unverified` or `no_source`. Shown as the badges in section 4. |
| Native citations | Claude's citations feature, used for Q&A. Each citation points at specific document blocks. |
| Structured outputs | JSON-schema-constrained model output, used for analysis and drafting |
| Effort | Claude's reasoning-effort setting per task (`VERDICTUM_AI_EFFORT_ANALYSIS`, `…_DRAFT`, `…_QA`) |
| Prompt caching | Reuse of the unchanged system prompt and passage bundle across calls, to cut cost and latency |
| Provider | The AI backend: `anthropic` (Claude API), `bedrock` (AWS, EU region by default) or `demo` (offline, deterministic) |
| Demo mode | The `demo` provider. Offline and deterministic, with verbatim (verifiable) quotes and zero cost: hand-written analysis results for the fictional sample case, keyword-based Q&A, pattern-based drafting, and generic heuristics for other documents. |
| Job, worker | Background tasks (`document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`) stored in the `jobs` table of the database (PostgreSQL in production, claimed with `FOR UPDATE SKIP LOCKED`) and run by `python -m verdictum.worker`. Failed jobs can be retried in *Feladatok*. |
| CSRF token, Origin check | Protections against cross-site request forgery on state-changing requests |
| TOTP | Time-based one-time password, used for two-step verification |
| Argon2id | The password-hashing algorithm |
| AES-256-GCM, HKDF | Authenticated encryption of stored files and secrets; key derivation from the master key |
| Audit log | Append-only record of security-relevant and case actions, exportable to CSV |

See also: [vision.md](vision.md) (screens), [workflows.md](workflows.md) (states and permissions),
[security.md](security.md) and [ai-pipeline.md](ai-pipeline.md).
