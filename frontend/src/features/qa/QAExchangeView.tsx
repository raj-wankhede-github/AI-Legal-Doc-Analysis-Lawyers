import { Alert, Group, Paper, Stack, Text, ThemeIcon } from '@mantine/core';
import { IconAlertTriangle, IconSparkles } from '@tabler/icons-react';
import { Fragment, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import type { QAExchange } from '../../api/qa';
import { CopyTextButton, SourceChip } from '../../components';
import { useFormatters } from '../../i18n/format';
import { usePageLabel } from '../../i18n/pageLabel';
import {
  answerPlainText,
  answerQuote,
  isUncitedBlock,
  numberCitations,
  splitTrailingWhitespace,
} from './citations';
import { QuestionBubble } from './QuestionBubble';

export interface QAExchangeViewProps {
  exchange: QAExchange;
  caseId: string;
  /**
   * Ids of the case's documents, once loaded: a citation of a document that is not among them was
   * deleted (grey chip; the drawer says so). Unknown (`undefined`): every citation looks available.
   */
  documentIds?: ReadonlySet<string>;
}

const ANSWER_TEXT_STYLE = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', lineHeight: 1.75 } as const;
const UNCITED_STYLE = {
  textDecorationLine: 'underline',
  textDecorationStyle: 'dotted',
  textDecorationColor: 'var(--mantine-color-orange-6)',
  textDecorationThickness: '2px',
  textUnderlineOffset: '3px',
} as const;
const CHIP_WRAPPER_STYLE = { display: 'inline-block', margin: '0 3px', verticalAlign: 'baseline' } as const;

/**
 * One question and its answer. Answer blocks are rendered as plain text followed by numbered
 * citation chips (shared {@link SourceChip}: hover shows the quote, click opens the passage in the
 * SourceDrawer). Parts without citations are flagged when the server reports uncited content.
 * A citation is block-level (its `cited_text` is the whole passage); the drawer highlights the words
 * of the passage that the answer block quotes ({@link answerQuote}). *Copy* puts the answer with its citation
 * numbers and its numbered sources ("1. file · location") on the clipboard.
 */
export function QAExchangeView({ exchange, caseId, documentIds }: QAExchangeViewProps) {
  const { t } = useTranslation('qa');
  const pageLabel = usePageLabel();
  const format = useFormatters();
  const numbered = useMemo(() => numberCitations(exchange.answer.blocks), [exchange.answer.blocks]);
  const hasText = numbered.blocks.some((block) => block.text.trim() !== '');
  const sourceLines = numbered.sources.map(({ number, citation }) => ({
    number,
    text: t('source_line', {
      number,
      filename: citation.filename || '—',
      page: pageLabel(citation.label) || '—',
    }),
  }));
  const copyText = [
    answerPlainText(numbered),
    ...(sourceLines.length > 0 ? ['', t('sources'), ...sourceLines.map((line) => line.text)] : []),
  ].join('\n');

  return (
    <Stack gap="xs" data-testid="qa-exchange" data-exchange-id={exchange.id}>
      <QuestionBubble
        question={exchange.question}
        meta={t('asked_by', {
          name: exchange.created_by?.full_name || t('unknown_user'),
          time: format.dateTime(exchange.created_at),
        })}
      />
      <Paper withBorder p="md" radius="md" maw="94%" data-testid="qa-answer">
        <Stack gap="sm">
          <Group justify="space-between" gap={6} wrap="nowrap">
            <Group gap={6}>
              <ThemeIcon size="sm" variant="light" color="gold" radius="xl" aria-hidden="true">
                <IconSparkles size={14} />
              </ThemeIcon>
              <Text size="sm" fw={600}>
                {t('answer_label')}
              </Text>
            </Group>
            {hasText && <CopyTextButton value={copyText} label={t('copy_answer')} />}
          </Group>

          {hasText ? (
            <Text component="div" size="sm" style={ANSWER_TEXT_STYLE} data-testid="qa-answer-text">
              {numbered.blocks.map((block, index) => {
                const { body, trailing } = splitTrailingWhitespace(block.text);
                return (
                  <Fragment key={index}>
                    {exchange.has_uncited_content && isUncitedBlock(block) ? (
                      <span data-uncited="true" title={t('uncited_block')} style={UNCITED_STYLE}>
                        {body}
                      </span>
                    ) : (
                      <span>{body}</span>
                    )}
                    {block.citations.map(({ number, citation }) => (
                      <span key={number} style={CHIP_WRAPPER_STYLE} data-testid="citation-chip">
                        <SourceChip
                          source={citation}
                          label={String(number)}
                          caseId={caseId}
                          quote={answerQuote(block.text, citation.cited_text)}
                          deleted={documentIds !== undefined && !documentIds.has(citation.document_id)}
                        />
                      </span>
                    ))}
                    {trailing}
                  </Fragment>
                );
              })}
            </Text>
          ) : (
            <Text size="sm" c="dimmed">
              {t('no_answer_text')}
            </Text>
          )}

          {exchange.answer.context_info?.truncated && (
            <Text size="xs" c="orange.8" data-testid="qa-truncated">
              {t('truncated', {
                included: exchange.answer.context_info.included_passages,
                total: exchange.answer.context_info.total_passages,
              })}
            </Text>
          )}
          {(exchange.answer.context_info?.excluded_duplicates ?? 0) > 0 && (
            <Text size="xs" c="dimmed" data-testid="qa-duplicates-left-out">
              {t('common:ai_context.duplicates_left_out', {
                count: exchange.answer.context_info?.excluded_duplicates,
              })}
            </Text>
          )}

          {exchange.has_uncited_content && (
            <Alert
              color="yellow"
              variant="light"
              icon={<IconAlertTriangle size={18} />}
              title={t('uncited_notice')}
              data-testid="uncited-notice"
            >
              <Text size="xs">{t('uncited_legend')}</Text>
            </Alert>
          )}

          {numbered.sources.length > 0 && (
            <Stack gap={2} data-testid="qa-sources">
              <Text size="xs" fw={600} c="dimmed" tt="uppercase">
                {t('sources')}
              </Text>
              {sourceLines.map(({ number, text }) => (
                <Text key={number} size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                  {text}
                </Text>
              ))}
            </Stack>
          )}

          {exchange.model && (
            <Text size="xs" c="dimmed">
              {t('model', { model: exchange.model })}
            </Text>
          )}
        </Stack>
      </Paper>
    </Stack>
  );
}
