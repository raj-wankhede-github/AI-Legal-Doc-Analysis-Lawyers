import { Anchor, Group, Loader, Tooltip } from '@mantine/core';
import { IconFileSpreadsheet } from '@tabler/icons-react';
import { useState, type MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';
import type { CsvExportResult } from '../../api/admin';
import { notifySuccess, notifyWarning, useNotifyError } from '../../components/notify';

export interface CsvExportLinkProps {
  /** The `admin:` section whose `export*` keys label the link, its hint and its messages. */
  section: 'audit' | 'usage';
  /** The export's URL (so "save link as" works). */
  href: string;
  /** Downloads the export through `fetch` (a normal click), to report errors and truncation in the UI. */
  download: () => Promise<CsvExportResult>;
  /** False while the parameters are invalid (e.g. from > to). */
  enabled?: boolean;
  testId: string;
}

/**
 * "Export CSV" link of an admin page. It is a real link to the export (so "save link as" works), but a
 * normal click downloads through `fetch` to report errors such as rate limiting and the server's
 * truncation flag in the UI.
 */
export function CsvExportLink({ section, href, download, enabled = true, testId }: CsvExportLinkProps) {
  const { t, i18n } = useTranslation('admin');
  const notifyError = useNotifyError();
  const [busy, setBusy] = useState(false);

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
      const result = await download();
      if (result.truncated) notifyWarning(i18n.t(`admin:${section}.export_truncated`));
      else notifySuccess(i18n.t(`admin:${section}.export_done`));
    } catch (error) {
      notifyError(error, i18n.t(`admin:${section}.export_failed`));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Tooltip label={t(`${section}.export_hint`)}>
      <Anchor
        href={enabled ? href : undefined}
        download
        onClick={(event) => void handleClick(event)}
        aria-disabled={!enabled || busy}
        data-testid={testId}
        fw={600}
        size="sm"
        c={enabled ? undefined : 'dimmed'}
      >
        <Group gap={6} wrap="nowrap" component="span">
          {busy ? <Loader size={14} /> : <IconFileSpreadsheet size={18} aria-hidden="true" />}
          {t(`${section}.export`)}
        </Group>
      </Anchor>
    </Tooltip>
  );
}
