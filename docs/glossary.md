# Glossary

This glossary explains the Hungarian legal and product terms used in the Verdictum user interface,
the sample case, the default templates and this documentation. It also explains the technical terms
that recur in the docs. Section 10 adds the Indian legal terms of the India legal profile, with their
Hindi and Marathi equivalents.

> **Not legal advice.** The English glosses are working translations that help non-Hungarian readers
> follow the product and the docs. They are not authoritative legal definitions. The statutory
> references are given as they appear in the product's templates and demo content, which **have not
> yet been reviewed by a Hungarian lawyer** (see [requirements-traceability.md](requirements-traceability.md),
> NF-12). Verify every provision against the official text before relying on it. The Indian terms in
> section 10, their Hindi and Marathi equivalents and every statutory reference there are working
> translations marked **verify**: an Indian advocate and Hindi and Marathi native speakers must confirm
> them (see [translations.md](translations.md)).

**Where the UI text lives.** The Hungarian UI strings come from
`frontend/src/i18n/locales/hu/*.json`, and the English counterparts are in `.../en/*.json`. The interface
opens in English by default; the Hungarian terms below are what users see after choosing *Magyar* in the
language dropdown. The Hindi and Marathi strings are in `.../hi/*.json` and `.../mr/*.json`; they are
machine translations awaiting native review and carry an *MT* badge in the dropdown.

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
| Fiók | Account | Section of the menu drawer on a phone: the other signed-in accounts, *Add another account*, account security, the dark/light switch, sign-out and sign-out of all accounts |
| Beállítások | Settings | Firm settings and categories |
| Fiók biztonsága | Account security | Profile, password, MFA, sessions |
| Kijelentkezés | Sign out | With several accounts in the browser, ends the current account only; the next one takes over |
| Fiókváltás | Switch account | User menu section listing the other accounts signed in in this browser (since 2026-11-04) |
| Másik fiók hozzáadása | Add another account | Signs in one more account (`/login/add`) while the current one stays signed in; at most three per browser |
| Kijelentkezés minden fiókból | Sign out of all accounts | Ends every account signed in in this browser |
| Folytatás ezzel a fiókkal | Continue as | Sign-in page entry for an account that is still signed in in this browser |
| DEMÓ MÓD | Demo mode | Header badge shown when the offline demo AI provider is active (on a phone, in the menu drawer) |
| MI (mesterséges intelligencia) | AI (artificial intelligence) | The UI uses both "MI" and "AI" |
| „Minden MI által generált tartalom ügyvédi felülvizsgálatot igényel.” | "All AI-generated content requires review by a lawyer." | The permanent notice in the navigation |

## 2. Accounts, roles and security

| Hungarian (UI) | English | Notes |
|---|---|---|
| Bejelentkezés | Sign-in | |
| Meghívó | Invitation | One-time link, valid for 72 hours. There is no public registration. |
| Kétlépcsős azonosítás | Two-step verification (MFA) | TOTP codes from an authenticator app |
| Hitelesítő alkalmazás / hitelesítő kód | Authenticator app / verification code | A 6-digit code that changes every 30 seconds |
| Helyreállítási kód | Recovery code | 10 single-use codes in the `xxxx-xxxx` format, shown once; *Új helyreállítási kódok készítése* (*Make new recovery codes*) replaces them with ten new ones |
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
| Az ügy nyelve | Case language | The default language of the case's new documents and, in India-profile firms, of the AI analysis and answers (`cases.content_language`). See section 9. |
| Cél | Objective | What a template produces, e.g. *Fizetési felszólítás* (payment demand), *Keresetlevél* (statement of claim), *Ellenkérelem* (statement of defence), *Jogi vélemény* (legal opinion) |
| Kategóriák | Categories (taxonomy) | Admin manager for case types, stages and objectives, with Hungarian and English labels (India-profile firms: an English label and optional Hindi and Marathi labels). Each firm defines its own; a new firm starts with none and needs at least one active case type and procedural stage before its first case, unless the legal profile's defaults are installed (*Hiányzó alapértelmezések telepítése*, "Install missing defaults", in the settings, or `create-admin --install-defaults`). |
| Nyitott / Lezárt / Archivált | Open / closed / archived | Case statuses |
| Munkafolyamat | Workflow | Five-step progress on the case overview tab |
| Áttekintés · Dokumentumok · Elemzés · Kérdések és válaszok · Tervezetek · Tagok | Overview · Documents · Analysis · Questions and answers · Drafts · Members | The case tabs |

## 4. Documents, sources and grounding

| Hungarian (UI) | English | Notes |
|---|---|---|
| Dokumentum, irat(ok) | Document(s), case papers | *Irat* is the usual legal word for a document in a file. |
| Feltöltés | Upload | PDF and DOCX |
| A dokumentum nyelve | Document language | Chosen in the upload panel; Hungarian-profile firms choose *Magyar* or *Angol* (Hungarian or English). See section 9. |
| Nyelv módosítása… | Change language… | Document viewer action: sets another document language and processes the document again. Source links in earlier results then open the page instead of the exact passage. On a document with the *Lehet, hogy hibás a nyelv* warning, *Szövegfelismerés újra, ezzel a nyelvvel: …* ("Re-run OCR as …") does the same in one click. |
| Feldolgozásra vár / Feldolgozás alatt / Kész / Hiba | Awaiting processing / processing / ready / failed | Document statuses in the documents tab |
| Szövegfelismerés (OCR) | Optical character recognition | Tesseract with the document language's models: Hungarian and English for Hungarian documents (English, Hindi and Marathi documents use their own, see [ai-pipeline.md](ai-pipeline.md#44-legal-profiles-and-languages)) |
| Szövegréteg · OCR · AI-átírás · Word-bekezdések | Text layer · OCR · AI transcription · Word paragraphs | How a page's text was obtained. *AI-átírás* is the optional Claude vision fallback. |
| „N. oldal” | "Page N" | Page label for PDF pages of Hungarian documents, e.g. *3. oldal*. English documents store *Page N*, Hindi and Marathi documents *पृष्ठ N*; the interface shows the label in its own language. |
| „¶ a–b” | "Paragraphs a–b" | Label for a block of paragraphs in a Word document, e.g. *¶ 12–18* |
| Blokkok / Bekezdésblokkok | Blocks / paragraph blocks | What the documents list and the viewer count for a Word file, which has no fixed pages: blocks of up to 12 paragraphs |
| Szövegfelismerés nem érhető el | OCR not available | Warning: Tesseract is missing. Common on developer machines; the Docker image includes it. |
| Bizonytalan szövegfelismerés | Low-confidence OCR | Warning: check amounts, dates and names against the original |
| Az OCR-nyelv nem érhető el | OCR language not available | Warning: this deployment has no Tesseract model for the document's language. Pages with a text layer are kept; scanned pages have no text. |
| Lehet, hogy hibás a nyelv | Language may be wrong | Warning: the detected language or script of the text disagrees with the chosen document language. The language is never changed automatically. |
| A szövegréteg olvashatatlan lehet | Text layer may be unreadable | Warning: the PDF's text layer looks broken (words split apart, or a legacy Devanagari font) and OCR could not replace it, so search and quotes on those pages may be unreliable |
| Lehetséges másolat | Possible duplicate | The same file already exists in the case |
| Nincs kinyerhető szöveg | No text found | Warning: no text could be extracted, so search and the AI features cannot use or cite the document |
| Sikertelen szövegfelismerés | Text recognition failed | Warning: OCR failed on some scanned pages, which then have no text |
| Aktív tartalom a PDF-ben | Active content in the PDF | Warning: the PDF contains JavaScript or embedded files. Verdictum never runs or extracts them and uses only the page text. |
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
| Kiinduló sablon | Starter template | Badge and banner (*Kiinduló sablon – ügyvédi felülvizsgálat szükséges*, "starter template, review by a lawyer required") on the India profile's starter templates. An administrator clears the flag with *Megjelölés felülvizsgáltként* (Mark as reviewed). See section 9. |
| Szakasz | Section | A template or draft section. Compare *iratszakasz* (passage) in section 4. |
| MI által írt / Sablonszöveg (Rögzített szöveg) | AI-written / template text (fixed text) | The two section kinds |
| Helyőrző | Placeholder | Only allow-listed ones are replaced, e.g. `{{case.reference_no}}`, `{{today}}`, `{{firm.name}}`: six until 2026-12-11, 18 since then (with the case's court details and the drafting advocate's own details, `{{advocate.…}}`) |
| `[[HIÁNYZÓ: …]]` | `[[MISSING: …]]` | Marker for a fact the AI could not find in the documents. The paragraph is always flagged. English, Hindi and Marathi drafts are written with `[[MISSING: …]]` itself. |
| Hiányzó információk / Hiányzó adatok | Missing information / missing data | Listed in the review panel and in the Word export |
| Felülvizsgálandó | Needs review | Badge on a flagged draft paragraph. In the review legend, *Sárga: ellenőrizendő* ("yellow: to be checked") explains the yellow left border. |
| Kézzel módosítva | Manually edited | Paragraph badge |
| Ellenőriztem, a jelölés törölhető / Felülvizsgálatra jelölöm a bekezdést | Reviewed, the flag can be removed / flag this paragraph for review | The two checkboxes of a paragraph in edit mode: one clears a flag, the other sets one by hand |
| Következő megjelölt bekezdés | Next flagged paragraph | Review navigation |
| Átdolgozás MI-vel / Visszajelzés az MI-nek | Revise with AI / feedback for the AI | The revision panel |
| Verziótörténet / Összehasonlítás | Version history / compare | Word-level diff between two versions |
| MI-generálás / MI-átdolgozás / Kézi szerkesztés | AI generation / AI revision / manual edit | How a version was created |
| Exportálás Word-be | Export to Word | Editable `.docx` of the displayed version |
| „MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges” | "AI-assisted draft – review by a lawyer required" | Notice printed in every exported Hungarian draft. English, Hindi and Marathi drafts carry the same notice in their language ("AI-assisted draft – must be reviewed by an advocate"). |
| (ellenőrizendő) | (to be verified) | Tag on uncertain statutory references in the demo content. India-profile output uses *(to be verified)*, in Hindi *(सत्यापन आवश्यक)* and in Marathi *(पडताळणी आवश्यक)*. |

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
| Bt. / Kkt. | *betéti társaság* / *közkereseti társaság*: limited partnership / general partnership | The demo analysis recognises these suffixes (with Kft., Zrt. and Nyrt.) when it lists the parties (`backend/verdictum/ai/demo/analysis/heuristics_hu.py`). |
| Ügyvédi iroda | Law firm | |
| Ügyvezető / vezérigazgató | Managing director / chief executive officer | |
| Cégjegyzékszám (Cg.) | Company registration number | Format `01-09-987654` (court code, company form, serial number). The sample values are fictitious. |
| Adószám | Tax number | Format `12345678-1-12`. The sample values fail the checksum on purpose. |
| Helyrajzi szám (hrsz.) | Land-registry parcel number | |
| Áfa / fordított adózás | VAT / reverse-charge VAT | The sample uses normal 27% VAT as a documented simplification |
| Ft, HUF, forint | Hungarian forint | Amounts are written with spaces as thousands separators: *43 116 500 Ft* |
| „2026. július 14.” | 14 July 2026 | Hungarian date order is year, month, day. The analysis shows only as much precision as the source gives (*2026. július*, *2026*). |
| „…” | Hungarian quotation marks | Used in the Hungarian UI, for example around the quote in a source chip's tooltip; the English, Hindi and Marathi interfaces use “…” |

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
| Effort | Claude's reasoning-effort setting per task (`VERDICTUM_AI_EFFORT_ANALYSIS`, `…_DRAFT`, `…_REVISE`, `…_QA`, `…_OCR`); a firm administrator can choose another effort, and another model, per feature (*AI model and effort per feature*) |
| Prompt caching | Reuse of the unchanged system prompt and passage bundle across calls, to cut cost and latency |
| Provider | The AI backend: `anthropic` (Claude API), `bedrock` (AWS, EU region by default) or `demo` (offline, deterministic) |
| Demo mode | The `demo` provider. Offline and deterministic, with verbatim (verifiable) quotes and zero cost: hand-written analysis results for the two fictional sample cases (Hungarian and Indian), keyword-based Q&A, pattern-based drafting, and generic heuristics for other documents. |
| Legal profile | A firm's jurisdiction pack, `hu` (Hungary) or `in` (India) (`firms.legal_profile`). It sets the document and output languages, the default categories and templates, the AI prompts and the vision-OCR default. Hungarian UI: *Jogi profil*. |
| Content language, document language | The language of a document's text (`hu`, `en`, `hi` or `mr`), chosen at upload. It decides the OCR models, the stored page labels and the search configuration. The case language is the default for new documents. Hungarian UI: *A dokumentum nyelve*, *Az ügy nyelve* (case language). |
| Output language | The language the AI writes in: Hungarian for Hungarian firms; for India-profile firms the case language (analysis, Q&A) or the template's language (drafts). The interface language never changes it. |
| Starter template | A template shipped with the India profile (`is_starter`). It carries a badge and must be reviewed by an advocate before use. Hungarian UI: *Kiinduló sablon*. |
| MT badge | Marks the Hindi and Marathi interface translations as machine translations awaiting native review. |
| Job, worker | Background tasks (`document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`) stored in the `jobs` table of the database (PostgreSQL in production, claimed with `FOR UPDATE SKIP LOCKED`) and run by `python -m verdictum.worker`. Failed jobs can be retried in *Feladatok*. |
| CSRF token, Origin check | Protections against cross-site request forgery on state-changing requests |
| Active account, background account | With several accounts signed in in one browser (up to three), the active account is the one every tab uses (`vd_session`); the others wait in the background (`vd_accounts`) until the user switches to one. Background accounts are kept alive while the browser is used, up to their 12-hour limit |
| Stale tab, `account_changed` | A browser tab that still shows an account the browser has switched away from. Its requests name that user in `X-Verdictum-User` and get `409 account_changed`, so it never acts as the other account; it then reloads as the account signed in |
| TOTP | Time-based one-time password, used for two-step verification |
| Argon2id | The password-hashing algorithm |
| AES-256-GCM, HKDF | Authenticated encryption of stored files and secrets; key derivation from the master key |
| Audit log | Append-only record of security-relevant and case actions, exportable to CSV |

## 10. Indian legal terms (India profile, all verify)

These terms appear in the India profile's categories, starter templates, prompts and demo case
(`samples/in/`, entirely **fictional**: the cheque a buyer gave the supplier came back unpaid, and the
supplier prepares a complaint under section 138 of the Negotiable Instruments Act). The Hindi and Marathi
words come from the product's own texts where it has them (categories, templates, prompts, interface); the
others are working translations. Every Hindi and Marathi equivalent and every statement about Indian law
below is marked **verify** and goes to the review by an Indian advocate and native speakers. Where the
templates and the interface use different words, the reviewers decide which one stays.

### 10.1 People, courts and documents

| English | Hindi | Marathi | Notes (verify) |
|---|---|---|---|
| Advocate | अधिवक्ता | वकील | A lawyer entitled to practise before Indian courts. The Hindi and Marathi words are the interface names of the `lawyer` firm role, as the product owner chose. Demo names carry the prefix "Adv." |
| Vakalatnama (Vakil Patra) | वकालतनामा | वकीलपत्र | The document by which a party appoints an advocate to act for it in a case; also called Vakil Patra, after the Marathi वकीलपत्र. Since 2026-12-11 the Debts Recovery Tribunal templates have one for the applicant's side and one for the defendant's (objective `vakalatnama`). |
| Complainant / accused | परिवादी / अभियुक्त | फिर्यादी / आरोपी | The parties of a criminal complaint, such as a s.138 complaint. The words come from the India schema descriptions. |
| Plaintiff / defendant | वादी / प्रतिवादी | वादी / प्रतिवादी | The parties of a civil suit |
| Drawer (of a cheque) | आहरणकर्ता; the interface uses चेक जारीकर्ता | आहरणकर्ता; the interface uses धनादेश देणारी व्यक्ती, and the Marathi notice template also uses धनादेश देणारा | The person who signed the cheque. In the demo case: Vikram Kulkarni. |
| Cheque / cheque dishonour | चेक / चेक अनादरण | धनादेश / धनादेश अनादर | A cheque returned unpaid by the bank. Case type `cheque_dishonour`. |
| Cheque return memo | चेक वापसी ज्ञापन | धनादेश परत ज्ञापन | The bank's slip that returns a dishonoured cheque with the reason, e.g. "Funds Insufficient" (अपुरा निधी). Document 03 of the demo case, a scanned page. |
| Legal notice | कानूनी नोटिस | कायदेशीर नोटीस | A formal written demand sent before proceedings. For a dishonoured cheque, s.138 NI Act requires the payee to demand payment within 30 days of learning of the dishonour, and the drawer then has 15 days to pay. Objective `legal_notice`; starter templates in English, Hindi and Marathi. |
| s.138 complaint | धारा 138 एनआई अधिनियम के अंतर्गत परिवाद | एनआय कायदा कलम 138 अंतर्गत फिर्याद | The criminal complaint for a dishonoured cheque under ss.138 and 142 NI Act, to be filed within one month of the cause of action (s.142(1)(b)). Objective `cheque_complaint`; starter templates in English and Marathi. |
| JMFC (Judicial Magistrate First Class) | प्रथम श्रेणी न्यायिक मजिस्ट्रेट | प्रथम वर्ग न्यायदंडाधिकारी | The magistrate's court where a s.138 complaint is filed; in metropolitan areas a Metropolitan Magistrate (महानगर दंडाधिकारी in the Marathi template). The complaint templates leave the court as a `[[MISSING: …]]` marker. |
| Plaint | वादपत्र | दावा (वादपत्र) | The plaintiff's written claim that starts a civil suit (CPC Order VII). Objective `plaint`. |
| Written statement | लिखित कथन | लेखी कैफियत | The defendant's written answer to a plaint (CPC Order VIII). Objective `written_statement`. |
| Summary suit | संक्षिप्त वाद | संक्षिप्त दावा | A suit with a shorter procedure for a debt or liquidated demand, for example on a cheque (CPC Order XXXVII). Not a separate objective: the plaint template covers it as a variant. Demo case DA/2026/0139. |
| Regular bail application | जमानत आवेदन | जामीन अर्ज | An application to be released on bail, under BNSS s.480 before a Magistrate or s.483 before the Sessions Court or the High Court. Objective `bail_application`. |
| Pre-institution mediation | संस्थापन-पूर्व मध्यस्थता | दावापूर्व मध्यस्थी | Mediation that must be tried before a commercial suit is filed, unless urgent interim relief is sought (Commercial Courts Act, 2015, s.12A). Procedural stage `pre_institution_mediation`. |
| District Commission (CPA 2019) | जिला उपभोक्ता विवाद प्रतितोष आयोग | जिल्हा ग्राहक तक्रार निवारण आयोग | The District Consumer Disputes Redressal Commission, the first forum for consumer complaints; the starter template names it for claims up to ₹50 lakh. Objective `consumer_complaint`. |
| e-Daakhil | ई-दाखिल | ई-दाखिल | The online portal for filing consumer complaints. The consumer complaint template mentions it and asks to check the Commission's current practice. |
| Speed Post | स्पीड पोस्ट | स्पीड पोस्ट | India Post's tracked mail service. Its tracking report proves that a notice was delivered; in the demo case it is missing. |
| Debts Recovery Tribunal (DRT) | डीआरटी | डीआरटी | The tribunal that hears banks' recovery applications under the RDB Act and borrowers' securitisation applications under s.17 of the SARFAESI Act. Case types `drt_recovery` and `sarfaesi`; the product's labels use the abbreviation. |
| Securitisation application | प्रतिभूतिकरण आवेदन | प्रतिभूतीकरण अर्ज | A borrower's application to the DRT against a bank's measures under s.13(4) of the SARFAESI Act (s.17). Objective `securitisation_application`. |
| Synopsis and list of dates | सारांश एवं तिथियों की सूची | सारांश व तारखांची यादी | The short summary and the dated chronology filed with an application. Objective `synopsis`. |
| Interim application / stay | अंतरिम आवेदन / स्थगन | अंतरिम अर्ज / स्थगिती | An application within a pending case, for example to stay the bank's measures until the application is decided. Objective `interim_application`, stage `interim_relief`. |
| Affidavit / affidavit of service | शपथपत्र / तामील का शपथपत्र | प्रतिज्ञापत्र / बजावणीचे प्रतिज्ञापत्र | A sworn statement; the affidavit of service proves that papers or a notice reached the other side. Objectives `affidavit` and `service_affidavit`. |
| Praecipe | प्रेसिपी | प्रेसिपी | A short request to the registry, for example to list a matter urgently. Objective `praecipe`. |
| Undertaking | वचनपत्र | हमीपत्र | A promise to the tribunal, for example to pay instalments, given by a party or its advocate. Objective `undertaking`. |
| Memorandum of address | पते का ज्ञापन | पत्त्याचे ज्ञापन | The parties' addresses for service, filed with an application. Objective `memo_of_address`. |
| Docket | डॉकेट | डॉकेट | The back sheet of a filed paper: the court, the case, the parties and the filing advocate. Objective `docket`. |

### 10.2 Statutes

| Abbreviation | English | Hindi | Marathi | Notes (verify) |
|---|---|---|---|---|
| NI Act | Negotiable Instruments Act, 1881 | परक्राम्य लिखत अधिनियम, 1881 | परक्राम्य संलेख अधिनियम, 1881 | Cheques, promissory notes and bills of exchange; ss.138-148 cover dishonoured cheques. The Marathi name is on the product owner's list for a Maharashtra advocate to confirm. |
| CPC | Code of Civil Procedure, 1908 | सिविल प्रक्रिया संहिता, 1908 | दिवाणी प्रक्रिया संहिता, 1908 | The procedure of civil suits: plaint (Order VII), written statement (Order VIII), summary suit (Order XXXVII) |
| BNS | Bharatiya Nyaya Sanhita, 2023 | भारतीय न्याय संहिता, 2023 | भारतीय न्याय संहिता, 2023 | Criminal offences; replaced the Indian Penal Code (IPC) from 1 July 2024 |
| BNSS | Bharatiya Nagarik Suraksha Sanhita, 2023 | भारतीय नागरिक सुरक्षा संहिता, 2023 | भारतीय नागरिक सुरक्षा संहिता, 2023 | Criminal procedure, including bail; replaced the Code of Criminal Procedure (CrPC) from 1 July 2024 |
| BSA | Bharatiya Sakshya Adhiniyam, 2023 | भारतीय साक्ष्य अधिनियम, 2023 | भारतीय साक्ष्य अधिनियम, 2023 | Evidence, including the certificate for electronic records (s.63, formerly s.65B of the Evidence Act); replaced the Indian Evidence Act from 1 July 2024 |
| CPA 2019 | Consumer Protection Act, 2019 | उपभोक्ता संरक्षण अधिनियम, 2019 | ग्राहक संरक्षण कायदा, 2019 | Consumer complaints before the District, State and National Commissions |
| SARFAESI Act | Securitisation and Reconstruction of Financial Assets and Enforcement of Security Interest Act, 2002 | सरफेसी अधिनियम, 2002 | सरफेसी कायदा, 2002 | A secured creditor's measures without a court (notice under s.13(2), possession under s.13(4)) and the borrower's securitisation application to the DRT (s.17) |
| RDB Act | Recovery of Debts and Bankruptcy Act, 1993 | आरडीबी अधिनियम, 1993 | आरडीबी कायदा, 1993 | Banks' recovery applications before the DRT |
| CCA | Commercial Courts Act, 2015 | वाणिज्यिक न्यायालय अधिनियम, 2015 | वाणिज्यिक न्यायालय अधिनियम, 2015 | Commercial disputes; s.12A pre-institution mediation |

Matters that began before 1 July 2024 can still fall under the IPC, the CrPC or the Indian Evidence Act. The
India prompts therefore ask the model to name the regime and to mark the transition rules "(to be verified)".

**How to read an Indian citation**

- **"NI Act s.138"** or **"u/s 138"** means section 138 of the Negotiable Instruments Act ("u/s": under section).
- **"CPC Order XXXVII r.2"** means rule 2 of Order XXXVII of the Code of Civil Procedure.
- **"BNSS s.480 (formerly CrPC s.437)"** names the new provision and the old one it replaced.
- **"ss.138/142"** means sections 138 and 142.

### 10.3 Amounts, numbers and identifiers

| Term | Hindi | Marathi | Meaning in Verdictum |
|---|---|---|---|
| Lakh / crore | लाख / करोड़ | लाख / कोटी | 1 lakh = 1,00,000 (100,000); 1 crore = 1,00,00,000 (10 million). Indian amounts group digits this way: *₹ 4,50,000/-* is four lakh fifty thousand rupees, and "/-" marks a whole amount. Quote checking reads `4,50,000` and `450,000` as the same number. |
| ₹, Rs., INR | रु., रुपये, रुपए | रु., रुपये | The Indian rupee. The India schema maps every form to the currency code `INR`. |
| Devanagari digits | ०–९ | ०–९ | Hindi and Marathi documents may write numbers with Devanagari digits (`००४५१२`). Stored text keeps them as written. Quote checking treats them as Latin digits, and so does search in Hindi and Marathi passages; a search typed with Devanagari digits also finds the Latin form in English and Hungarian documents. Stored page labels always use Latin digits. |
| Danda | । | – (Marathi uses the full stop ".") | The Hindi sentence end; Marathi ends sentences with the full stop, as the product owner confirmed. The text splitter still ends a sentence at a danda, for Hindi and for older Marathi documents. |
| GSTIN, PAN, CIN | – | – | Goods and services tax number, permanent account number (income tax) and corporate identity number. The demo documents carry fictional values. |
| IFSC | – | – | The code of a bank branch. The demo values start with `FICT` and are fictional. |
| Pvt. Ltd. | – | – | Private limited company |

See also: [vision.md](vision.md) (screens), [workflows.md](workflows.md) (states and permissions),
[security.md](security.md), [ai-pipeline.md](ai-pipeline.md) and [translations.md](translations.md) (the
Hindi and Marathi interface and its fixed terms).
