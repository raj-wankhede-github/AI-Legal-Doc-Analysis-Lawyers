/**
 * Realistic analysis fixtures for the sample case "Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
 * Shapes follow spec §8 after server-side verification (`annotate`): every `sources` list holds
 * VerifiedSource objects, its owner carries `support`, and the result has a top-level `review`.
 */
import type { AnalysisRun, AnalysisRunSummary, AnalysisStep } from '../../../api/analysis';
import type { UserRef, VerifiedSource } from '../../../api/types';

export const CASE_ID = '0b9f6a52-5c1e-4d0e-9a51-7c3f2b8e1a01';

export const LAWYER: UserRef = {
  id: '11111111-1111-4111-8111-111111111111',
  full_name: 'Dr. Szabó Péter',
  email: 'lawyer@kovacs-tarsai.hu',
};

export const DOCS = {
  contract: { id: 'd0000001-0000-4000-8000-000000000001', filename: '01_vallalkozasi_szerzodes.pdf' },
  handover: { id: 'd0000002-0000-4000-8000-000000000002', filename: '02_atadas_atveteli_jegyzokonyv.docx' },
  invoice: { id: 'd0000003-0000-4000-8000-000000000003', filename: '03_vegszamla_szkennelt.pdf' },
  emails: { id: 'd0000004-0000-4000-8000-000000000004', filename: '04_levelezes.docx' },
  demand: { id: 'd0000005-0000-4000-8000-000000000005', filename: '05_fizetesi_felszolitas.pdf' },
} as const;

type DocKey = keyof typeof DOCS;
let chunkCounter = 0;

/** A verified (or unverified) source pointing at a chunk of one of the sample documents. */
export function src(doc: DocKey, page: number, quote: string, verified = true, label?: string): VerifiedSource {
  chunkCounter += 1;
  const chunk = String(chunkCounter).padStart(12, '0');
  return {
    ref: `S${chunkCounter}`,
    quote,
    verified,
    score: verified ? 100 : 62,
    chunk_id: `c0000000-0000-4000-8000-${chunk}`,
    document_id: DOCS[doc].id,
    filename: DOCS[doc].filename,
    page_no: page,
    label: label ?? `${page}. oldal`,
  };
}

// ---------------------------------------------------------------------------------------------
// Step 1: facts — 12 sourced items: 9 supported, 2 unverified, 1 without source
// ---------------------------------------------------------------------------------------------

export const factsResult = {
  case_summary:
    'Az Építő-Mester Kft. (vállalkozó) és a Lakóház Beruházó Zrt. (megrendelő) 2026. február 10-én vállalkozási ' +
    'szerződést kötött a Mintakert Lakópark 12 lakásos társasházának kivitelezésére, nettó 48 500 000 Ft átalánydíjért. ' +
    'A műszaki átadás-átvétel 2026. július 14-én megtörtént. A megrendelő a 43 116 500 Ft összegű végszámlát nem ' +
    'egyenlítette ki, és 14 napos késedelemre hivatkozva 3 395 000 Ft kötbért kíván beszámítani. A vállalkozó szerint ' +
    'a határidő a kiviteli tervek késedelmes átadása miatt meghosszabbodott.',
  parties: [
    {
      name: 'Építő-Mester Kft.',
      role: 'vállalkozó, az iroda ügyfele',
      details: '1158 Budapest, Habarcs utca 14.; Cg. 01-09-987654; képviseli: Mester Gábor ügyvezető',
      sources: [src('contract', 1, 'Építő-Mester Kft. (székhely: 1158 Budapest, Habarcs utca 14.')],
      support: 'supported',
    },
    {
      name: 'Lakóház Beruházó Zrt.',
      role: 'megrendelő, ellenérdekű fél',
      details: '1123 Budapest, Képzelet utca 8.; Cg. 01-10-998877',
      sources: [src('contract', 1, 'Lakóház Beruházó Zrt. (székhely: 1123 Budapest, Képzelet utca 8.')],
      support: 'supported',
    },
    {
      name: 'Bodnár Zoltán',
      role: 'műszaki ellenőr',
      details: 'Bodnár Mérnökiroda Kft.',
      sources: [src('handover', 1, 'Bodnár Zoltán műszaki ellenőr', true, '¶ 1–6')],
      support: 'supported',
    },
  ],
  timeline: [
    {
      date: '2026-02-10',
      date_precision: 'day',
      description: 'A felek megkötik a vállalkozási szerződést (LB-VSZ-2026/004).',
      sources: [src('contract', 1, 'kelt Budapesten, 2026. február 10. napján')],
      support: 'supported',
    },
    {
      date: '2026-03',
      date_precision: 'month',
      description: 'A kiviteli tervek átadása – az időpont vitatott (vállalkozó: március 18., megrendelő: február 26.).',
      sources: [src('emails', 2, 'a kiviteli terveket csak 2026. március 18-án kaptuk meg', false, '¶ 14–20')],
      support: 'unverified',
    },
    {
      date: '2026-07-14',
      date_precision: 'day',
      description: 'Műszaki átadás-átvétel; a jegyzőkönyv három hibát rögzít.',
      sources: [src('handover', 1, 'A műszaki átadás-átvételi eljárás 2026. július 14-én', true, '¶ 1–6')],
      support: 'supported',
    },
    {
      date: '2026-07-15',
      date_precision: 'day',
      description: 'A vállalkozó kiállítja az EM-2026/0147 számú végszámlát.',
      sources: [src('emails', 1, 'a 2026. július 15-én kiállított EM-2026/0147 számú végszámla', true, '¶ 1–8')],
      support: 'supported',
    },
    {
      date: '',
      date_precision: 'unknown',
      description: 'A jegyzőkönyvben rögzített hibák kijavítása (időpontja és igazolása nem ismert).',
      sources: [],
      support: 'no_source',
    },
  ],
  amounts: [
    {
      amount: '48 500 000',
      currency: 'HUF',
      description: 'Vállalkozói díj (nettó átalánydíj)',
      sources: [src('contract', 2, 'nettó 48 500 000 Ft')],
      support: 'supported',
    },
    {
      amount: '43 116 500',
      currency: 'HUF',
      description: 'Végszámla bruttó összege',
      sources: [src('invoice', 1, 'Fizetendő: 43 116 500 Ft', false)],
      support: 'unverified',
    },
    {
      amount: '3 395 000',
      currency: 'HUF',
      description: 'A megrendelő által érvényesített késedelmi kötbér (14 nap)',
      sources: [src('emails', 2, '14 nap késedelem, azaz 3 395 000 Ft kötbér', true, '¶ 14–20')],
      support: 'supported',
    },
  ],
  claims: [
    {
      description: 'A megrendelő a végszámla összegébe beszámítja a 14 napos késedelem miatti kötbért.',
      claimant: 'Lakóház Beruházó Zrt.',
      sources: [src('emails', 2, 'a kötbér összegét a végszámla összegébe beszámítjuk', true, '¶ 14–20')],
      support: 'supported',
    },
  ],
  documents: [
    { document_ref: 'D1', doc_type: 'vállalkozási szerződés', summary: 'A kivitelezés feltételei, díj, határidők, kötbér.' },
    { document_ref: 'D2', doc_type: 'átadás-átvételi jegyzőkönyv', summary: 'A 2026. július 14-i átadás-átvétel, három hiba.' },
    { document_ref: 'D3', doc_type: 'számla', summary: 'Szkennelt végszámla; OCR szükséges.' },
    { document_ref: 'D4', doc_type: 'levelezés', summary: 'Három e-mail a díjról, a kötbérről és a tervek átadásáról.' },
    { document_ref: 'D5', doc_type: 'fizetési felszólítás', summary: 'Ügyvédi fizetési felszólítás késedelmi kamattal.' },
  ],
  open_questions: [
    'Mikor kapta kézhez a megrendelő a végszámlát?',
    'Van-e írásos igazolás a kiviteli tervek átadásának időpontjáról?',
    'Készült-e közös helyszíni jegyzőkönyv a hibák kijavításáról?',
  ],
  review: { items_total: 12, supported: 9, unverified: 2, no_source: 1 },
};

// ---------------------------------------------------------------------------------------------
// Step 2: legal issues — 7 points: 5 supported, 1 unverified, 1 without source
// ---------------------------------------------------------------------------------------------

export const issuesResult = {
  overall_assessment:
    'Előzetes értékelés: a vállalkozói díj iránti igény megalapozott, a kötbér beszámításával szemben a határidő ' +
    'meghosszabbodására alapított védekezés közepes erősségű, a pótmunka díja bizonyítás hiányában gyenge.',
  issues: [
    {
      title: 'A vállalkozói díj esedékessége',
      description: 'A végszámla a teljesítésigazolás alapján kiállításra került; a fizetési határidő eltelt.',
      legal_basis: ['Ptk. 6:238. §', 'Ptk. 6:247. §'],
      position_strength: 'strong',
      supporting_points: [
        {
          text: 'Az átadás-átvétel megtörtént, a megrendelő érdemi kifogást nem tett.',
          sources: [src('handover', 2, 'A Felek egyéb észrevételt nem tettek.', true, '¶ 7–12')],
          support: 'supported',
        },
        {
          text: 'A szerződés 30 napos fizetési határidőt köt ki.',
          sources: [src('contract', 3, 'a számla kézhezvételétől számított 30 napon belül')],
          support: 'supported',
        },
      ],
      counter_arguments: [
        {
          text: 'A fizetési határidő a számla kézhezvételétől számít, amelynek időpontja nem ismert.',
          sources: [src('contract', 3, 'kézhezvételétől számított harminc napon belül', false)],
          support: 'unverified',
        },
      ],
      evidence_needed: ['A végszámla kézhezvételének igazolása (tértivevény vagy e-mail visszaigazolás)'],
    },
    {
      title: 'Késedelmi kötbér és beszámítás',
      description: 'A megrendelő 14 nap késedelemre hivatkozva kötbért számít be.',
      legal_basis: ['Ptk. 6:186. §', 'Ptk. 6:49. § (ellenőrizendő)'],
      position_strength: 'moderate',
      supporting_points: [
        {
          text: 'A tervek késedelmes átadása a megrendelő együttműködési kötelezettségének megsértése.',
          sources: [src('emails', 2, 'a kiviteli terveket csak 2026. március 18-án kaptuk meg', true, '¶ 14–20')],
          support: 'supported',
        },
      ],
      counter_arguments: [
        {
          text: 'A megrendelő szerint a terveket már február 26-án személyesen átadta.',
          sources: [src('emails', 3, 'a terveket 2026. február 26-án személyesen átadtuk', true, '¶ 21–26')],
          support: 'supported',
        },
      ],
      evidence_needed: ['A tervek átadás-átvételi elismervénye', 'Az e-napló vonatkozó bejegyzései'],
    },
    {
      title: 'A pótmunka díja',
      description: 'A vállalkozó nettó 2 400 000 Ft pótmunkadíjat igényel.',
      legal_basis: [],
      position_strength: 'weak',
      supporting_points: [
        {
          text: 'A pótmunkát a műszaki ellenőr szóban jóváhagyta.',
          sources: [],
          support: 'no_source',
        },
      ],
      counter_arguments: [
        {
          text: 'A szerződés szerint szóbeli megállapodás nem minősül pótmunka-megrendelésnek.',
          sources: [src('contract', 2, 'Szóbeli megállapodás pótmunka megrendelésének nem minősül.')],
          support: 'supported',
        },
      ],
      evidence_needed: [],
    },
  ],
  review: { items_total: 7, supported: 5, unverified: 1, no_source: 1 },
};

// ---------------------------------------------------------------------------------------------
// Step 3: evidence — items with every status, priority-unsorted missing evidence, a contradiction
// ---------------------------------------------------------------------------------------------

export const evidenceResult = {
  items: [
    {
      claim: 'A műszaki átadás-átvétel 2026. július 14-én megtörtént.',
      status: 'supported',
      sources: [src('handover', 1, 'A műszaki átadás-átvételi eljárás 2026. július 14-én', true, '¶ 1–6')],
      support: 'supported',
      gap: '',
      recommended_evidence: '',
    },
    {
      claim: 'A hibákat a vállalkozó 2026. július 29-ig kijavította.',
      status: 'partially_supported',
      sources: [src('emails', 1, 'a hibákat július 29-ig kijavítottuk', false, '¶ 1–8')],
      support: 'unverified',
      gap: 'Csak a vállalkozó e-mailje állítja; közös helyszíni jegyzőkönyv nincs.',
      recommended_evidence: 'Közös hibajavítási jegyzőkönyv, fényképek',
    },
    {
      claim: 'A kiviteli tervek átadására 2026. március 18-án került sor.',
      status: 'unsupported',
      sources: [],
      support: 'no_source',
      gap: 'Nincs írásos átvételi elismervény és e-napló bejegyzés.',
      recommended_evidence: 'E-napló bejegyzés, a tervek átvételi elismervénye',
    },
    {
      claim: 'A teljesítési határidő 2026. július 17-ig meghosszabbodott.',
      status: 'contradicted',
      sources: [
        src('emails', 2, 'a határidő ennek megfelelően 2026. július 17-re módosul', true, '¶ 14–20'),
        src('emails', 3, 'a teljesítési határidő módosítását nem fogadjuk el', true, '¶ 21–26'),
      ],
      support: 'supported',
      gap: 'A megrendelő vitatja; szerződésmódosítás nem készült.',
      recommended_evidence: 'Írásos szerződésmódosítás vagy a megrendelő elfogadó nyilatkozata',
    },
  ],
  missing_evidence: [
    { description: 'Fényképfelvételek a kijavított hibákról', why_needed: 'A hibajavítás igazolásához', priority: 'low' },
    {
      description: 'Írásos igazolás a kiviteli tervek átvételéről',
      why_needed: 'A határidő-meghosszabbodás és a kötbér vitatásához',
      priority: 'high',
    },
    { description: 'A végszámla kézhezvételének igazolása', why_needed: 'A késedelmi kamat kezdőnapjához', priority: 'medium' },
  ],
  contradictions: [
    {
      description: 'A tervek átadásának időpontja: a vállalkozó szerint március 18., a megrendelő szerint február 26.',
      sources: [
        src('emails', 2, 'a kiviteli terveket csak 2026. március 18-án kaptuk meg', true, '¶ 14–20'),
        src('emails', 3, 'a terveket 2026. február 26-án személyesen átadtuk', true, '¶ 21–26'),
      ],
      support: 'supported',
    },
  ],
  review: { items_total: 5, supported: 3, unverified: 1, no_source: 1 },
};

const RESULTS: Record<AnalysisStep, unknown> = {
  facts: factsResult,
  issues: issuesResult,
  evidence: evidenceResult,
};

const PROMPTS: Record<AnalysisStep, string> = {
  facts: 'analysis_facts@1',
  issues: 'analysis_issues@1',
  evidence: 'analysis_evidence@1',
};

export function makeRunSummary(overrides: Partial<AnalysisRunSummary> & Pick<AnalysisRunSummary, 'id' | 'step'>): AnalysisRunSummary {
  return {
    status: 'succeeded',
    created_at: '2026-10-17T09:00:00Z',
    completed_at: '2026-10-17T09:02:00Z',
    created_by: LAWYER,
    error_code: null,
    ...overrides,
  };
}

export function makeRun(overrides: Partial<AnalysisRun> & Pick<AnalysisRun, 'id' | 'step'>): AnalysisRun {
  const summary = makeRunSummary(overrides);
  const succeeded = summary.status === 'succeeded';
  return {
    ...summary,
    case_id: CASE_ID,
    instructions: null,
    result: succeeded ? RESULTS[overrides.step] : null,
    context_info: succeeded
      ? { included_passages: 38, total_passages: 38, truncated: false, estimated_tokens: 21450, excluded_duplicates: 0 }
      : null,
    model: succeeded ? 'claude-opus-5-5' : null,
    prompt_version: PROMPTS[overrides.step],
    usage: succeeded ? { input_tokens: 24310, output_tokens: 3120, cost_usd: '0.159640' } : null,
    error_message: null,
    ...overrides,
  };
}

/** Summary of a full run (what the list endpoint returns for it). */
export function summaryOf(run: AnalysisRun): AnalysisRunSummary {
  return {
    id: run.id,
    step: run.step,
    status: run.status,
    created_at: run.created_at,
    completed_at: run.completed_at,
    created_by: run.created_by,
    error_code: run.error_code,
  };
}
