import { Anchor, Group, Loader, Tooltip } from '@mantine/core';
import { IconFileSpreadsheet } from '@tabler/icons-react';
import { useState, type MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { auditExportUrl, downloadAuditCsv, type AuditFilters } from '../../api/admin';
import { saveBlob } from '../../api/client';
import { notifySuccess, notifyWarning, useNotifyError } from '../../components/notify';

export interface AuditExportLinkProps {
  filters: AuditFilters;
  /** False while the filters are invalid (e.g. from > to). */
  enabled?: boolean;
}

/**
 * "CSV exportálás" link. It is a real link to `GET /api/admin/audit/export.csv?<filters>` (so
 * "save link as" works), but a normal click downloads through `fetch` to report errors such
 * as rate limiting and the server's truncation flag in the UI.
 */
export function AuditExportLink({ filters, enabled = true }: AuditExportLinkProps) {
  const { t, i18n } = useTranslation('admin');
  const notifyError = useNotifyError();
  const [busy, setBusy] = useState(false);
  const href = auditExportUrl(filters);

  const handleClick = async (event: MouseEvent<HTMLAnchorElement>): Promise<void> => {
    if (!enabled || busy) {
      event.preventDefault();
      return;
    }
    // Let the browser handle modified clicks (new tab / save as).
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    setBusy(true);
    try {
      const result = await downloadAuditCsv(filters, saveBlob);
      if (result.truncated) notifyWarning(i18n.t('admin:audit.export_truncated'));
      else notifySuccess(i18n.t('admin:audit.export_done'));
    } catch (error) {
      notifyError(error, i18n.t('admin:audit.export_failed'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Tooltip label={t('audit.export_hint')}>
      <Anchor
        href={enabled ? href : undefined}
        download
        onClick={(event) => void handleClick(event)}
        aria-disabled={!enabled || busy}
        data-testid="audit-export-link"
        fw={600}
        size="sm"
        c={enabled ? undefined : 'dimmed'}
      >
        <Group gap={6} wrap="nowrap" component="span">
          {busy ? <Loader size={14} /> : <IconFileSpreadsheet size={18} aria-hidden="true" />}
          {t('audit.export')}
        </Group>
      </Anchor>
    </Tooltip>
  );
}
