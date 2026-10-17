import { Badge, Group, Loader, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconCopy, IconEyeSearch } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { DocumentStatus } from '../../api/documents';
import { STATUS_COLORS } from '../../components/colors';
import { isSafeCode, KNOWN_WARNINGS } from './documentUtils';

const STATUS_COLOR: Record<DocumentStatus, string> = {
  uploaded: STATUS_COLORS['uploaded'] ?? 'gray',
  processing: STATUS_COLORS['processing'] ?? 'blue',
  ready: STATUS_COLORS['ready'] ?? 'teal',
  failed: STATUS_COLORS['failed'] ?? 'red',
};

/** Processing status of a document: "Feldolgozás alatt" / "Kész" / "Hiba". */
export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const { t } = useTranslation('documents');
  const known = status in STATUS_COLOR;
  const color = known ? STATUS_COLOR[status] : 'gray';
  const pending = status === 'uploaded' || status === 'processing';
  return (
    <Badge
      color={color}
      variant="light"
      data-status={status}
      leftSection={pending ? <Loader size={10} color={color} type="oval" aria-hidden="true" /> : undefined}
    >
      {known ? t(`status.${status}`) : t('common:status.unknown')}
    </Badge>
  );
}

/** "OCR" marker for documents whose text (partly) comes from character recognition. */
export function OcrBadge() {
  const { t } = useTranslation('documents');
  return (
    <Tooltip label={t('ocr_hint')}>
      <Badge color="grape" variant="light" leftSection={<IconEyeSearch size={12} aria-hidden="true" />}>
        {t('ocr_badge')}
      </Badge>
    </Tooltip>
  );
}

/** Translated ingestion warnings (codes from the API; unknown codes get a generic label). */
export function DocumentWarnings({ warnings }: { warnings: readonly unknown[] | null | undefined }) {
  const { t } = useTranslation('documents');
  const codes = [...new Set((warnings ?? []).filter(isSafeCode))];
  if (codes.length === 0) return null;
  return (
    <Group gap={4} wrap="wrap">
      {codes.map((code) => {
        const known = KNOWN_WARNINGS.has(code);
        return (
          <Tooltip key={code} label={known ? t(`warning_hints.${code}`) : t('warning_hints.unknown', { code })}>
            <Badge
              color={code === 'duplicate_document' ? 'yellow' : 'orange'}
              variant="light"
              size="sm"
              data-warning={code}
              leftSection={
                code === 'duplicate_document' ? (
                  <IconCopy size={11} aria-hidden="true" />
                ) : (
                  <IconAlertTriangle size={11} aria-hidden="true" />
                )
              }
            >
              {known ? t(`warnings.${code}`) : t('warnings.unknown')}
            </Badge>
          </Tooltip>
        );
      })}
    </Group>
  );
}
