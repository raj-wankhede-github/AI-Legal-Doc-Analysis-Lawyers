import {
  Alert,
  Anchor,
  Button,
  Checkbox,
  Collapse,
  Divider,
  Group,
  List,
  Loader,
  Modal,
  Stack,
  Text,
  Textarea,
  UnstyledButton,
} from '@mantine/core';
import { IconBookmark, IconChevronDown, IconChevronRight, IconClipboardText, IconExternalLink } from '@tabler/icons-react';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useUpdateCase, type CaseDetail } from '../../api/cases';
import { useCaseHearings, useCreateHearing } from '../../api/hearings';
import { caseRoleAtLeast } from '../../auth/context';
import { notifySuccess, notifyWarning, useNotifyError } from '../../components/notify';
import {
  bookmarkletHref,
  bookmarkUsed,
  ECOURTS_CHANNEL,
  isTextMessage,
  rememberBookmarkUsed,
  type EcourtsAckMessage,
} from './ecourtsBridge';
import { cnrCheck, courtProposals, courtUpdate, nextHearingProposal, type CourtField } from './ecourtsImport';
import { hasEcourtsDetails, MAX_ECOURTS_TEXT, parseEcourtsText, type EcourtsResult } from './ecourtsParse';
import { browserToday, formatHearingDay } from './hearingUtils';

export interface EcourtsImportModalProps {
  caseData: CaseDetail;
  /** Opens the eCourts site again in its window (the last one chosen). */
  onReopen: () => void;
  onClose: () => void;
}

/**
 * *Details from eCourts* (FU-47): waits for the text of the case's eCourts page, sent back by the *Send to
 * Verdictum* bookmark (`ecourtsBridge.ts`), read from the clipboard or pasted, and proposes what differs:
 * the court details (case owners) and the next date as a new hearing (editors and owners). Nothing changes
 * until the lawyer ticks the values and applies them; a page of another CNR number applies nothing.
 * Verdictum reads the text in the browser only. Mount it only while open.
 */
export function EcourtsImportModal({ caseData, onReopen, onClose }: EcourtsImportModalProps) {
  const { t, i18n } = useTranslation('cases');
  const language = i18n.resolvedLanguage;
  const notifyError = useNotifyError();
  const hearings = useCaseHearings(caseData.id);
  const updateCase = useUpdateCase(caseData.id);
  const createHearing = useCreateHearing(caseData.id);
  const canEditCourt = caseRoleAtLeast(caseData.my_role, 'owner');
  const canAddHearing = caseRoleAtLeast(caseData.my_role, 'editor');

  const [result, setResult] = useState<EcourtsResult | null>(null);
  const [nothingFound, setNothingFound] = useState(false);
  const [pasted, setPasted] = useState('');
  const [setupOpen, setSetupOpen] = useState(() => !bookmarkUsed());
  const [chosen, setChosen] = useState<Set<CourtField>>(new Set());
  const [addNext, setAddNext] = useState(false);
  const [applying, setApplying] = useState(false);
  const bookmarkRef = useRef<HTMLAnchorElement>(null);
  const handled = useRef(new Set<string>());

  const today = hearings.data?.today ?? browserToday();
  const proposals = useMemo(() => (result ? courtProposals(result, caseData) : null), [result, caseData]);
  const next = useMemo(
    () => (result ? nextHearingProposal(result, hearings.data?.items ?? [], today) : null),
    [result, hearings.data, today],
  );
  const cnr = result ? cnrCheck(result, caseData.cnr_number) : null;

  const read = (text: string): void => {
    const parsed = parseEcourtsText(text);
    if (!hasEcourtsDetails(parsed)) {
      setNothingFound(true);
      return;
    }
    const court = courtProposals(parsed, caseData);
    const nextDate = nextHearingProposal(parsed, hearings.data?.items ?? [], today);
    setNothingFound(false);
    setResult(parsed);
    setChosen(canEditCourt ? new Set(court.changes.map((change) => change.field)) : new Set());
    setAddNext(canAddHearing && nextDate?.state === 'new');
  };
  const readRef = useRef(read);
  useEffect(() => {
    readRef.current = read;
  });

  // The text sent back by the bookmark, through the receiving page (only while waiting for eCourts).
  const waiting = result === null;
  useEffect(() => {
    if (!waiting || typeof BroadcastChannel === 'undefined') return undefined;
    const channel = new BroadcastChannel(ECOURTS_CHANNEL);
    channel.addEventListener('message', (event: MessageEvent) => {
      if (!isTextMessage(event.data) || handled.current.has(event.data.id)) return;
      handled.current.add(event.data.id);
      const ack: EcourtsAckMessage = { kind: 'ecourts-ack', id: event.data.id };
      channel.postMessage(ack);
      rememberBookmarkUsed();
      readRef.current(event.data.text.slice(0, MAX_ECOURTS_TEXT));
    });
    return () => channel.close();
  }, [waiting]);

  // React refuses `javascript:` addresses in props: the bookmark's address is set on the element itself.
  useLayoutEffect(() => {
    bookmarkRef.current?.setAttribute('href', bookmarkletHref(window.location.origin));
  });

  const readClipboard = async (): Promise<void> => {
    try {
      const text = await navigator.clipboard.readText();
      read(text);
    } catch {
      notifyWarning(t('ecourts_import.clipboard_denied'));
    }
  };

  const startAgain = (): void => {
    setResult(null);
    setNothingFound(false);
    setPasted('');
  };

  const apply = async (): Promise<void> => {
    if (!proposals) return;
    setApplying(true);
    try {
      const body = canEditCourt ? courtUpdate(proposals.changes, chosen) : {};
      if (Object.keys(body).length > 0) await updateCase.mutateAsync(body);
      if (addNext && next && next.state !== 'exists' && canAddHearing) {
        await createHearing.mutateAsync({ hearing_date: next.date, purpose: next.purpose });
      }
      notifySuccess(t('ecourts_import.applied'));
      onClose();
    } catch (error) {
      notifyError(error);
    } finally {
      setApplying(false);
    }
  };

  const day = (iso: string): string => formatHearingDay(iso, language);
  const shown = (field: CourtField, value: string | null): string =>
    value === null ? t('common:not_set') : field === 'filing_date' ? day(value) : value;
  const selectedCount = chosen.size + (addNext ? 1 : 0);
  const nothingToApply = proposals !== null && proposals.changes.length === 0 && (!next || next.state === 'exists');

  const waitingView = (
    <Stack gap="md">
      <List type="ordered" spacing="xs" size="sm">
        <List.Item>{t('ecourts_import.step_cnr', { cnr: caseData.cnr_number ?? '' })}</List.Item>
        <List.Item>{t('ecourts_import.step_send')}</List.Item>
      </List>
      <Group gap="sm" justify="space-between" wrap="wrap">
        <Group gap="xs" wrap="nowrap">
          <Loader size="xs" aria-hidden="true" />
          <Text size="sm" c="dimmed" role="status">
            {t('ecourts_import.waiting')}
          </Text>
        </Group>
        <Button variant="subtle" size="xs" rightSection={<IconExternalLink size={14} aria-hidden="true" />} onClick={onReopen}>
          {t('ecourts_import.reopen')}
        </Button>
      </Group>
      {nothingFound && (
        <Alert color="orange" data-testid="ecourts-nothing-found">
          {t('ecourts_import.nothing_found')}
        </Alert>
      )}

      <Stack gap={6}>
        <UnstyledButton onClick={() => setSetupOpen((open) => !open)} aria-expanded={setupOpen} fw={600} fz="sm">
          <Group gap={6} wrap="nowrap">
            {setupOpen ? <IconChevronDown size={16} aria-hidden="true" /> : <IconChevronRight size={16} aria-hidden="true" />}
            <span>{t('ecourts_import.setup_title')}</span>
          </Group>
        </UnstyledButton>
        <Collapse expanded={setupOpen}>
          <Stack gap="xs" pl="lg">
            <Text size="sm">{t('ecourts_import.setup_text')}</Text>
            <Group>
              <Anchor
                ref={bookmarkRef}
                draggable
                onClick={(event) => {
                  event.preventDefault();
                  notifyWarning(t('ecourts_import.bookmark_click_hint'));
                }}
                fw={600}
                size="sm"
                px="sm"
                py={6}
                style={{ border: '1px dashed var(--mantine-color-default-border)', borderRadius: 'var(--mantine-radius-sm)' }}
                data-testid="ecourts-bookmark"
              >
                <Group gap={6} wrap="nowrap" component="span">
                  <IconBookmark size={16} aria-hidden="true" />
                  {t('ecourts_import.bookmark_label')}
                </Group>
              </Anchor>
            </Group>
            <Text size="xs" c="dimmed">
              {t('ecourts_import.setup_note')}
            </Text>
          </Stack>
        </Collapse>
      </Stack>

      <Divider label={t('ecourts_import.other_ways')} labelPosition="left" />
      <Group>
        <Button variant="light" leftSection={<IconClipboardText size={16} aria-hidden="true" />} onClick={() => void readClipboard()}>
          {t('ecourts_import.read_clipboard')}
        </Button>
      </Group>
      <Textarea
        label={t('ecourts_import.paste_label')}
        value={pasted}
        onChange={(event) => setPasted(event.currentTarget.value)}
        minRows={3}
        maxRows={6}
        autosize
        data-testid="ecourts-paste"
      />
      <Group justify="flex-end">
        <Button variant="default" disabled={!pasted.trim()} onClick={() => read(pasted)}>
          {t('ecourts_import.paste_read')}
        </Button>
      </Group>
      <Text size="xs" c="dimmed">
        {t('ecourts_import.privacy')}
      </Text>
    </Stack>
  );

  const reviewView = result && proposals && (
    <Stack gap="md" data-testid="ecourts-review">
      {cnr === 'mismatch' ? (
        <Alert color="red" data-testid="ecourts-cnr-mismatch">
          {t('ecourts_import.cnr_mismatch', { found: result.cnr ?? '', cnr: caseData.cnr_number ?? '' })}
        </Alert>
      ) : (
        <>
          <Text size="sm">{t('ecourts_import.review_intro')}</Text>
          {cnr === 'missing' && <Alert color="orange">{t('ecourts_import.cnr_missing')}</Alert>}
          {result.disposed && (
            <Alert color="blue" data-testid="ecourts-disposed">
              <Stack gap={2}>
                <Text size="sm">{t('ecourts_import.disposed')}</Text>
                {result.disposed.date && (
                  <Text size="sm">{t('ecourts_import.decision_date', { day: day(result.disposed.date) })}</Text>
                )}
                {result.disposed.nature && (
                  <Text size="sm">{t('ecourts_import.disposal_nature', { nature: result.disposed.nature })}</Text>
                )}
              </Stack>
            </Alert>
          )}
          {proposals.changes.length > 0 && !canEditCourt && (
            <Text size="sm" c="dimmed">
              {t('ecourts_import.owner_only')}
            </Text>
          )}
          {proposals.changes.map((change) => (
            <Checkbox
              key={change.field}
              checked={chosen.has(change.field)}
              disabled={!canEditCourt}
              onChange={(event) => {
                const on = event.currentTarget.checked;
                setChosen((current) => {
                  const copy = new Set(current);
                  if (on) copy.add(change.field);
                  else copy.delete(change.field);
                  return copy;
                });
              }}
              label={t(`fields.${change.field}`)}
              description={`${t('ecourts_import.now', { value: shown(change.field, change.current) })} → ${t('ecourts_import.from_ecourts', { value: shown(change.field, change.proposed) })}`}
              data-testid={`ecourts-change-${change.field}`}
            />
          ))}
          {next && next.state !== 'exists' && (
            <Checkbox
              checked={addNext}
              disabled={!canAddHearing}
              onChange={(event) => setAddNext(event.currentTarget.checked)}
              label={t('ecourts_import.next_hearing_add', { day: day(next.date) })}
              description={[
                next.purpose ? t('ecourts_import.purpose', { purpose: next.purpose }) : null,
                next.state === 'past' ? t('ecourts_import.next_hearing_past') : null,
              ]
                .filter(Boolean)
                .join(' ')}
              data-testid="ecourts-next-hearing"
            />
          )}
          {next?.state === 'exists' && (
            <Text size="sm" c="dimmed" data-testid="ecourts-next-exists">
              {t('ecourts_import.next_hearing_exists', { day: day(next.date) })}
            </Text>
          )}
          {proposals.same.length > 0 && (
            <Text size="sm" c="dimmed" data-testid="ecourts-same">
              {t('ecourts_import.unchanged', { fields: proposals.same.map((field) => t(`fields.${field}`)).join(', ') })}
            </Text>
          )}
          {nothingToApply && <Alert color="teal">{t('ecourts_import.nothing_to_apply')}</Alert>}
        </>
      )}
      <Group justify="space-between">
        <Button variant="default" onClick={startAgain} disabled={applying}>
          {t('ecourts_import.start_again')}
        </Button>
        {cnr !== 'mismatch' && (
          <Button onClick={() => void apply()} loading={applying} disabled={selectedCount === 0}>
            {t('ecourts_import.apply')}
          </Button>
        )}
      </Group>
    </Stack>
  );

  return (
    <Modal
      opened
      onClose={() => {
        if (!applying) onClose();
      }}
      title={t('ecourts_import.title')}
      size="lg"
      closeOnClickOutside={false}
    >
      {waiting ? waitingView : reviewView}
    </Modal>
  );
}
