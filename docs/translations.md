# UI translations

This document tracks the interface translations of the Verdictum web client: which languages exist, how complete
and how reviewed they are, the rules a translator follows, the fixed legal terms, and how a native speaker reviews
a machine translation.

> **Status (as of 2026-10-27).** The interface is available in English, Hungarian, Hindi and Marathi. The Hindi and
> Marathi texts are **machine-translated (2026-10-20, last changed 2026-10-27) and awaiting review by a native
> speaker.** Until that review is done, the language dropdown marks both with an *MT* badge. Legal terms in Hindi and
> Marathi must also be checked by an Indian advocate before any client demo in India (DESIGN Q8, Q9). The product
> owner confirmed on 2026-10-21 that an Indian advocate and Hindi and Marathi native speakers are available and will
> do this review; it had not started by 2026-10-27, when the last phase of the India work was documented
> ([design status](design/indic/README.md#status-2026-10-27)). So the *MT* badge, the "verify" tags and the
> starter-template notices stay until it is done
> ([USER_DECISIONS](design/indic/USER_DECISIONS.md#answers-after-phase-2-2026-10-21)). Section 5 describes the review
> and how to send corrections. The [Indian screenshots](screenshots.md#indian-demo-firm-india-legal-profile) show the
> Hindi and Marathi interface as it is today.

The UI language only changes the interface. It never changes the language of documents, OCR, search or AI output.
Those follow the document and case language (the content language).

Related documents: [Architecture §8.5 Internationalisation](architecture.md#85-internationalisation) ·
[Building blocks](building-blocks.md) · [Development](development.md) · [Third-party components](third-party.md)
(fonts) · [Glossary](glossary.md)

## Contents

1. [Languages and review status](#1-languages-and-review-status)
2. [Where the texts live and how they load](#2-where-the-texts-live-and-how-they-load)
3. [Translation rules](#3-translation-rules)
4. [Fixed legal and product terms](#4-fixed-legal-and-product-terms)
5. [Review procedure for a native speaker](#5-review-procedure-for-a-native-speaker)
6. [Checks that run in the test suite](#6-checks-that-run-in-the-test-suite)
7. [Fonts, digits and formats](#7-fonts-digits-and-formats)
8. [Bundle sizes](#8-bundle-sizes)

---

## 1. Languages and review status

| Code | Language | Shown in the dropdown as | Loading | Translation | Review status |
|---|---|---|---|---|---|
| `en` | English | English | bundled | source text | — (the reference) |
| `hu` | Hungarian | Magyar | bundled | human translation | complete |
| `hi` | Hindi | हिन्दी (Hindi) + *MT* | lazy chunk | machine-translated 2026-10-20 | **native review pending** |
| `mr` | Marathi | मराठी (Marathi) + *MT* | lazy chunk | machine-translated 2026-10-20 | **native review pending** |

Status per namespace. Every namespace has the same keys in all four languages; the counts are keys per language.
Update the two right-hand columns when a reviewer signs off a namespace (section 5).

| Namespace | Keys | Contents | `hi` status | `mr` status |
|---|---:|---|---|---|
| `common` | 159 | navigation (with the account switcher of the user menu and the hearing calendar), roles, statuses, source passages, language names, control labels, AI paused notice | MT, review pending | MT, review pending |
| `auth` | 64 | sign-in (with *Add another account* and "Continue as"), sign-out messages, two-step verification, invitations | MT, review pending | MT, review pending |
| `errors` | 101 | API error codes, password rules | MT, review pending | MT, review pending |
| `cases` | 317 | cases, members, workflow, dashboard, court details, hearing diary and each user's own calendar (India profile) | MT, review pending | MT, review pending |
| `documents` | 135 | upload (with the notice of uploads stopped by an account switch), document language, warnings, search, viewer | MT, review pending | MT, review pending |
| `analysis` | 121 | guided analysis, facts, issues, evidence | MT, review pending | MT, review pending |
| `qa` | 40 | questions and answers, example questions | MT, review pending | MT, review pending |
| `drafts` | 205 | drafting, versions, review, revision, comparison, batch mode, export (review and filing copy) | MT, review pending | MT, review pending |
| `templates` | 119 | templates, sections, placeholders (with the court and advocate placeholders), starter templates | MT, review pending | MT, review pending |
| `admin` | 533 | users, invitations, usage (with the cut-off answers per AI feature and the batch calls), budget notice, audit log (with the draft exports by format and copy, the AI budget alert, the account switch, new recovery codes, the expired invitation, the ended sign-in lock, the hearing diary, the users' own calendars and the reminder times), jobs (with the job that no longer exists and the hearing reminder), settings, AI model and effort per feature (with the output cap hint), batch drafting, the hearing reminder times (India profile), categories | MT, review pending | MT, review pending |
| `account` | 118 | profile, password, two-step verification (with new recovery codes), sessions, hearing reminders and the advocate's details for court papers (India profile) | MT, review pending | MT, review pending |
| **Total** | **1,912** | | | |

The 1,912 keys are the 1,370 keys of release `b87e2e7`, plus the 72 keys added for the India profile and document
languages (DESIGN Appendix B), minus `common:languages.coming_soon`, which was removed once Hindi and Marathi became
selectable, plus `admin:usage.recent.illustrative_model` (2026-10-21: the *illustrative* label of the demo usage rows in
the UI language), plus 14 keys from the 2026-10-27 UI audit (`auth:logout_failed`, `account:mfa.recovery_file_name`,
`cases:empty_no_create`, `cases:dashboard.no_open_cases_hint_no_create`; the labels and hints of the document warnings
`no_text`, `pdf_active_content` and `ocr_failed`, `documents:list.blocks`, `documents:list.blocks_hint` and
`documents:viewer.block_count` for Word files, and `errors:empty_file`), plus 8 keys from the search and source-drawer
fixes of the same audit (`documents:search.results_more`, `documents:search.common_words`,
`documents:viewer.highlighted_search`, `common:source.open_numbered`, `common:source.open_deleted`,
`common:source.document_deleted`, `common:source.deleted_badge`, `common:source.whole_passage`), plus
`common:source.open_deleted_unnumbered` and `analysis:review.deleted_sources` from the same audit, plus 6 keys from its
drafting and template fixes (`drafts:not_found_title`, `drafts:not_found_text`, `drafts:paragraph.flag`,
`drafts:new.template_inactive`, `templates:editor.not_found_title`, `templates:editor.not_found_text`), plus 30 keys
from its accessibility, administration and layout fixes (`common:nav.account` for the phone menu,
`common:password_visibility`, `common:source.quoted`, the four `common:pagination.*` and seven `common:date_picker.*`
control labels, the 13 `admin:audit.targets.*` names, `admin:audit.actions.auth_login_mfa_pending`,
`admin:settings.vision_fallback_deployment_off_firm_on` and `admin:settings.profile_confirm_vision_off_deployment_off`),
plus `drafts:review.deleted_sources` (2026-10-28, open bug OB-3: the review panel's note on paragraphs that cite a
deleted document), plus 4 keys of the rupee display of 2026-10-28 (`admin:money.rate_hint`,
`admin:settings.budget.label_inr`, `admin:settings.budget.errors.budget_range_inr`,
`admin:settings.budget.errors.budget_whole_rupees`), plus 35 keys of the AI model and effort per feature of 2026-10-28
(the 34 `admin:ai_models.*` keys of the settings card, among them 10 feature titles and hints and 5 effort names, and
`admin:audit.actions.firm_ai_model_settings_changed`), plus `common:ai_paused` (2026-10-30, follow-up FU-1: the notice
and tooltip of the AI buttons while the firm's AI budget is used up), plus the 4 `admin:usage.budget.notice.*` keys of
the administrators' budget notice of 2026-10-30 (follow-up FU-2), plus 2 keys of the AI budget alert of 2026-11-02
(FU-2: `admin:audit.actions.firm_ai_budget_threshold_reached` and `admin:jobs.kinds.budget_alert_email`), plus 7 keys of
the output cap of 2026-11-02 (follow-up FU-4: `admin:ai_models.cap_hint` and the 6 `admin:usage.by_feature.*` keys of
the table *Cut-off answers by feature*), minus `admin:ai_models.in_use`, which no component used and which was removed
on 2026-11-02 (follow-up FU-10), plus 38 keys of batch drafting of 2026-11-03 (follow-up FU-8: the 25
`admin:batch_drafting.*` keys of the administrator's card, `admin:audit.actions.firm_ai_batch_drafting_changed`,
`admin:jobs.kinds.draft_email`, `admin:usage.recent.batch` and `admin:usage.recent.batch_hint`, the 6
`drafts:generation.batch_*` keys of the lawyer's notice, and `errors:ai_batch_expired`, `errors:ai_batch_canceled` and
`errors:ai_batch_unavailable`), plus 16 keys of switching between signed-in accounts of 2026-11-04 (the 6 `common:nav.*`
keys `switch_account`, `switch_failed`, `add_account`, `add_account_limit`, `signed_in_as` and `logout_all`; the 5
`auth:login.*` keys `add_title`, `add_subtitle`, `add_cancel`, `continue_as` and `other_account`;
`auth:logged_out_switched`, `auth:logged_out_all` and `auth:logout_account_changed`; and `errors:account_changed` and
`errors:account_limit_reached`), plus 2 keys of its review of the same day (`admin:audit.actions.auth_account_switched`,
the audit log's label of a switch, and `documents:uploads.stopped_account_changed`, the notice that the uploads still
waiting stopped because the browser switched to another account), plus 8 keys of 2026-11-05 (the five
`account:mfa.new_codes*` keys of new recovery codes, `admin:audit.actions.auth_mfa_recovery_codes_regenerated`,
`admin:audit.actions.invitation_expired` and `admin:jobs.retry_gone`), plus 7 keys of the permanent delete of a template
of 2026-11-12 (FU-25: the 5 `templates:editor.*` keys `delete`, `delete_confirm_title`, `delete_confirm_text`, `deleted`
and `in_use`, `errors:template_in_use` and `admin:audit.actions.template_deleted`), plus
`admin:audit.actions.user_lock_expired` (2026-11-12, FU-29: the audit label of the CLI testing aid `expire-lock`), plus
77 keys of the hearing diary of 2026-11-16 (India profile: 69 `cases:*` keys, `common:nav.calendar` and 7 `admin:*`
keys, listed below), plus the 2 `common:source.chip_description*` keys of 2026-11-16 (OB-22: the accessible description
of a source chip), plus `account:profile.email_hint_admin` of 2026-11-16 (OB-26: the e-mail hint of administrators),
plus 8 keys of the Word export of analysis runs and of the questions and answers of 2026-11-16 (FU-34:
`analysis:actions.export_docx` and `export_hint`, `qa:export_docx`, `export_hint` and `copy_answer`,
`admin:audit.actions.analysis_exported` and `qa_exported`, and `errors:analysis_not_succeeded`), plus the 6
`cases:document_search.*` keys of the search across one's cases (2026-11-16, FU-35), plus
`common:ai_context.duplicates_left_out` (2026-11-16, FU-36: possible duplicates left out of AI work), plus 8 keys of the
AI usage CSV export of 2026-11-16 (FU-37: the 5 `admin:usage.export*` keys of the link,
`admin:audit.actions.usage_exported`, `admin:audit.prefixes.usage` and `admin:audit.targets.ai_usage`), plus 3 keys of
the copy of a template of 2026-11-16 (FU-38: `templates:editor.copy`, `editor.copy_suffix` and `editor.copied`), plus
the 4 `cases:list.*` keys of the case list's case type and stage filters (2026-11-16, FU-39), plus 7 keys of the jobs
list of 2026-11-16 (FU-40: `admin:jobs.columns.started_by` and the 6 `admin:jobs.subject.*` keys), plus 12 keys of the
change of a user's e-mail address of 2026-11-16 (FU-41: the 10 `admin:users.action.change_email.*` keys,
`admin:audit.actions.user_email_changed` and `admin:jobs.kinds.email_change_notice`; it gave
`account:profile.email_hint` and `email_hint_admin` of OB-26 their final values), plus `cases:members.last_owner_hint`
(2026-11-16, FU-42: the hint at the role of a case's only owner), plus `documents:viewer.flow_text` and
`documents:viewer.flow_text_hint` (2026-11-16, FU-43: the viewer's *Flow text*), plus the 6
`account:hearing_reminders.*` keys of the same day (FU-46, listed below), plus the 6 `cases:court.ecourts_*` keys of the
same day (FU-47, listed below), plus the 21 keys of the calendar subscription link of the same day (FU-48, listed
below), plus the 13 keys of each user's own calendar of the same day (FU-50, listed below), plus the 19 keys of the
morning reminder and the firm's reminder times of the same day (FU-51, listed below), minus `cases:fields.my_role`, the
header of the case list's role column, removed on 2026-11-17 (OB-28: the role moved under the case title), plus the 45
keys of the details from eCourts of 2026-11-17 (FU-47, listed below), plus the 16 `account:advocate_profile.*` keys of
the advocate's details for court papers and the 12 `templates:placeholders.*` keys of the court and advocate
placeholders of 2026-12-11, plus the 14 keys of the filing copy and the PDF export of the same day (the 12
`drafts:export_menu.*` keys and `errors:pdf_unavailable` and `errors:pdf_failed`; all three listed below), plus the 3
audit labels of a draft export by format and copy of the same day (OB-32, listed below). The table was
recounted from the bundles on 2026-12-11: its `cases` row and its total had been 43 keys short (1,824 instead of 1,867
before that day's keys). Both translations were machine-written on 2026-10-20 (Hindi by WP2a, Marathi by WP2b); the
strings changed on 2026-10-21 for the English default (placeholder examples, missing-data marker hints, the illustrative
label) were machine-written that day, and so were the Hindi and Marathi texts of the 2026-10-27 keys, of
`drafts:review.deleted_sources` (2026-10-28; native review pending, like the rest) and of the reworded
`errors:alert.retry_after` (now a duration such as "15 minutes" instead of seconds), `errors:rate_limited` (no longer
"wait a moment", which the named wait could contradict) and `documents:search.placeholder` (the en, hi and mr texts for
a Hungarian-profile firm say how to search instead of naming translated terms that cannot match Hungarian documents).
The Hindi and Marathi texts of the 4 rupee keys of 2026-10-28 and of the reworded `admin:usage.budget.disabled` (no
longer "USD 0 budget", since these interfaces show rupees) were machine-written on 2026-10-28, **native review
pending**. So were the Hindi and Marathi texts of the 35 AI model keys of 2026-10-28 (`admin:ai_models.*`,
`admin:audit.actions.firm_ai_model_settings_changed`): machine-written, **native review pending**. The Hungarian texts
of those keys were written with the English ones; "alaposság" renders *effort*. Model names (Claude Opus 5.5, Sonnet
5.5, Haiku 5.5) are product names and are not translated. The Hindi and Marathi texts of `common:ai_paused` (2026-10-30)
were machine-written, **native review pending**: Hindi "जब तक कोई प्रशासक फ़र्म का AI बजट नहीं बढ़ाता, तब तक AI सुविधाएँ
रोकी गई हैं।", Marathi "प्रशासक फर्मचे AI अंदाजपत्रक वाढवत नाहीत तोपर्यंत AI वैशिष्ट्ये थांबवलेली आहेत." (the Marathi
*budget* term अंदाजपत्रक of section 4.1; प्रशासक for *administrator*, as in `errors:ai_budget_exceeded`). The Hungarian
text was written with the English one. The Hindi and Marathi texts of the 4 budget notice keys of 2026-10-30
(`admin:usage.budget.notice.*`) are machine-written, **native review pending**; the Hungarian ones were written with the
English ones and use *MI-költségkeret*, as the lawyers' `errors:ai_budget_exceeded` does.

The Hindi and Marathi texts of the 2 AI budget alert keys of 2026-11-02 are machine-written, **native review
pending**: `admin:audit.actions.firm_ai_budget_threshold_reached` Hindi "मासिक AI बजट का 90% या 100% उपयोग हुआ",
Marathi "मासिक AI अंदाजपत्रकाचा 90% किंवा 100% वापर झाला" (English "Monthly AI budget 90% or 100% used", Hungarian
"A havi MI-költségkeret 90%-a vagy 100%-a felhasználva"); `admin:jobs.kinds.budget_alert_email` Hindi "AI बजट
सूचना ई-मेल", Marathi "AI अंदाजपत्रक सूचना ई-मेल" (English "AI budget alert e-mail", Hungarian "MI-költségkeret
értesítő e-mail").

The texts of the output cap and passage budget work of 2026-11-02 (follow-ups FU-4 and FU-5) are machine-written in
Hindi and Marathi, **native review pending**; the Hungarian ones were written with the English ones (*csonkolt*
for *truncated*, as in `common:status.truncated`, and *szakasz* for a document passage, as in the analysis texts).
They are `admin:ai_models.cap_hint` (the hint at the efforts `xhigh` and `max` that an answer can be cut off at the
feature's output cap; Hindi "{{effort}} प्रयास स्तर पर Claude अधिक देर तक सोचता है, ...", Marathi "{{effort}} प्रयत्न
पातळीवर Claude जास्त वेळ विचार करतो, ..."), the 6 `admin:usage.by_feature.*` keys (title Hindi "सुविधा के अनुसार
अधूरे उत्तर", Marathi "वैशिष्ट्यानुसार अपूर्ण प्रतिसाद", Hungarian "Csonkolt válaszok funkciónként"; *truncated* is
अधूरा in Hindi and अपूर्ण in Marathi, as in `common:status.truncated`), and the reworded
`admin:ai_models.haiku_warning`, which now says that Claude Haiku 5.5 gets at most 80,000 tokens of case passages
per call (Hindi अंश and Marathi उतारे for *passages*, as in the analysis texts). Hindi sentences end with the danda
and Marathi ones with the full stop. `admin:ai_models.in_use` was removed from all four bundles (FU-10).

The Hindi and Marathi texts of the 38 batch drafting keys of 2026-11-03 (follow-up FU-8) are machine-written,
**native review pending**; the Hungarian ones were written with the English ones. Terms: *batch* is बैच in Hindi
and बॅच in Marathi (the Marathi *mode* is पद्धत, "बॅच पद्धतीने"; the Hindi one मोड), *kötegelt* / *köteg* in
Hungarian (*kötegelt tervezetkészítés* for *batch drafting*); *zero data retention* is kept in English in brackets
after शून्य डेटा प्रतिधारण (Hindi), शून्य डेटा जतन (Marathi) and *nulla adatmegőrzés* (Hungarian); *half price* is
आधी कीमत (Hindi), निम्मी किंमत (Marathi) and *fél ár* (Hungarian). For example `admin:batch_drafting.title` Hindi "बैच
में मसौदा निर्माण (आधी कीमत)", Marathi "बॅचमध्ये मसुदा निर्मिती (निम्म्या किमतीत)", Hungarian "Kötegelt tervezetkészítés
(fél áron)", and `drafts:generation.batch_title` Hindi "मसौदा बैच मोड में तैयार हो रहा है", Marathi "मसुदा बॅच पद्धतीने
तयार होत आहे", Hungarian "A tervezet kötegelt módban készül". Hindi sentences end with the danda and Marathi ones
with the full stop. On the same day (follow-up FU-20) `admin:batch_drafting.tradeoff_fallback` and
`admin:batch_drafting.confirm_on_text` were reworded in all four languages (a section declined in its batch is
written once more by a direct request at the normal price), machine-written in Hindi and Marathi, **native review
pending**; and the drafting service got the review note `batch_retry_note` in `backend/verdictum/ai/output_text.py`
(`DRAFT_TEXTS`, written into a draft in the draft's language): Hindi "बैच अनुरोध में मॉडल ने यह खंड अस्वीकार किया; इसे
सामान्य कीमत पर एक सीधे अनुरोध ने लिखा।", Marathi "बॅच विनंतीत मॉडेलने हा विभाग नाकारला; तो नेहमीच्या किमतीत थेट विनंतीने
लिहिला.", Hungarian "A kötegelt kérést a modell elutasította; a szakaszt egy közvetlen kérés írta meg, szokásos
áron.", also machine-written in Hindi and Marathi, **native review pending**.

The Hindi and Marathi texts of the 16 switch-account keys of 2026-11-04 are machine-written, **native review
pending**; the Hungarian ones were written with the English ones and have not been checked by a Hungarian speaker
yet. *Account* is खाता in Hindi and खाते in Marathi, as in `common:nav.account`; *sign out* stays साइन आउट, as in
`common:nav.logout`. For example `common:nav.switch_account` Hindi "खाता बदलें", Marathi "खाते बदला", Hungarian
"Fiókváltás"; `common:nav.add_account` Hindi "दूसरा खाता जोड़ें", Marathi "दुसरे खाते जोडा", Hungarian "Másik fiók
hozzáadása"; `common:nav.logout_all` Hindi "सभी खातों से साइन आउट करें", Marathi "सर्व खात्यांमधून साइन आउट करा",
Hungarian
"Kijelentkezés minden fiókból"; `auth:login.continue_as` Hindi "इस खाते से जारी रखें", Marathi "या खात्याने पुढे सुरू
ठेवा",
Hungarian "Folytatás ezzel a fiókkal". The sentences, such as `errors:account_changed` (Hindi "इस बीच यह ब्राउज़र किसी
दूसरे खाते पर बदल गया है। पृष्ठ अब वह खाता दिखाता है जिसमें साइन इन किया गया है।", Marathi "दरम्यानच्या काळात हा ब्राउझर
दुसऱ्या
खात्यावर बदलला आहे. पृष्ठ आता साइन इन असलेले खाते दाखवते."), end with the danda in Hindi and the full stop in Marathi.
The number in `errors:account_limit_reached` and `common:nav.add_account_limit` (`{{max}}`, 3) comes from the server:
`details.max_accounts` of the error and `max_accounts` of `GET /api/auth/accounts`. The 2 keys of the review are
machine-written in Hindi and Marathi too, **native review pending**: `admin:audit.actions.auth_account_switched` Hindi
"खाता बदला गया", Marathi "खाते बदलले", Hungarian "Fiókváltás" (a label, without a sentence end, like the other audit
actions); `documents:uploads.stopped_account_changed` Hindi "अपलोड रुक गए, क्योंकि यह ब्राउज़र किसी दूसरे खाते पर बदल गया
है। अपलोड न हुई फ़ाइलें: {{count}}।", Marathi "अपलोड थांबले, कारण हा ब्राउझर दुसऱ्या खात्यावर बदलला आहे. अपलोड न झालेल्या
फाइल: {{count}}.", Hungarian "A feltöltés leállt, mert ez a böngésző másik fiókra váltott. Fel nem töltött fájlok:
{{count}}."

The Hindi and Marathi texts of the 8 keys of 2026-11-05 (FU-23 and the product owner's answers of that day) are
machine-written, **native review pending**; the Hungarian ones were written with the English ones. *Recovery code*
stays रिकवरी कोड in Hindi and पुनर्प्राप्ती कोड in Marathi, as in the existing `account:mfa.*` keys. They are:

- `account:mfa.new_codes` ("Make new recovery codes"): Hindi "नए रिकवरी कोड बनाएँ", Marathi "नवीन पुनर्प्राप्ती कोड तयार
  करा", Hungarian "Új helyreállítási kódok készítése"; `account:mfa.new_codes_submit` ("Make new codes"), Hindi "नए
  कोड बनाएँ", Marathi "नवीन कोड तयार करा";
- `account:mfa.new_codes_text`, `new_codes_success` and `new_codes_replaced`, sentences that end with the danda in
  Hindi and the full stop in Marathi: `new_codes_replaced` ("Your previous recovery codes no longer work.") Hindi
  "आपके पिछले रिकवरी कोड अब काम नहीं करते।", Marathi "आपले पूर्वीचे पुनर्प्राप्ती कोड आता चालत नाहीत.", Hungarian "A
  korábbi helyreállítási kódjai már nem érvényesek.";
- the audit labels (labels, without a sentence end): `admin:audit.actions.auth_mfa_recovery_codes_regenerated` ("New
  recovery codes made") Hindi "नए रिकवरी कोड बनाए गए", Marathi "नवीन पुनर्प्राप्ती कोड तयार केले", Hungarian "Új
  helyreállítási kódok készültek"; `admin:audit.actions.invitation_expired` ("Invitation expired (testing command)")
  Hindi "आमंत्रण की अवधि समाप्त की गई (परीक्षण कमांड)", Marathi "आमंत्रणाची मुदत संपवली (चाचणी आदेश)", Hungarian
  "Meghívó lejárttá téve (tesztparancs)";
- `admin:jobs.retry_gone` ("The job no longer exists, for example because its document was deleted. The list has
  been refreshed."): Hindi "यह कार्य अब मौजूद नहीं है, उदाहरण के लिए क्योंकि उसका दस्तावेज़ हटा दिया गया था।
  सूची रीफ़्रेश कर दी गई है।", Marathi "हे कार्य आता अस्तित्वात नाही, उदाहरणार्थ त्याचा दस्तऐवज हटवला
  गेल्यामुळे. यादी रीफ्रेश केली आहे.", Hungarian "A feladat már nem létezik, például mert a dokumentumát
  törölték. A lista frissült.".

One existing key changed its value the same day: `common:nav.user_menu`, the user menu's accessible name, now starts
with the name and firm the button shows (WCAG 2.5.3 *Label in Name*,
[OB-16](open-bugs.md#ob-16-the-user-menus-visible-text-starts-with-initials-that-its-accessible-name-leaves-out),
fixed on 2026-11-12 with a person icon in the avatar; the key stayed as it is): English "{{name}}, {{firm}}: user
menu", Hungarian "{{name}}, {{firm}}: felhasználói menü", Hindi "{{name}}, {{firm}}: उपयोगकर्ता मेनू", Marathi
"{{name}}, {{firm}}: वापरकर्ता मेनू" (machine-written, **native review pending**).

On 2026-11-12 `drafts:history.show`, the accessible name of a version button in a draft's history, changed its value
for the same reason
([OB-18](open-bugs.md#ob-18-the-version-buttons-of-a-drafts-history-are-named-view-vn-but-show-vn-and-the-source)):
it starts with the version and the source the button shows, then says what the button does, and has a second
placeholder, `{{source}}`, the translated `drafts:source.*` label of the badge. It was "View v{{version}}" (Hungarian
"v{{version}} megtekintése", Hindi "v{{version}} देखें", Marathi "v{{version}} पाहा"); it is now English
"v{{version}}, {{source}}: view this version", Hungarian "v{{version}}, {{source}}: a verzió megtekintése", Hindi
"v{{version}}, {{source}}: यह संस्करण देखें", Marathi "v{{version}}, {{source}}: ही आवृत्ती पाहा" (a label, without a
sentence end; the Hindi and Marathi texts are machine-written, **native review pending**, and the Hungarian one was
written with the English one).

The same day four Hungarian accessible names changed, again so that each starts with the word its button shows
([OB-19](open-bugs.md#ob-19-hungarian-törlés-in-the-documents-table-is-named-with-another-word-form)): they used
another form of that word, which axe does not count. `documents:list.delete_label` (the documents table's *Törlés*)
was "{{name}} törlése" and is "Törlés: {{name}}"; `cases:members.remove_label` (*Eltávolítás* in a case team) was
"{{name}} eltávolítása az ügyből" and is "Eltávolítás az ügyből: {{name}}"; `admin:invitations.revoke_label`
(*Visszavonás* of a pending invitation) was "{{email}} meghívójának visszavonása" and is "Visszavonás: {{email}}
meghívója"; `admin:jobs.retry_label` (*Újraindítás* of a failed job) was "{{kind}} feladat újraindítása" and is
"Újraindítás: {{kind}} feladat". The visible Hungarian texts and the English, Hindi and Marathi values did not change.

The Hindi and Marathi texts of the 7 keys of the permanent delete of a template of 2026-11-12
([FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)) are machine-written, **native review pending**; the
Hungarian ones were written with the English ones. *Delete permanently* is स्थायी रूप से हटाएँ in Hindi, कायमचा हटवा in
Marathi and *végleges törlés* in Hungarian; *template* stays टेम्पलेट and नमुना, *draft* मसौदा and मसुदा, as in the
existing keys, and the dialog names the button *Install missing defaults* by its label in each bundle
(`admin:settings.install_defaults`). They are:

- `templates:editor.delete` ("Delete permanently"): Hindi "स्थायी रूप से हटाएँ", Marathi "कायमचा हटवा", Hungarian
  "Végleges törlés"; `templates:editor.delete_confirm_title` ("Delete the template permanently?"): Hindi
  "टेम्पलेट स्थायी रूप से हटाएँ?", Marathi "नमुना कायमचा हटवायचा?", Hungarian "Véglegesen törli a sablont?";
- the sentences `templates:editor.delete_confirm_text`, `deleted` and `in_use` and `errors:template_in_use`, which
  end with the danda in Hindi and the full stop in Marathi: `deleted` ("The template was deleted permanently.")
  Hindi "टेम्पलेट स्थायी रूप से हटा दिया गया।", Marathi "नमुना कायमचा हटवला.", Hungarian "A sablon véglegesen
  törölve."; `in_use` ("Drafts made from it: {{count}}. …") Hindi "इससे बने मसौदे: {{count}}। …", Marathi "यातून
  तयार झालेले मसुदे: {{count}}. …", Hungarian "Ebből készült tervezetek: {{count}}. …";
- the audit label `admin:audit.actions.template_deleted` ("Template deleted permanently", without a sentence
  end): Hindi "टेम्पलेट स्थायी रूप से हटाया गया", Marathi "नमुना कायमचा हटवला", Hungarian "Sablon véglegesen
  törölve".

The same day the audit log got the label of the second CLI testing aid, `expire-lock`
([FU-29](follow-ups.md#fu-29-the-second-lockout-and-the-4-hour-cap-in-a-browser)):
`admin:audit.actions.user_lock_expired` ("Sign-in lock ended (testing command)", a label without a sentence end):
Hindi "साइन-इन लॉक की अवधि समाप्त की गई (परीक्षण कमांड)", Marathi "साइन इन लॉकची मुदत संपवली (चाचणी आदेश)", Hungarian
"Bejelentkezési zárolás lejárttá téve (tesztparancs)". It follows `invitation_expired` (*testing command* is परीक्षण
कमांड, चाचणी आदेश and *tesztparancs*) and `user_unlocked` (*sign-in lock* is साइन-इन लॉक, साइन इन लॉक and
*bejelentkezési zárolás*); the Hindi and Marathi texts are machine-written, **native review pending**, and the
Hungarian one was written with the English one.

The 77 keys of the hearing diary and calendar of 2026-11-16 (India profile; the owner's decision in
[USER_DECISIONS.md](design/indic/USER_DECISIONS.md)) are: the tab `cases:tabs.hearings`; the seven court fields
`cases:fields.court_name` to `opposing_advocate`; the 9 `cases:court.*` keys (the card title, placeholders, the CNR hint
and `hall_value`); the 3 `cases:validation.*` keys `cnr`, `hearing_day` and `hearing_time`; the 37 `cases:hearings.*`
keys of the diary, its dialog and its fields; the 12 `cases:calendar.*` keys of the calendar page; `common:nav.calendar`;
and in `admin` the 4 audit labels `case_hearing_added`, `case_hearing_updated`, `case_hearing_deleted` and
`hearing_calendar_downloaded`, the target `admin:audit.targets.hearing`, the filter group
`admin:audit.prefixes.hearing` and the job kind `admin:jobs.kinds.hearing_reminder`. Their Hindi and Marathi texts
are machine-written, **native review pending**; the Hungarian ones were written with the English ones (a Hungarian
firm never sees them, but a user of an India firm may choose Magyar). The terms: *hearing* is सुनवाई (pl. सुनवाइयाँ)
in Hindi, सुनावणी (pl. सुनावण्या) in Marathi and *tárgyalás* in Hungarian; *next hearing* अगली सुनवाई, पुढील सुनावणी,
*következő tárgyalás*; *outcome* परिणाम, निष्कर्ष, *eredmény*; *purpose* प्रयोजन, उद्देश, *tárgy*; *court hall*
न्यायालय कक्ष in both Devanagari languages and *tárgyalóterem*; *calendar* कैलेंडर, कॅलेंडर, *naptár*; *CNR number*
keeps the Latin letters (CNR संख्या, CNR क्रमांक, *CNR-szám*); *court* stays न्यायालय (§4.2); *opposing advocate*
विरोधी पक्ष के अधिवक्ता and विरुद्ध पक्षाचे वकील, from *opposing party* and *advocate* of §4.1; *case diary* मामले की डायरी and
प्रकरणाची दैनंदिनी (verify). Counts are phrased without plural forms (`hearings: {{count}}`, `+{{count}} more`), as
elsewhere. Sentences end with the danda in Hindi and the full stop in Marathi.

The Hindi and Marathi texts of the 8 keys of the AI usage CSV export of 2026-11-16
([FU-37](follow-ups.md#fu-37-export-ai-usage-and-costs-per-case-as-csv)) are machine-written, **native review
pending**; the Hungarian ones were written with the English ones and use *MI*, never *AI*. They follow the audit
log's export texts (`admin:audit.export*`): *Export CSV* is "CSV निर्यात करें" (Hindi), "CSV निर्यात करा" (Marathi)
and "CSV exportálás" (Hungarian); an AI *call* is कॉल in both, as in `admin:usage.recent.*`, and *hívás* in
Hungarian; the hint names the currency USD, as the budget field does, because the file holds US$ amounts in every
interface language. For example `admin:usage.export_done` Hindi "AI उपयोग की CSV फ़ाइल डाउनलोड हो गई।", Marathi "AI
वापराची CSV फाइल डाउनलोड झाली.", Hungarian "Az MI-használat CSV-fájlja letöltve."; the audit label
`admin:audit.actions.usage_exported` ("AI usage exported", without a sentence end) Hindi "AI उपयोग निर्यात किया
गया", Marathi "AI वापर निर्यात केला", Hungarian "MI-használat exportálva".

The Hindi and Marathi texts of the 3 keys of the copy of a template of 2026-11-16
([FU-38](follow-ups.md#fu-38-copy-a-template)) are machine-written, **native review pending**; the Hungarian ones
were written with the English ones. *Copy* (the noun) is प्रति in Hindi and प्रत in Marathi; *template* stays
टेम्पलेट and नमुना, *draft* मसौदा and मसुदा, and the switch is named by its label “सक्रिय” (*Active*), as in
`templates:editor.inactive_notice`. `templates:editor.copy` is Hindi "टेम्पलेट की प्रति बनाएँ", Marathi "नमुन्याची
प्रत तयार करा", Hungarian "Sablon másolása"; `editor.copy_suffix`, added to the copy's name by the editor, is
"(प्रति)", "(प्रत)" and "(másolat)"; `editor.copied` ("The copy was made and opened. …") Hindi "प्रति बना दी गई
और खोल दी गई। …", Marathi "प्रत तयार झाली आणि उघडली. …", Hungarian "A másolat elkészült és megnyílt. …".

The Hindi and Marathi texts of the 7 keys of the jobs list of 2026-11-16
([FU-40](follow-ups.md#fu-40-name-the-case-the-document-or-draft-and-the-user-in-the-jobs-list)) are machine-written,
**native review pending**; the Hungarian ones were written with the English ones. They are labels without a
sentence end. `admin:jobs.columns.started_by` ("Started by") is Hindi "किसने शुरू किया", Marathi "कोणी सुरू केले",
Hungarian "Indította"; the subjects name the object with `{{name}}`, for example `admin:jobs.subject.document`
("Document: {{name}}") Hindi "दस्तावेज़: {{name}}", Marathi "दस्तऐवज: {{name}}", Hungarian "Dokumentum: {{name}}", and
`admin:jobs.subject.analysis` ("Analysis step: {{name}}", the name being the step's label of
`analysis:steps.*.label`) Hindi "विश्लेषण चरण: {{name}}", Marathi "विश्लेषण टप्पा: {{name}}", Hungarian "Elemzési
lépés: {{name}}"; *deleted* is हटाया गया in Hindi and हटवला / हटवले in Marathi, as in `common:source.deleted_badge`, and
*törölve* in Hungarian ("Dokumentum (törölve)").

The Hindi and Marathi texts of the 13 keys of the change of a user's e-mail address of 2026-11-16
([FU-41](follow-ups.md#fu-41-let-an-administrator-change-a-users-e-mail-address)) are machine-written, **native
review pending**; the Hungarian ones were written with the English ones. *Email address* is ईमेल पता in Hindi and
ईमेल पत्ता in Marathi, as in `account:profile.email`, and *e-mail-cím* in Hungarian; *two-step verification*,
*session* and *device* follow the existing keys (द्वि-चरणीय सत्यापन, सत्र, डिवाइस; द्वि-स्तरीय पडताळणी, सत्र, डिव्हाइस;
*kétlépcsős azonosítás*, *munkamenet*, *eszköz*), and *Administration › Users* is written with the navigation
labels (प्रशासन › उपयोगकर्ता, प्रशासन › वापरकर्ते, Adminisztráció › Felhasználók). For example
`admin:users.action.change_email.menu` Hindi "ईमेल पता बदलें", Marathi "ईमेल पत्ता बदला", Hungarian "E-mail-cím
módosítása"; the audit label `admin:audit.actions.user_email_changed` ("Email address changed", without a sentence
end) Hindi "ईमेल पता बदला गया", Marathi "ईमेल पत्ता बदलला", Hungarian "E-mail-cím módosítva"; and the new
`account:profile.email_hint_admin` ("You can change email addresses, your own included, under Administration ›
Users.") Hindi "आप प्रशासन › उपयोगकर्ता में ईमेल पते बदल सकते हैं, अपना भी।", Marathi "आपण प्रशासन › वापरकर्ते
येथे ईमेल पत्ते बदलू शकता, आपलाही.", Hungarian "Az e-mail-címeket – a sajátját is – az Adminisztráció ›
Felhasználók oldalon módosíthatja.". The same day the existing `account:profile.email_hint`, which lawyers and
assistants see, changed its value from "Contact your firm administrator to change your email address." to "Your
firm administrator can change your email address." (Hungarian "Az e-mail-címét az iroda adminisztrátora
módosíthatja.", Hindi "आपकी फ़र्म के प्रशासक आपका ईमेल पता बदल सकते हैं।", Marathi "आपल्या फर्मचे प्रशासक आपला ईमेल
पत्ता बदलू शकतात."; machine-written, **native review pending**).

**Texts outside the interface bundles: the notice of a changed sign-in address.** The e-mail to the previous and to
the new address when an administrator changes a user's sign-in address (2026-11-16, FU-41) is written in the user's
interface language from `backend/verdictum/services/email_change_notices.py` (`TEXTS`, one `NoticeTexts` per
language): the title (Hindi "आपका साइन-इन ईमेल पता बदल दिया गया", Marathi "आपला साइन इन ईमेल पत्ता बदलला", Hungarian
"Megváltozott a bejelentkezési e-mail-címe"), one sentence pair for the previous and one for the new address, the
note to contact the firm's administrator about an unexpected change, the labels *Firm* and *Sign in* and the
closing line; the greetings are those of the other e-mails, and the Marathi text addresses the reader with the
formal आपण, as the other Marathi e-mails do (since OB-27). The Hindi and Marathi texts are machine-written,
**native review pending**; `backend/tests/test_admin_user_email.py` checks that the Hindi sentences end with the
danda and that the Marathi ones have none.

The 6 keys of the hearing reminder switch of 2026-11-16
([FU-46](follow-ups.md#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)) are
`account:hearing_reminders.title`, `label`, `description`, `email_off`, `saved_on` and `saved_off`: the card on
*Account security*, shown in India-profile firms only. Their Hindi and Marathi texts are machine-written, **native
review pending**; the Hungarian ones were written with the English ones. *Reminder* is अनुस्मारक in Hindi and स्मरण in
Marathi, as in the job name `admin:jobs.kinds.hearing_reminder`, and *emlékeztető* in Hungarian; the Marathi texts use
the formal आपल्या and आपल्याला.

The 6 keys of *Check on eCourts* of 2026-11-16
([FU-47](follow-ups.md#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number)) are
`cases:court.ecourts_check`, `ecourts_hint`, `ecourts_district`, `ecourts_high_court`, `ecourts_copied` and
`ecourts_copy_failed`: the menu next to the CNR number. Their Hindi and Marathi texts are machine-written, **native
review pending**; the Hungarian ones were written with the English ones. *eCourts* and *CNR* keep their Latin letters
(the name of the service and of its number); *case status* is मामला स्थिति and प्रकरण स्थिती, *district and taluka
courts* ज़िला और तालुका न्यायालय and जिल्हा व तालुका न्यायालये, *High Courts* उच्च न्यायालय and उच्च न्यायालये (verify),
and in Hungarian *kerületi és taluka bíróságok* and *Felsőbíróságok (High Courts)*.

The 45 keys of the details from eCourts of 2026-11-17
([FU-47](follow-ups.md#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number)) are
`cases:court.ecourts_import` (the menu entry *Fill in from an eCourts page*) and the 44 `cases:ecourts_import.*` keys of
the dialog *Details from eCourts* and of the receiving page `/ecourts-receive` (`ecourts_import.receive.*`);
`cases:court.ecourts_hint` changed the same day (the page opens in a small window). Their Hindi and Marathi texts are
machine-written, **native review pending**; the Hungarian ones were written with the English ones. *Send to Verdictum*
is *Verdictum को भेजें* and *Verdictum ला पाठवा* (*Küldés a Verdictumba*), *bookmarks bar* बुकमार्क बार in both,
*disposed* निस्तारित and निकाली (verify), *nature of disposal* निस्तारण का प्रकार and निकालाचे स्वरूप (verify);
*eCourts*, *CNR*, *CAPTCHA* and the key names *Ctrl+A* keep their Latin letters. The Marathi texts use the formal आपण,
आपल्या and आपण … शकता.

The 21 keys of the calendar subscription link of 2026-11-16
([FU-48](follow-ups.md#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date)) are the 19
`cases:calendar.feed.*` keys of the card on the *Calendar* page (`title`, `intro`, `create`, `shown_title`, `warning`,
`link_label`, `copy`, `how_to`, `done`, `active_since`, `last_used`, `never_used`, `replace`, `replace_title`,
`replace_message`, `revoke`, `revoke_title`, `revoke_message`, `revoked`) and the audit labels
`admin:audit.actions.hearing_feed_created` and `hearing_feed_revoked`. Their Hindi and Marathi texts are
machine-written, **native review pending**; the Hungarian ones were written with the English ones. *Subscription link*
is सदस्यता लिंक in Hindi, सदस्यता दुवा in Marathi (*link* is दुवा there, as in the invitation keys) and
*feliratkozási hivatkozás* in Hungarian. `how_to` names the menus of Google Calendar, Outlook and the iPhone as their
English versions call them (the Hindi and Marathi texts say so; verify against the apps' Hindi and Marathi menus), and
the Hungarian one as their Hungarian versions do (verify).

The 13 keys of each user's own calendar of 2026-11-16
([FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings)) are the 8 `cases:hearings.my_calendar.*`
keys of the control on the *Hearings* tab (`add`, `in`, `remove`, `remove_label`, `hint_out`, `hint_in`, `added`,
`removed`), the 3 keys of the empty calendar on the *Calendar* page (`cases:calendar.no_cases_title`, `no_cases_text`,
`open_cases`) and the audit labels `admin:audit.actions.hearing_calendar_added` and `hearing_calendar_removed`. The same
day 7 texts changed with them, so that *Add to my calendar* means only the new control: the `.ics` buttons
`cases:hearings.add_to_calendar` and `add_to_calendar_of` ("Download for my calendar app") and
`cases:calendar.download_upcoming` ("Download upcoming hearings for my calendar app"), and `cases:calendar.description`,
`cases:calendar.empty`, `cases:calendar.feed.intro` and `account:hearing_reminders.description`, which now speak of the
cases in the user's calendar. Their Hindi and Marathi texts are machine-written, **native review pending**; the
Hungarian ones were written with the English ones. *My calendar* is मेरा कैलेंडर in Hindi, माझे कॅलेंडर in Marathi and
*a naptáram* in Hungarian; *calendar app* is कैलेंडर ऐप, कॅलेंडर ॲप and *naptáralkalmazás*. The Marathi texts use the
formal आपण, आपला and आपल्या, as the bundles do since OB-27. The Hungarian `remove_label` puts the visible *Eltávolítás* first ("Eltávolítás a naptáramból: ez az ügy"), as
`labelInName.test.ts` requires.

The 19 keys of the morning reminder and the firm's reminder times of 2026-11-16
([FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)) are the 12
`admin:hearing_reminders.*` keys of the card in *Admin › Settings* (`title`, `intro`, `evening_label`, `hours_hint`,
`morning_switch`, `morning_switch_hint`, `morning_label`, `default_option`, `saved`, `email_off`,
`disabled_by_deployment`, `load_error`), the audit label `admin:audit.actions.firm_hearing_reminders_changed`, and the 6
new `account:hearing_reminders.*` keys of the second switch on *Account security* (`label_morning`,
`description_morning`, `morning_off_by_firm`, `times_hint`, `saved_morning_on`, `saved_morning_off`). The same day 3
texts of that card changed: `account:hearing_reminders.description` names the firm's evening time (`{{time}}`), and
`saved_on` and `saved_off` say *Evening reminders* now that there are two. Their Hindi and Marathi texts are
machine-written, **native review pending**; the Hungarian ones were written with the English ones. *Evening* and
*morning* are शाम and सुबह in Hindi, संध्याकाळ and सकाळ in Marathi, *esti* and *reggeli* in Hungarian; *India time* is
भारतीय समय, भारतीय वेळेनुसार and *indiai idő szerint*. The time (`{{time}}`, `{{min}}`, `{{max}}`) is written by the
interface (`formatReminderHour`: 18:00 in English and Hungarian, 06:00 pm in Hindi and Marathi), so the Hindi and
Marathi texts put it in brackets after the words for India time instead of before बजे or वाजता. The Marathi texts use
the formal आपण, आपला, आपल्या and आपल्याला.

**Texts outside the interface bundles: the hearing reminder e-mail and the calendar files.** The e-mail the worker sends
the evening before a hearing (2026-11-16, India profile) is written in each member's interface language from
`backend/verdictum/services/hearing_reminders.py` (`TEXTS`, one `ReminderTexts` per language): the subject (Hindi "कल की
सुनवाइयाँ, {date}", Marathi "उद्याच्या सुनावण्या, {date}", Hungarian "Holnapi tárgyalások, {date}"), the opening
sentence, *time not set*, *court hall*, the labels *Open the case's hearings*, *Firm* and *Your calendar*, a
confidentiality note (the e-mail names no case and no party), the closing line and, since FU-46, where to switch the
reminders off (Hindi "आप Verdictum में खाता सुरक्षा पृष्ठ पर ये अनुस्मारक ई-मेल बंद कर सकते हैं।", Marathi "आपण
Verdictum मधील खात्याची सुरक्षा या पृष्ठावर हे स्मरण ई-मेल बंद करू शकता.", Hungarian "Az emlékeztetőket a Verdictum Fiók
biztonsága oldalán kapcsolhatja ki.", followed by the page's link); the greetings are those of the other e-mails. The
e-mail on the morning of a hearing (2026-11-16,
[FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)) takes three texts of
its own from `MORNING_TEXTS` in the same file: the subject (Hindi "आज की सुनवाइयाँ, {date}", Marathi "आजच्या सुनावण्या,
{date}", Hungarian "Mai tárgyalások, {date}"), the opening sentence (*today* instead of *tomorrow*) and the closing
line, which says it is sent on the morning of a hearing (the evening one's says the evening before); the rest it shares
with the evening e-mail. Its own Marathi texts address the reader with the formal आपण and आपल्याला; the texts it shares
with the evening e-mail (*Your calendar*, how to switch the reminders off) read as the evening e-mail's do (OB-27 in
[open-bugs.md](open-bugs.md)). The `.ics` files of *Download for my calendar app* and of the subscription link carry
their own labels from `backend/verdictum/services/hearing_calendar.py` (`TEXTS`: the calendar name, *Hearing: <title>*,
*Court hall*, *Purpose*, *Case number*, *CNR number*, *Judge*, *Open in Verdictum*). The Hindi and Marathi texts of both
are machine-written, **native review pending**; `backend/tests/test_hearing_reminders.py` checks that the Hindi e-mail
ends its sentences with the danda and the Marathi one has none.

The accessible description of a source chip of 2026-11-16 ([OB-22](open-bugs.md#ob-22-unnumbered-source-chips-are-named-with-the-shortened-file-name-and-chips-of-one-passage-look-alike))
has two keys made only of placeholders and punctuation: `common:source.chip_description` ("{{source}}. {{status}}:
{{quote}}") and `common:source.chip_description_no_quote` ("{{source}}. {{status}}."). The Hungarian and Marathi
values are the English ones; the Hindi values end their sentences with the danda ("{{source}}। {{status}}: {{quote}}",
"{{source}}। {{status}}।"). The words read out come from existing keys (`source.verified`, `source.not_verified`,
`source.deleted_badge`, `source.quoted`).

The same day the profile's e-mail hint stopped sending users to the administrator, who cannot change an address
([OB-26](open-bugs.md#ob-26-the-profile-says-the-administrator-changes-e-mail-addresses-but-no-one-can)):
`account:profile.email_hint` changed its value and `account:profile.email_hint_admin` is new (administrators see
it). English "Email addresses cannot be changed in Verdictum yet. Your firm administrator can ask the operator of
this installation to change yours." and "… The operator of this installation can change them."; Hungarian "Az
e-mail-címek egyelőre nem módosíthatók a Verdictumban. Az iroda adminisztrátora kérheti a telepítés üzemeltetőjétől
az Ön címének módosítását." and "… A telepítés üzemeltetője tudja módosítani őket."; Hindi "ईमेल पते अभी Verdictum
में नहीं बदले जा सकते। आपकी फ़र्म के प्रशासक इस इंस्टॉलेशन के संचालक से आपका पता बदलवा सकते हैं।" and "… इस
इंस्टॉलेशन के संचालक उन्हें बदल सकते हैं।"; Marathi "ईमेल पत्ते अद्याप Verdictum मध्ये बदलता येत नाहीत. आपल्या
फर्मचे प्रशासक या इंस्टॉलेशनच्या संचालकाकडून आपला पत्ता बदलून घेऊ शकतात." and "… या इंस्टॉलेशनचा संचालक ते बदलू
शकतो.". *Operator of this installation* follows `admin:batch_drafting.unavailable_disabled_by_deployment` (इस
इंस्टॉलेशन के संचालक, या इंस्टॉलेशनच्या संचालक, *a telepítés üzemeltetője*). The Hindi and Marathi texts are
machine-written, **native review pending**; the Hungarian ones were written with the English ones. Later the same day [FU-41](follow-ups.md#fu-41-let-an-administrator-change-a-users-e-mail-address)
let administrators change addresses and gave both keys their final values (below).

The Hindi and Marathi texts of the 8 keys of the Word export of analysis runs and of the questions and answers of
2026-11-16 (FU-34) are machine-written, **native review pending**; the Hungarian ones were written with the English
ones. *Export to Word* is the drafts' own `drafts:export_docx` in each language (Hindi "Word में निर्यात करें", Marathi
"Word मध्ये निर्यात करा", Hungarian "Exportálás Word-be"). They are `analysis:actions.export_docx`,
`analysis:actions.export_hint` ("Download this result with its sources as an editable Word document (.docx).", Hindi "इस
परिणाम को इसके स्रोतों सहित संपादन योग्य Word दस्तावेज़ (.docx) के रूप में डाउनलोड करें।", Marathi "हा निकाल त्याच्या
स्रोतांसह संपादनयोग्य Word दस्तऐवज (.docx) म्हणून डाउनलोड करा."), `qa:export_docx`, `qa:export_hint`, `qa:copy_answer`
("Copy the answer with its sources", Hindi "उत्तर को उसके स्रोतों सहित कॉपी करें", Marathi "उत्तर त्याच्या स्रोतांसह
कॉपी करा", Hungarian "A válasz másolása a forrásaival"), the audit labels `admin:audit.actions.analysis_exported` and
`qa_exported` ("Analysis exported (DOCX)", Hindi "विश्लेषण निर्यात किया गया (DOCX)", Marathi "विश्लेषण निर्यात केले
(DOCX)"; "Questions and answers exported (DOCX)", Hindi "प्रश्न और उत्तर निर्यात किए गए (DOCX)", Marathi "प्रश्नोत्तरे
निर्यात केली (DOCX)", built like `draft_exported`) and `errors:analysis_not_succeeded` ("Only a successfully completed
analysis can be exported.", Hindi "केवल सफलतापूर्वक पूरा हुआ विश्लेषण ही निर्यात किया जा सकता है।", Marathi "केवळ
यशस्वीपणे पूर्ण झालेले विश्लेषणच निर्यात करता येते."). Hindi sentences end with the danda and Marathi ones with the full
stop.

The Hindi and Marathi texts of `cases:members.last_owner_hint` (2026-11-16, FU-42: the hint under the role of a case's
only owner and on their disabled *Remove*, English "Make another member owner first.") are machine-written, **native
review pending**: Hindi "पहले किसी अन्य सदस्य को स्वामी बनाएँ।", Marathi "आधी दुसऱ्या सदस्याला मालक करा.", with the
*owner* of `common:case_roles.owner` (स्वामी, मालक); the Hungarian one, "Előbb tegyen tulajdonossá egy másik tagot.",
was written with the English one.

**Texts outside the interface bundles: the batch-draft e-mail.** The e-mail to the lawyer whose batch draft is ready
or could not be finished (2026-11-03, FU-8) is written in the lawyer's interface language from
`backend/verdictum/services/draft_emails.py` (`TEXTS`, one `DraftEmailTexts` per language): the titles (Hindi
"आपका मसौदा तैयार है" / "आपका मसौदा पूरा नहीं हो सका", Marathi "आपला मसुदा तयार आहे" / "आपला मसुदा पूर्ण होऊ शकला नाही",
Hungarian "Elkészült a tervezete" / "A tervezetét nem sikerült elkészíteni"), the main sentences, the labels *Firm*
and *Open the draft*, a confidentiality note (the e-mail names no case and no document) and the closing line. The
Hindi and Marathi texts are machine-written, **native review pending**; the greetings are those of the budget alert
e-mail below. `backend/tests/test_draft_emails.py` checks that every Hindi text ends with the danda and has no
full stop between sentences, and that no Marathi text has a danda.

**Texts outside the interface bundles: the AI budget alert e-mail.** The e-mail that the worker sends to a firm's
administrators when the firm first reaches 90% and 100% of its monthly AI budget in a month is written in the
administrator's interface language, but its texts live in the backend, not in these bundles:
`backend/verdictum/services/budget_alerts.py` (`TEXTS`, one `AlertTexts` per language). Its titles and its two main
sentences are the administrators' budget notice (`admin:usage.budget.notice.*`, see above), so the page and the
e-mail say the same; keep them in step when either changes. The other parts were written on 2026-11-02: the
greeting (Hindi "नमस्ते {name},", Marathi "नमस्कार {name},", Hungarian "Tisztelt {name}!"), the labels *Firm*,
*Month*, *Usage and costs* and *Change budget* (Hindi "फ़र्म", "महीना", "उपयोग और लागत", "बजट बदलें"; Marathi "फर्म",
"महिना", "वापर आणि खर्च", "अंदाजपत्रक बदला", the last two as in `common:nav.admin_usage` and
`admin:usage.budget.manage`), the rupee note (the text of `admin:money.rate_hint`) and the closing line, Hindi
"आपको यह ई-मेल इसलिए मिला है क्योंकि आप Verdictum में इस फ़र्म के प्रशासक हैं। यह महीने में अधिकतम दो बार भेजा जाता है: जब बजट का 90%
उपयोग हो जाता है और जब बजट समाप्त हो जाता है।", Marathi "आपण Verdictum मध्ये या फर्मचे प्रशासक असल्यामुळे आपल्याला हा ई-मेल
मिळाला आहे. तो महिन्यातून जास्तीत जास्त दोनदा पाठवला जातो: अंदाजपत्रकाचा 90% वापर झाल्यावर आणि अंदाजपत्रक संपल्यावर." The
Hindi and Marathi e-mail texts are machine-written, **native review pending**; Hindi sentences end with the danda
and Marathi ones with the full stop, as in the interface (a test checks that the Marathi e-mail has no danda). The
Hungarian e-mail uses *MI*, never *AI*, like the Hungarian interface. The frontend parity and terminology tests do
not see these backend texts; `backend/tests/test_budget_alerts.py` checks the subject, the main sentence and the
money format of each language.

**Texts outside the interface bundles: the Hindi questions of journey 49.** The browser journey on a Hindi case
(2026-11-12, [FU-32](follow-ups.md#fu-32-ai-output-on-a-hindi-case)) holds two Hindi questions of its own in
`frontend/e2e/functional/india.spec.ts`: "माल किस हालत में प्राप्त हुआ?" (in what condition were the goods received?),
which the Hindi receipt of `samples/in/` answers, and "मानसून के मौसम का पूर्वानुमान क्या है?" (what is the weather
forecast for the monsoon?), which no document answers. They are test input that no user sees, machine-written,
**native review pending**. The journey compares the answers with the demo provider's Hindi texts (`ANSWER_TEXTS["hi"]`
of `backend/verdictum/ai/demo/qa.py`, unchanged), whose closing line and "no answer" end with the danda.

**Texts outside the interface bundles: the demo provider's simulated AI vision.** Since 2026-11-12
([FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) the demo provider answers a vision OCR call
with a fixed page text per content language, `texts` of `backend/verdictum/ai/demo/vision_texts.json`. Each says, in
its language, that it is a simulated AI transcription written by the offline demo provider instead of a reading of
the scanned page, that the page's real text is not shown, and that the demo reading is free; its first line is marked
`[DEMO]` (English), `[DEMÓ]` (Hungarian) or `[डेमो]` (Hindi, Marathi). The English and Hungarian texts were written
for it (the Hungarian one uses *MI*, as the interface does); the Hindi one (sentences ending with the danda) and the
Marathi one (sentences ending with the full stop) are machine-written, **native review pending**, and avoid nukta
letters so that their stored form is exactly the file's. They are shown as page text in the document viewer of a
demo stack with `VERDICTUM_OCR_VISION_FALLBACK=true`, never in the interface bundles; `backend/tests/test_ai_demo.py`
checks their marker, their sentence ends and that ingestion stores them unchanged, and
`backend/tests/test_ingestion_pipeline.py` that each is detected as its own language (no `language_mismatch`).

**Texts outside the interface bundles: the Marathi lines of the OCR proof page `mr_inkspread`.** The fourth OCR proof
page (2026-12-11, [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)) prints 14
Marathi lines of its own, `MR_VA_LINES` of `samples/source/in/ocr_smoke_sources.py`, then the fictional-sample notice of
the other Marathi proof pages: a hearing summary of a fictional recovery case, a heading and 13 sentences full of व
(common words such as किंवा, पावती, नवीन, विभाग and सुनावणी) with a few real ब (जबाब, थकबाकी, बोजा, बँक) that must stay
ब. They are test input that no user sees, rendered into `samples/ocr-smoke/mr_inkspread.pdf` and written to its ground
truth; they are machine-written, **native review pending** (**verify** the wording and the legal terms, for example
न्यायाधिकरण, तहकूब and विलंब माफी); the sentences end with the full stop, never the danda. Changing a line changes the
page and its ground truth: the generator then writes phase-1 values for it, and its gates must be measured again in the
api image ([samples/ocr-smoke/README.md](../samples/ocr-smoke/README.md)). Browser journey 52 and the self-test look for
पावती, वाहनाची and सुनावणीचे (read with व) and जबाब, थकबाकी and बोजा (read with ब).

**Texts outside the interface bundles: the Word export of analysis runs and of questions and answers.** The headings and
labels of these exports (2026-11-16, FU-34) are written in the language of the result, from
`backend/verdictum/services/docx_export_results.py` (`RESULT_LABELS`, one `ResultLabels` per language). They are the
interface's own texts of the analysis and Q&A tabs and of `common:support.*` and `common:source.deleted_badge` in that
language, so the file reads like the screen; `backend/tests/test_docx_export_results.py` checks that they stay equal to
the bundles, and the Hindi and Marathi sentence ends. The only text of the export alone is the heading of an exchange,
*Question {n}*: Hindi and Marathi "प्रश्न {n}", Hungarian "{n}. kérdés", machine-written in Hindi and Marathi, **native
review pending**. Keep `RESULT_LABELS` in step when one of those interface texts changes.

The Hindi and Marathi texts of the 6 keys of the search across one's cases of 2026-11-16
([FU-35](follow-ups.md#fu-35-search-the-documents-of-all-ones-cases-at-once)) are machine-written, **native review
pending**; the Hungarian ones were written with the English ones. The card's search field, button, messages and
hit links reuse the `documents:search.*` texts of the case search. *Case* is मामला in Hindi and प्रकरण in Marathi,
*document* दस्तावेज़ and दस्तऐवज, as in the glossary. They are `cases:document_search.title` ("Search the documents of
your cases"): Hindi "अपने मामलों के दस्तावेज़ों में खोजें", Marathi "आपल्या प्रकरणांच्या दस्तऐवजांमध्ये शोधा", Hungarian
"Keresés az ügyei dokumentumaiban"; the sentences `description` and `admin_hint` (the administrators' note that
cases they are not a member of are not searched), which end with the danda in Hindi and the full stop in Marathi;
`results` ("Results: {{count}} · Cases: {{cases}}"): Hindi "परिणाम: {{count}} · मामले: {{cases}}", Marathi "परिणाम:
{{count}} · प्रकरणे: {{cases}}"; and the list names `results_label` ("Search results by case": Hindi "मामलेवार खोज
परिणाम", Marathi "प्रकरणनिहाय शोध परिणाम") and `case_hits` ("Results in {{title}}": Hindi "{{title}} में परिणाम", Marathi
"{{title}} मधील परिणाम"), labels without a sentence end.

The Hindi and Marathi texts of possible duplicates left out of AI work (2026-11-16,
[FU-36](follow-ups.md#fu-36-leave-possible-duplicates-out-of-the-ai-context)) are machine-written, **native review
pending**; the Hungarian ones were written with the English ones and use *MI*. The new key
`common:ai_context.duplicates_left_out` ("Documents left out as possible duplicates: {{count}} (copies of a document
that is still in the case).", under an analysis's context line, an answer and in the draft editor): Hindi "संभावित
डुप्लिकेट के रूप में छोड़े गए दस्तावेज़: {{count}} (मामले में अभी मौजूद किसी दस्तावेज़ की प्रतियाँ)।", Marathi "संभाव्य
दुहेरी प्रती म्हणून वगळलेले दस्तऐवज: {{count}} (प्रकरणात अजूनही असलेल्या दस्तऐवजाच्या प्रती).", Hungarian "Lehetséges
másolatként kihagyott dokumentumok: {{count}} (az ügyben még meglévő dokumentum másolatai)." *Possible duplicate*
stays संभावित डुप्लिकेट and संभाव्य दुहेरी प्रत, as in `documents:warnings.duplicate_document`. The existing
`documents:warning_hints.duplicate_document` got a second sentence in all four languages: English "While that
document is in the case, AI work leaves this copy out.", Hindi "जब तक वह दस्तावेज़ मामले में है, AI कार्य इस प्रति को
छोड़ देता है।", Marathi "तो दस्तऐवज प्रकरणात असेपर्यंत AI कार्य ही प्रत वगळते.", Hungarian "Amíg az a dokumentum az
ügyben van, az MI-funkciók ezt a másolatot kihagyják."

The Hindi and Marathi texts of the case list's filters of 2026-11-16
([FU-39](follow-ups.md#fu-39-sort-the-cases-list-and-filter-it-by-case-type-and-stage)) are machine-written, **native
review pending**; the Hungarian ones were written with the English ones. They are labels without a sentence end and
use the field names of `cases:fields.case_type` and `cases:fields.procedural_stage`: `cases:list.case_type_filter`
("Filter by case type"): Hindi "मामले के प्रकार के अनुसार फ़िल्टर करें", Marathi "प्रकरणाच्या प्रकारानुसार फिल्टर करा",
Hungarian "Ügytípus szerinti szűrés"; `case_type_all` ("All case types"): Hindi "सभी मामला प्रकार", Marathi "सर्व प्रकरण
प्रकार", Hungarian "Minden ügytípus"; `stage_filter` ("Filter by procedural stage"): Hindi "प्रक्रियात्मक चरण के अनुसार
फ़िल्टर करें", Marathi "प्रक्रियात्मक टप्प्यानुसार फिल्टर करा", Hungarian "Eljárási szakasz szerinti szűrés"; `stage_all`
("All procedural stages"): Hindi "सभी प्रक्रियात्मक चरण", Marathi "सर्व प्रक्रियात्मक टप्पे", Hungarian "Minden eljárási
szakasz". The sortable column headers reuse the `cases:fields.*` and `cases:hearings.next` texts.

The Hindi and Marathi texts of the viewer's *Flow text* of 2026-11-16
([FU-43](follow-ups.md#fu-43-readable-line-breaks-of-pdf-text-in-the-document-viewer)) are machine-written, **native
review pending**; the Hungarian ones were written with the English ones. `documents:viewer.flow_text` ("Flow text",
the switch's label): Hindi "निरंतर पाठ", Marathi "सलग मजकूर", Hungarian "Folyó szöveg"; `documents:viewer.flow_text_hint`
(its tooltip, two sentences: "Joins the line breaks of the PDF's layout into running text, for reading. Paragraphs and
numbered points stay apart; the stored text and the sources do not change."): Hindi "पढ़ने के लिए PDF के लेआउट की
पंक्ति-विरामों को जोड़कर निरंतर पाठ बनाता है। अनुच्छेद और क्रमांकित बिंदु अलग रहते हैं; संग्रहीत पाठ और स्रोत नहीं बदलते।",
Marathi "वाचण्यासाठी PDF च्या मांडणीतील ओळ-खंड जोडून सलग मजकूर दाखवते. परिच्छेद आणि क्रमांकित मुद्दे वेगळे राहतात; जतन
केलेला मजकूर आणि स्रोत बदलत नाहीत.", Hungarian "Olvasáshoz folyó szöveggé fűzi a PDF tördelésének sortöréseit. A bekezdések
és a számozott pontok külön maradnak; a tárolt szöveg és a források nem változnak." Hindi sentences end with the danda
and Marathi ones with the full stop.

The Hindi and Marathi texts of the advocate's details for court papers of 2026-12-11 (the card on *Account security*,
India profile; the 16 `account:advocate_profile.*` keys) are machine-written, **native review pending**; the Hungarian
ones were written by an agent with the English ones and need a check too. The three examples (`name_placeholder`,
`designation_placeholder`, `enrolment_no_placeholder`) stay in English in every language, as court papers of the India
profile are printed in English, and are in `LATIN_ALLOWED_KEYS` of the parity test. `title` ("Your details for court
papers"): Hindi "न्यायालयीन दस्तावेज़ों के लिए आपका विवरण", Marathi "न्यायालयीन कागदपत्रांसाठी आपला तपशील", Hungarian
"Adatai a bírósági iratokhoz"; `intro` ("The court-paper templates (Vakil Patra, praecipe, service affidavit, docket …)
print these details of the advocate who generates the draft."): Hindi "न्यायालयीन दस्तावेज़ों के टेम्पलेट (वकालतनामा,
प्रेसिपी, तामील शपथपत्र, डॉकेट …) मसौदा बनाने वाले अधिवक्ता का यह विवरण छापते हैं।", Marathi "न्यायालयीन कागदपत्रांचे
नमुने (वकीलपत्र, प्रेसिपी, बजावणी प्रतिज्ञापत्र, डॉकेट …) मसुदा तयार करणाऱ्या वकिलांचा हा तपशील छापतात.", Hungarian "A
bírósági iratsablonok (meghatalmazás, sürgetés, kézbesítési nyilatkozat, iratborító …) a tervezetet készítő ügyvéd itt
megadott adatait nyomtatják."; `loading` ("Loading your details"): Hindi "आपका विवरण लोड हो रहा है", Marathi "आपला तपशील
लोड होत आहे", Hungarian "Adatok betöltése"; `name` ("Name as printed"): Hindi "छपने वाला नाम", Marathi "छापायचे नाव",
Hungarian "Név a nyomtatványon"; `name_placeholder` ("ADV. A. B. SURNAME"): Hindi "ADV. A. B. SURNAME", Marathi "ADV. A.
B. SURNAME", Hungarian "ADV. A. B. SURNAME"; `designation` ("Designation"): Hindi "पदनाम", Marathi "पदनाम", Hungarian
"Megnevezés"; `designation_placeholder` ("Advocate, High Court"): Hindi "Advocate, High Court", Marathi "Advocate, High
Court", Hungarian "Advocate, High Court"; `enrolment_no` ("Bar Council enrolment number"): Hindi "बार काउंसिल नामांकन
संख्या", Marathi "बार कौन्सिल नोंदणी क्रमांक", Hungarian "Ügyvédi kamarai nyilvántartási szám";
`enrolment_no_placeholder` ("MAH/1234/2020"): Hindi "MAH/1234/2020", Marathi "MAH/1234/2020", Hungarian "MAH/1234/2020";
`phone` ("Mobile number(s)"): Hindi "मोबाइल नंबर", Marathi "मोबाइल क्रमांक", Hungarian "Mobilszám(ok)"; `email` ("E-mail
for court papers"): Hindi "न्यायालयीन दस्तावेज़ों के लिए ई-मेल", Marathi "न्यायालयीन कागदपत्रांसाठी ई-मेल", Hungarian
"E-mail-cím a bírósági iratokhoz"; `office_address` ("Office address"): Hindi "कार्यालय का पता", Marathi "कार्यालयाचा
पत्ता", Hungarian "Irodacím"; `hint` ("A field you leave empty is marked as missing information in new drafts. Changes
apply to drafts generated after saving."): Hindi "खाली छोड़ा गया फ़ील्ड नए मसौदों में अनुपलब्ध जानकारी के रूप में
चिह्नित होता है। बदलाव सहेजने के बाद बने मसौदों पर लागू होते हैं।", Marathi "रिकामे ठेवलेले क्षेत्र नवीन मसुद्यांमध्ये
अनुपलब्ध माहिती म्हणून दाखवले जाते. बदल जतन केल्यानंतर तयार होणाऱ्या मसुद्यांना लागू होतात.", Hungarian "Az üresen
hagyott mező az új tervezetekben hiányzó adatként jelenik meg. A változás a mentés után készülő tervezetekre
vonatkozik."; `too_long` ("This is too long."): Hindi "यह बहुत लंबा है।", Marathi "हे खूप मोठे आहे.", Hungarian "Túl
hosszú."; `save` ("Save details"): Hindi "विवरण सहेजें", Marathi "तपशील जतन करा", Hungarian "Adatok mentése"; `saved`
("Your details for court papers were saved."): Hindi "न्यायालयीन दस्तावेज़ों के लिए आपका विवरण सहेजा गया।", Marathi
"न्यायालयीन कागदपत्रांसाठी आपला तपशील जतन झाला.", Hungarian "A bírósági iratokhoz használt adatai elmentve.". Hindi
sentences end with the danda and Marathi ones with the full stop.

The Hindi and Marathi help-card labels of the twelve placeholders added on 2026-12-11 (the case's court details and the
drafting advocate's own details, `templates:placeholders.*`) are machine-written, **native review pending**, as are the
Hungarian ones (written by an agent). `case_court_name` ("Name of the court (court details of the case)"): Hindi
"न्यायालय का नाम (मामले का न्यायालय विवरण)", Marathi "न्यायालयाचे नाव (प्रकरणाचा न्यायालय तपशील)", Hungarian "A bíróság
neve (az ügy bírósági adatai)"; `case_court_case_number` ("Court case number"): Hindi "न्यायालय वाद संख्या", Marathi
"न्यायालयीन प्रकरण क्रमांक", Hungarian "Bírósági ügyszám"; `case_cnr_number` ("CNR number"): Hindi "सीएनआर संख्या",
Marathi "सीएनआर क्रमांक", Hungarian "CNR-szám"; `case_judge_name` ("Name of the judge"): Hindi "न्यायाधीश का नाम",
Marathi "न्यायाधीशांचे नाव", Hungarian "A bíró neve"; `case_filing_date` ("Filing date, in the template's language"):
Hindi "दाखिल करने की तिथि, टेम्पलेट की भाषा में", Marathi "दाखल केल्याचा दिनांक, नमुन्याच्या भाषेत", Hungarian "A
benyújtás napja, a sablon nyelvén"; `case_opposing_advocate` ("Opposing advocate"): Hindi "विरोधी पक्ष के अधिवक्ता",
Marathi "विरुद्ध पक्षाचे वकील", Hungarian "Az ellenérdekű fél jogi képviselője"; `advocate_name` ("Advocate's name
(advocate profile)"): Hindi "अधिवक्ता का नाम (अधिवक्ता प्रोफ़ाइल)", Marathi "वकिलांचे नाव (वकील प्रोफाइल)", Hungarian
"Az ügyvéd neve (ügyvédi profil)"; `advocate_designation` ("Advocate's designation (advocate profile)"): Hindi "अधिवक्ता
का पदनाम (अधिवक्ता प्रोफ़ाइल)", Marathi "वकिलांचे पदनाम (वकील प्रोफाइल)", Hungarian "Az ügyvéd titulusa (ügyvédi
profil)"; `advocate_enrolment_no` ("Advocate's enrolment number (advocate profile)"): Hindi "अधिवक्ता की नामांकन संख्या
(अधिवक्ता प्रोफ़ाइल)", Marathi "वकिलांचा सनद क्रमांक (वकील प्रोफाइल)", Hungarian "Az ügyvéd kamarai nyilvántartási száma
(ügyvédi profil)"; `advocate_phone` ("Advocate's phone number (advocate profile)"): Hindi "अधिवक्ता का फ़ोन नंबर
(अधिवक्ता प्रोफ़ाइल)", Marathi "वकिलांचा फोन क्रमांक (वकील प्रोफाइल)", Hungarian "Az ügyvéd telefonszáma (ügyvédi
profil)"; `advocate_email` ("Advocate's e-mail address (advocate profile)"): Hindi "अधिवक्ता का ई-मेल पता (अधिवक्ता
प्रोफ़ाइल)", Marathi "वकिलांचा ई-मेल पत्ता (वकील प्रोफाइल)", Hungarian "Az ügyvéd e-mail-címe (ügyvédi profil)";
`advocate_office_address` ("Advocate's office address (advocate profile)"): Hindi "अधिवक्ता के कार्यालय का पता (अधिवक्ता
प्रोफ़ाइल)", Marathi "वकिलांच्या कार्यालयाचा पत्ता (वकील प्रोफाइल)", Hungarian "Az ügyvédi iroda címe (ügyvédi profil)".

The missing-data labels of those twelve placeholders (`MISSING_VALUE_LABELS` in
`backend/verdictum/services/templates.py`, printed in a draft as `[[MISSING: …]]`, or `[[HIÁNYZÓ: …]]` in a Hungarian
template, when the value is empty) are not interface texts but are machine-written in the same way, **native review
pending**: `case.court_name` ("name of the court"): Hindi "न्यायालय का नाम", Marathi "न्यायालयाचे नाव", Hungarian "a
bíróság neve"; `case.court_case_number` ("court case number"): Hindi "न्यायालय वाद संख्या", Marathi "न्यायालयीन प्रकरण
क्रमांक", Hungarian "bírósági ügyszám"; `case.cnr_number` ("CNR number"): Hindi "सीएनआर संख्या", Marathi "सीएनआर
क्रमांक", Hungarian "CNR-szám"; `case.judge_name` ("name of the judge"): Hindi "न्यायाधीश का नाम", Marathi
"न्यायाधीशांचे नाव", Hungarian "a bíró neve"; `case.filing_date` ("filing date"): Hindi "दाखिल करने की तिथि", Marathi
"दाखल केल्याचा दिनांक", Hungarian "a benyújtás napja"; `case.opposing_advocate` ("opposing advocate's name"): Hindi
"विरोधी पक्ष के अधिवक्ता का नाम", Marathi "विरुद्ध पक्षाच्या वकिलांचे नाव", Hungarian "az ellenérdekű fél jogi
képviselőjének neve"; `advocate.name` ("advocate's name"): Hindi "अधिवक्ता का नाम", Marathi "वकिलांचे नाव", Hungarian
"az ügyvéd neve"; `advocate.designation` ("advocate's designation"): Hindi "अधिवक्ता का पदनाम", Marathi "वकिलांचे
पदनाम", Hungarian "az ügyvéd titulusa"; `advocate.enrolment_no` ("advocate's enrolment number"): Hindi "अधिवक्ता की
नामांकन संख्या", Marathi "वकिलांचा सनद क्रमांक", Hungarian "az ügyvéd kamarai nyilvántartási száma"; `advocate.phone`
("advocate's phone number"): Hindi "अधिवक्ता का फ़ोन नंबर", Marathi "वकिलांचा फोन क्रमांक", Hungarian "az ügyvéd
telefonszáma"; `advocate.email` ("advocate's e-mail address"): Hindi "अधिवक्ता का ई-मेल पता", Marathi "वकिलांचा ई-मेल
पत्ता", Hungarian "az ügyvéd e-mail-címe"; `advocate.office_address` ("advocate's office address"): Hindi "अधिवक्ता के
कार्यालय का पता", Marathi "वकिलांच्या कार्यालयाचा पत्ता", Hungarian "az ügyvédi iroda címe". The thirteen India
categories of the same day are in section 4.2.

The audit labels of a draft export by format and copy of 2026-12-11 (OB-32: `admin:audit.actions.draft_exported_pdf`,
`draft_exported_filing_docx` and `draft_exported_filing_pdf`, built like `draft_exported`, which keeps its text) are
machine-written, **native review pending**; the Hungarian ones were written by an agent and need a check too:
"Draft exported (PDF)": Hindi "मसौदा निर्यात किया गया (PDF)", Marathi "मसुदा निर्यात केला (PDF)", Hungarian "Tervezet
exportálva (PDF)"; "Filing copy exported (DOCX)": Hindi "दाखिल प्रति निर्यात की गई (DOCX)", Marathi "दाखल प्रत निर्यात
केली (DOCX)", Hungarian "Benyújtási példány exportálva (DOCX)"; "Filing copy exported (PDF)": Hindi "दाखिल प्रति निर्यात
की गई (PDF)", Marathi "दाखल प्रत निर्यात केली (PDF)", Hungarian "Benyújtási példány exportálva (PDF)".

The Hindi and Marathi texts of the export menu of the draft editor of 2026-12-11 (India profile: the review copy and the
filing copy, each as Word and PDF, and the check before the filing copy is downloaded; the 12 `drafts:export_menu.*`
keys and the error codes `pdf_unavailable` and `pdf_failed`) are machine-written, **native review pending**; the
Hungarian ones were written by an agent and need a check too. *Filing copy* is दाखिल प्रति in Hindi and दाखल प्रत in
Marathi; *Word* and *PDF* stay in Latin letters. `drafts:export_menu.button` ("Export"): Hindi "निर्यात करें", Marathi
"निर्यात करा", Hungarian "Exportálás"; `drafts:export_menu.intro` ("The review copy has the AI notice, review comments
and sources; the filing copy is the clean copy for the court."): Hindi "समीक्षा प्रति में AI सूचना, समीक्षा टिप्पणियाँ
और स्रोत होते हैं; दाखिल प्रति न्यायालय के लिए साफ़ प्रति है।", Marathi "पुनरावलोकन प्रतीत AI सूचना, पुनरावलोकन
टिप्पण्या आणि स्रोत असतात; दाखल प्रत ही न्यायालयासाठी स्वच्छ प्रत आहे.", Hungarian "A felülvizsgálati példány
tartalmazza az MI-figyelmeztetést, a felülvizsgálati megjegyzéseket és a forrásokat; a benyújtási példány a bíróságnak
szánt tiszta példány."; `drafts:export_menu.review_docx` ("Review copy (Word)"): Hindi "समीक्षा प्रति (Word)", Marathi
"पुनरावलोकन प्रत (Word)", Hungarian "Felülvizsgálati példány (Word)"; `drafts:export_menu.review_pdf` ("Review copy
(PDF)"): Hindi "समीक्षा प्रति (PDF)", Marathi "पुनरावलोकन प्रत (PDF)", Hungarian "Felülvizsgálati példány (PDF)";
`drafts:export_menu.filing_docx` ("Filing copy (Word)"): Hindi "दाखिल प्रति (Word)", Marathi "दाखल प्रत (Word)",
Hungarian "Benyújtási példány (Word)"; `drafts:export_menu.filing_pdf` ("Filing copy (PDF)"): Hindi "दाखिल प्रति (PDF)",
Marathi "दाखल प्रत (PDF)", Hungarian "Benyújtási példány (PDF)"; `drafts:export_menu.pdf_unavailable` ("PDF export is
not available on this server (LibreOffice is not installed)."): Hindi "इस सर्वर पर PDF निर्यात उपलब्ध नहीं है
(LibreOffice स्थापित नहीं है)।", Marathi "या सर्व्हरवर PDF निर्यात उपलब्ध नाही (LibreOffice स्थापित नाही).", Hungarian
"A PDF-exportálás ezen a szerveren nem érhető el (nincs telepítve LibreOffice)."; `drafts:export_menu.check_title`
("Before you download the filing copy"): Hindi "दाखिल प्रति डाउनलोड करने से पहले", Marathi "दाखल प्रत डाउनलोड
करण्यापूर्वी", Hungarian "A benyújtási példány letöltése előtt"; `drafts:export_menu.check_intro` ("This version still
has open points. The filing copy prints missing information in red and has no review comments."): Hindi "इस संस्करण में
अभी कुछ बिंदु बाकी हैं। दाखिल प्रति में अनुपलब्ध जानकारी लाल रंग में छपती है और उसमें समीक्षा टिप्पणियाँ नहीं होतीं।",
Marathi "या आवृत्तीत अजून काही मुद्दे बाकी आहेत. दाखल प्रतीत अनुपलब्ध माहिती लाल रंगात छापली जाते आणि त्यात पुनरावलोकन
टिप्पण्या नसतात.", Hungarian "Ebben a verzióban még vannak nyitott pontok. A benyújtási példány a hiányzó adatokat
pirossal jelöli, és nem tartalmaz felülvizsgálati megjegyzéseket."; `drafts:export_menu.check_missing` ("Missing
information"): Hindi "अनुपलब्ध जानकारी", Marathi "अनुपलब्ध माहिती", Hungarian "Hiányzó adatok";
`drafts:export_menu.check_paragraphs` ("Paragraphs to review"): Hindi "समीक्षा के लिए अनुच्छेद", Marathi "तपासायचे
परिच्छेद", Hungarian "Ellenőrizendő bekezdések"; `drafts:export_menu.download_anyway` ("Download anyway"): Hindi "फिर भी
डाउनलोड करें", Marathi "तरीही डाउनलोड करा", Hungarian "Letöltés mégis"; `errors:pdf_unavailable` ("PDF export is not
available on this server. Export the Word document instead."): Hindi "इस सर्वर पर PDF निर्यात उपलब्ध नहीं है। कृपया Word
दस्तावेज़ के रूप में निर्यात करें।", Marathi "या सर्व्हरवर PDF निर्यात उपलब्ध नाही. कृपया Word दस्तऐवज म्हणून निर्यात
करा.", Hungarian "A PDF-exportálás ezen a szerveren nem érhető el. Exportálja inkább Word-dokumentumként.";
`errors:pdf_failed` ("The PDF could not be created. Try again or export the Word document."): Hindi "PDF नहीं बन सका।
पुनः प्रयास करें या Word दस्तावेज़ के रूप में निर्यात करें।", Marathi "PDF तयार होऊ शकली नाही. पुन्हा प्रयत्न करा किंवा
Word दस्तऐवज म्हणून निर्यात करा.", Hungarian "A PDF nem készült el. Próbálja újra, vagy exportálja
Word-dokumentumként.".

## 2. Where the texts live and how they load

- Files: `frontend/src/i18n/locales/<language>/<namespace>.json`, eleven namespaces per language
  (`frontend/src/i18n/index.ts`, `NAMESPACES`).
- The dropdown entries are defined in `frontend/src/i18n/languages.ts` (`LANGUAGE_CHOICES`). `review: 'machine'`
  shows the *MT* badge with the tooltip `common:languages_review_hint`. The language picker of the profile card
  (Account security) takes the same entries and writes *हिन्दी (Hindi) · MT* and *मराठी (Marathi) · MT*, with the
  same hint under the field while one of them is selected.
- English and Hungarian are imported statically, so they never flash untranslated keys.
- Hindi and Marathi are loaded on first use with `import.meta.glob('./locales/{hi,mr}/*.json')`, one chunk per
  namespace. `ensureLanguageLoaded(language)` registers all eleven namespaces before the language is switched. Every
  switch goes through it: the dropdown, the profile, the account language after sign-in, and a language remembered
  on the device. Until a bundle has loaded, i18next shows the English text.
- The review status is kept in this document, not in the JSON files: the parity test rejects extra keys and files.
- Plurals: the bundles use no `_one` / `_other` keys today. If plural keys are added, Hindi and Marathi use the CLDR
  categories `one` and `other`, and Hindi `one` includes 0.

## 3. Translation rules

These apply to every new or changed string.

- Translate from the English text (`locales/en`), never from another translation.
- Keep the key set identical to English. Keep every `{{placeholder}}` exactly as in English (names unchanged, none
  added or dropped). Word order around a placeholder may change.
- Register:
  - Hindi uses the formal *आप* and polite imperatives (*करें*, *चुनें*), never *तुम* or *तू*.
  - Marathi uses the formal *आपण* and polite forms (*आपला*, *आपल्या*, *आपल्याला*), never *तुम्ही* or *तू*: in the
    bundles and, since OB-27 (2026-11-16, the product owner's decision), in the e-mails the backend writes
    (checked by `frontend/src/i18n/__tests__/terminology.test.ts` and `backend/tests/test_email_register.py`).
  - Hungarian uses the formal *Ön* register of the existing bundle.
- Artificial intelligence:
  - Hindi and Marathi keep **"AI"** in Latin letters (not *एआई*, *एआय* or a spelled-out term).
  - Hungarian writes **"MI"**, never "AI" (as in the Hungarian text of the EU AI Act).
- Brand and product names stay untranslated: Verdictum, Claude, Word, Microsoft Authenticator, Google Authenticator,
  1Password.
- Codes and abbreviations stay as they are: OCR, PDF, DOCX, CSV, JSON, UTC, USD, HUF, INR, the version tag `v3`, the
  badge *MT*.
- Digits are Latin (0-9), also in Hindi and Marathi, so that page numbers, counts and amounts look the same
  everywhere (section 7).
- Sentence ends: Hindi ends a sentence with the danda *।*; Marathi ends it with the full stop *.*, as English does,
  never with the danda (product owner, 2026-10-21). The same rule holds for the backend texts, the sample documents
  and the India prompts.
- No Hungarian interface text outside the Hungarian bundle (product owner, 2026-10-21). English is the default
  language, and Hindi and Marathi are translations of the English text, so `en`, `hi` and `mr` contain no Hungarian
  example names, dates or abbreviations. Content stays in its own language: documents, AI output, Hungarian drafts
  and their markers do not come from the bundles.
- Markers are copied verbatim. The hints that mention the missing-data marker name both forms, as the drafting
  engine writes them in the draft's language: `[[MISSING: …]]` (English, Hindi and Marathi drafts) and
  `[[HIÁNYZÓ: …]]` in Hungarian drafts, for example "a missing-data marker ([[MISSING: …]]; [[HIÁNYZÓ: …]] in
  Hungarian drafts)". Apart from the language's own name *Magyar* in the language menu (next rule),
  `[[HIÁNYZÓ: …]]` is the only Hungarian token allowed in `en`, `hi` and `mr`, and only next to `[[MISSING: …]]`
  (section 6).
- Language names in the dropdown (`common:languages.*`) are each written in their own language and are the same in
  every bundle. Language names used as data labels (`common:content_languages.*`, `templates:languages.*`) are
  translated into the UI language.
- Examples inside placeholders (`*_placeholder*`) may keep their proper names, reference numbers and e-mail
  addresses. In `en`, `hi` and `mr` the names are fictional English names (*Example Builders Ltd v. Sample
  Developments plc*), written in Devanagari in Hindi and Marathi; only the Hungarian bundle uses Hungarian names
  (*Építő-Mester Kft.*). Date examples use the British English order day, month, year of the English UI (`en-GB`,
  *17 October 2026*), in Hindi and Marathi with the month in Devanagari, never the Hungarian *2026. október 17.*

## 4. Fixed legal and product terms

Use these terms consistently. Every Hindi and Marathi legal term is marked **verify**: an Indian advocate and a
native speaker must confirm it before a release. The case-type, stage and objective labels come from the India
taxonomy (DESIGN 4.1); the backend stores them in the category labels, and the UI shows them from there.

### 4.1 Product terms

| English | Hindi | Marathi | Hungarian |
|---|---|---|---|
| case | मामला (pl. मामले) | प्रकरण (pl. प्रकरणे) | ügy |
| document | दस्तावेज़ | दस्तऐवज | dokumentum |
| draft | मसौदा (pl. मसौदे) | मसुदा (pl. मसुदे) | tervezet |
| template | टेम्पलेट | नमुना (pl. नमुने) | sablon |
| lawyer / advocate (role, reviewer) | अधिवक्ता | वकील | ügyvéd |
| client | मुवक्किल | अशील | ügyfél |
| opposing party | विरोधी पक्ष | विरुद्ध पक्ष | ellenérdekű fél |
| legal issues | विधिक मुद्दे | कायदेशीर मुद्दे | jogi kérdések |
| evidence | साक्ष्य | पुरावा (pl. पुरावे) | bizonyíték |
| source / cited quote | स्रोत / उद्धृत अंश | स्रोत / उद्धृत मजकूर | forrás / hivatkozott idézet |
| two-step verification | द्वि-चरणीय सत्यापन | द्वि-स्तरीय पडताळणी | kétlépcsős azonosítás |
| legal profile | विधिक प्रोफ़ाइल | कायदेशीर प्रोफाइल | jogi profil |
| starter template | प्रारंभिक टेम्पलेट | प्रारंभिक नमुना | kiinduló sablon |
| case roles: owner / editor / viewer | स्वामी / संपादक / दर्शक | मालक / संपादक / वाचक | – |
| page (stored label) | पृष्ठ | पृष्ठ | oldal |
| passage | – | उतारा | – |
| version | संस्करण (tag `v3`) | आवृत्ती (tag `v3`) | verzió |
| audit log | – | लेखापरीक्षण नोंदवही | napló |
| budget | – | अंदाजपत्रक | költségkeret |
| e.g. | उदा. | उदा. | pl. |

A dash means the term has no fixed entry for that language yet; use the word the bundle already uses. Marathi
inflects वकील in the oblique case as वकिलां- (for example वकिलांकडून).

### 4.2 Indian legal terms (DESIGN 4.1, all **verify**)

| English | Hindi | Marathi |
|---|---|---|
| Civil – recovery of money | दीवानी – धन वसूली | दिवाणी – रक्कम वसुली |
| Cheque dishonour (NI Act s.138) | चेक अनादरण (एनआई अधिनियम धारा 138) | धनादेश अनादर (एनआय कायदा कलम 138) |
| Commercial dispute | वाणिज्यिक विवाद | वाणिज्यिक वाद |
| Consumer dispute | उपभोक्ता विवाद | ग्राहक वाद |
| Criminal | आपराधिक | फौजदारी |
| Property and tenancy | संपत्ति एवं किरायेदारी | मालमत्ता व भाडेकरू |
| Family and matrimonial | पारिवारिक एवं वैवाहिक | कौटुंबिक व वैवाहिक |
| Labour and employment | श्रम एवं रोजगार | कामगार व रोजगार |
| Pre-litigation / legal notice | मुकदमा-पूर्व / कानूनी नोटिस | दावापूर्व / कायदेशीर नोटीस |
| Pre-institution mediation (CCA s.12A) | संस्थापन-पूर्व मध्यस्थता (धारा 12A) | दावापूर्व मध्यस्थी (कलम 12A) |
| Filing / institution | दाखिल करना | दाखल करणे |
| Pleadings | अभिवचन | अभिवचने |
| Evidence and trial | साक्ष्य एवं विचारण | पुरावा व सुनावणी |
| Arguments and judgment | बहस एवं निर्णय | युक्तिवाद व निकाल |
| Appeal / revision | अपील / पुनरीक्षण | अपील / फेरतपासणी |
| Execution | निष्पादन | अंमलबजावणी (दरखास्त) |
| Bail | जमानत | जामीन |
| Legal notice | कानूनी नोटिस | कायदेशीर नोटीस |
| Complaint under s.138 NI Act | धारा 138 एनआई अधिनियम के अंतर्गत परिवाद | एनआय कायदा कलम 138 अंतर्गत फिर्याद |
| Plaint | वादपत्र | दावा (वादपत्र) |
| Written statement | लिखित कथन | लेखी कैफियत |
| Bail application | जमानत आवेदन | जामीन अर्ज |
| Consumer complaint | उपभोक्ता शिकायत | ग्राहक तक्रार |
| Legal opinion | विधिक राय | कायदेशीर अभिप्राय |
| SARFAESI / DRT – securitisation | सरफेसी / डीआरटी – प्रतिभूतिकरण | सरफेसी / डीआरटी – प्रतिभूतीकरण |
| DRT – recovery of debts (RDB Act) | डीआरटी – ऋण वसूली (आरडीबी अधिनियम) | डीआरटी – कर्ज वसुली (आरडीबी कायदा) |
| Interim relief / stay | अंतरिम राहत / स्थगन | अंतरिम दिलासा / स्थगिती |
| Securitisation application (SARFAESI s.17) | प्रतिभूतिकरण आवेदन (सरफेसी धारा 17) | प्रतिभूतीकरण अर्ज (सरफेसी कलम 17) |
| Synopsis and list of dates | सारांश एवं तिथियों की सूची | सारांश व तारखांची यादी |
| Affidavit | शपथपत्र | प्रतिज्ञापत्र |
| Interim application | अंतरिम आवेदन | अंतरिम अर्ज |
| Praecipe (urgent listing) | प्रेसिपी (तत्काल सूचीकरण) | प्रेसिपी (तातडीची सुनावणी) |
| Vakalatnama / Vakil Patra | वकालतनामा | वकीलपत्र |
| Affidavit of service | तामील का शपथपत्र | बजावणीचे प्रतिज्ञापत्र |
| Undertaking | वचनपत्र | हमीपत्र |
| Memorandum of address | पते का ज्ञापन | पत्त्याचे ज्ञापन |
| Docket (back sheet) | डॉकेट (पिछला आवरण पृष्ठ) | डॉकेट (मागील आवरण पृष्ठ) |
| cheque | चेक | धनादेश |
| drawer (of a cheque) | चेक जारीकर्ता | धनादेश देणारी व्यक्ती |
| dishonour (of a cheque) | अनादरण | अनादर / धनादेश न वटणे |
| complaint (criminal) | परिवाद | फिर्याद |
| cause of action | – | वादकारण |
| set-off | – | वजावट |
| court | न्यायालय | न्यायालय |

## 5. Review procedure for a native speaker

1. Work namespace by namespace, starting with `common`, `auth` and `errors` (the strings every user sees).
2. Open the English file and the translation side by side
   (`frontend/src/i18n/locales/en/<namespace>.json` and `…/hi/<namespace>.json` or `…/mr/<namespace>.json`). Check:
   - meaning;
   - formal register;
   - the legal terms of section 4;
   - sentence ends: the danda in Hindi, the full stop in Marathi (section 3);
   - that every `{{placeholder}}` is still there;
   - that the text fits its place (buttons and badges are short).
3. Look at the text in the running app: pick the language in the header dropdown. Long words in buttons, table
   headers and badges are the usual problems.
4. Edit the JSON files only. Do not add or remove keys; ask a developer when a string needs a new key.
5. Run the checks: `cd frontend && npx vitest run src/i18n -t "\[hi\]"` (or `"\[mr\]"`). They must pass.
6. Update the namespace row in section 1 to "reviewed <date>, <reviewer initials>".
7. Send the corrections (below).
8. When every namespace of a language is reviewed, remove `review: 'machine'` from that language in
   `frontend/src/i18n/languages.ts` (the *MT* badge disappears), update the status note at the top of this document,
   and update the language row in section 1.

**Sending corrections.** Every correction reaches the repository as a pull request that a developer reviews and
merges. The reviewer picks the way that suits them:

- *With Git:* one branch per language (or per namespace) that changes only `frontend/src/i18n/locales/hi/*.json` or
  `…/mr/*.json` and the namespace rows of section 1, opened as a pull request. The frontend job of CI runs the
  checks of section 6 on it.
- *Without Git:* send the development team a list with four columns: namespace, key, current text and corrected
  text (a spreadsheet is fine; the key stands next to the text in the JSON file). A developer applies it in a pull
  request and asks back when a correction breaks a rule of section 3. A screenshot alone is not enough, because the
  same words can stand under several keys.
- *Legal terms* (section 4, the advocate's part): a changed term must change in the table of section 4, in every
  string that uses it, and in `frontend/src/i18n/__tests__/terminology.test.ts`, which pins the main terms. Send it
  to a developer, who makes the three changes in one pull request.
- *Category labels* (case types, procedural stages and objectives) are not in the bundles. A firm gets them from
  `backend/verdictum/legal_content/in_taxonomy.py` when the India defaults are installed, and a firm administrator
  can edit the firm's own labels under Administration → Settings, *Categories*. A correction of the defaults goes
  into `in_taxonomy.py` and section 4.2. Firms that already have the categories keep their labels until an
  administrator edits them, because installing the defaults never changes existing items.
- The starter templates (`backend/verdictum/legal_content/in_templates.py`, and since 2026-12-11 the English court
  papers for the Debts Recovery Tribunal in `in_drt_templates.py`) and the India prompts (the `_in` files in
  `backend/verdictum/ai/prompts/`) are not interface texts. The missing-data labels of the template placeholders
  (`MISSING_VALUE_LABELS` in `backend/verdictum/services/templates.py`) are not in the bundles either; they are
  recorded in section 1. They belong to the advocate's review of the legal
  content (DESIGN Q9) and are changed by a developer as well.

## 6. Checks that run in the test suite

- `frontend/src/i18n/__tests__/parity.test.ts`. Test names carry the language (`[en]`, `[hu]`, `[hi]`, `[mr]`), so
  `-t "\[hi\]"` runs the checks of one language:
  - exactly the four bundles `en`, `hu`, `hi`, `mr` exist (named *[mr] bundle present*);
  - every language has every namespace and exactly the English keys;
  - every value is a non-empty string with the English placeholders;
  - every error code the UI needs is translated;
  - every Hindi and Marathi string contains a Devanagari letter. The exceptions: the English text has no letters
    (for example `{{current}} / {{total}}`), or the key is listed in `LATIN_ALLOWED_KEYS` (brand and language
    names, codes such as OCR, UTC and currency codes, the version tag, e-mail and proper-name examples, and the
    file name of the downloaded recovery codes, `verdictum-recovery-codes.txt`).
- `frontend/src/i18n/__tests__/terminology.test.ts`:
  - Hungarian writes "MI", never "AI";
  - Hindi and Marathi keep "AI" and the brand names Verdictum and Claude;
  - Hindi and Marathi use the formal register (आप, आपण) and the legal terms of section 4 (`[hi] legal terms`,
    `[mr] legal terms`);
  - Marathi strings contain no danda (*।*, *॥*) and end sentences with the full stop; Hindi strings keep the danda
    (`Devanagari sentence ends`).
- `frontend/src/i18n/__tests__/englishDefault.test.ts`:
  - `en`, `hi` and `mr` contain no Hungarian letters (*á é í ó ö ő ú ü ű*) except in the token `[[HIÁNYZÓ: …]]`, which
    appears only next to `[[MISSING: …]]`;
  - they contain no Hungarian company forms (*Kft.*, *Zrt.*, ...), *kontra*, *pl.*, *oldal* or Hungarian dates
    (*2026. november 17.*);
  - the default language is English, also for a browser set to Hungarian (`hu-HU`) with nothing stored on the
    device: the browser language is never detected.
- `frontend/src/i18n/__tests__/labelInName.test.ts`: in every language, a button whose accessible name replaces the
  text it shows (the documents table's *Delete*, a case team's *Remove*, a pending invitation's *Revoke*, a failed
  job's *Retry* and a session's *Sign out*) has a name that contains that text as whole words, in the order shown
  (WCAG 2.5.3 *Label in Name*; another form of the word does not count,
  [OB-19](open-bugs.md#ob-19-hungarian-törlés-in-the-documents-table-is-named-with-another-word-form)).
- `frontend/src/i18n/__tests__/lazyLoad.test.ts`: a Hindi bundle loads on demand with all eleven namespaces, the
  English text shows until it arrives, and a later language switch wins over a slower earlier one.
- `frontend/src/i18n/__tests__/format.test.ts`: Indian digit grouping and Latin digits in Hindi and Marathi; USD
  amounts with a fixed number of decimals; the wait of a `Retry-After` hint written as seconds, minutes or hours
  in each language and never rounded down (*15 minutes*, *15 perc*).

## 7. Fonts, digits and formats

- Font: Devanagari text uses **Noto Sans Devanagari** (`@fontsource/noto-sans-devanagari`, SIL Open Font License
  1.1). It is self-hosted, so the Content-Security-Policy `font-src 'self'` still holds. Only the Devanagari subset at
  weights 400, 500, 600 and 700 is bundled, declared with its `unicode-range` in
  `frontend/src/styles/global.css`. The browser therefore downloads it only for text that contains Devanagari
  characters, never for an English or Hungarian screen. Inter stays first in the font stack
  (`frontend/src/theme.ts`), so Latin text keeps Inter. The document viewer reads page text in a serif stack
  (`frontend/src/features/documents/DocumentViewer.module.css`) that names Noto Sans Devanagari before the generic
  `serif`, so a Hindi or Marathi document uses it too, in every interface language. Headless Linux Chromium (CI,
  Docker screenshots) renders Devanagari with it instead of empty boxes; `fontStacks.test.ts` fails when a font
  stack in the frontend leaves it out.
- Line height: Devanagari content gets `line-height: 1.75`, so vowel signs above and below the headline are not
  clipped. It applies to elements with `lang="hi"` or `lang="mr"` and to passage text in a Hindi or Marathi UI.
- Numbers and dates use `Intl` (`frontend/src/i18n/format.ts`):

  | UI language | `Intl` locale | Example number | Example date |
  |---|---|---|---|
  | `en` | `en-GB` | 1,234,567.5 | 20 Oct 2026 |
  | `hu` | `hu-HU` | 1 234 567,5 | 2026. okt. 20. |
  | `hi` | `hi-IN` | 12,34,567.5 | 20 अक्टू॰ 2026 |
  | `mr` | `mr-IN-u-nu-latn` | 12,34,567.5 | 20 ऑक्टो, 2026 |

  Money amounts (AI costs, budgets) are shown in rupees in English, Hindi and Marathi (`₹12,34,627.03`, `en-IN`
  for all three, since `mr-IN-u-nu-latn` groups in thousands) at the fixed rate `VERDICTUM_USD_INR_RATE`, and in
  US$ in Hungarian (`22,29 USD`); `formatMoney` in `format.ts`.
  Plain `mr-IN` would print Devanagari digits (`$२२.२९`). Page numbers, `{{count}}` values, number inputs and stored
  page labels use Latin digits, so `-u-nu-latn` keeps one screen from mixing both. Hindi CLDR already uses Latin
  digits.
- dayjs registers the `hi` and `mr` locales; the active one follows the UI language. The day fields of the audit
  log and usage filters (`frontend/src/features/admin/DayInput.tsx`, built on `@mantine/dates`) show the chosen
  day in the UI language's format (*27 Oct 2026*, *2026. okt. 27.*), not the browser's, and their calendar has
  translated month and weekday names and buttons; the week starts on Monday in English and Hungarian and on
  Sunday in Hindi and Marathi.
- A wait (`Retry-After` of a rate limit or lockout) is written as a duration in the UI language, rounded up:
  seconds under a minute, minutes under 90 minutes, then hours to the half hour (`formatWaitDuration`).
- Quotation marks follow the UI language (`common:source.quoted`): „…” in Hungarian, “…” in English, Hindi and
  Marathi, for example around the quote in a source chip's tooltip.

## 8. Bundle sizes

Production build (`npm run build`), measured on 2026-10-20. "Before" is release `b87e2e7` (English and Hungarian
only); "after" adds the 72 new keys in English and Hungarian, the Hindi and Marathi bundles, the lazy loader and the
Devanagari font. Gzip sizes are per file at level 9, added up.

| What | Before | After | Note |
|---|---:|---:|---|
| JavaScript loaded on first visit (entry and its preloaded chunks) | 889.2 kB (279.0 kB gzip) | 905.0 kB (283.6 kB gzip) | +15.8 kB: the new keys in the static `en` and `hu` bundles, the loader, the dayjs `hi` and `mr` locales |
| CSS loaded on first visit | 268.4 kB (38.7 kB gzip) | 270.0 kB (39.0 kB gzip) | four `@font-face` rules, the Devanagari line height |
| Hindi bundle (11 lazy chunks) | — | 137.8 kB (35.0 kB gzip) | loaded only when Hindi is chosen |
| Marathi bundle (11 lazy chunks) | — | 138.4 kB (34.7 kB gzip) | loaded only when Marathi is chosen |
| Noto Sans Devanagari, woff2 (4 weights) | — | 211.7 kB | about 53 kB per weight; fetched only for Devanagari text (woff fallbacks are also emitted) |
| All JavaScript in `dist/assets` | 1,815.7 kB | 2,107.8 kB | includes the lazy chunks |
