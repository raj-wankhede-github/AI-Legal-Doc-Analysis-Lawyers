import { Button, Group, List, Menu, Modal, ScrollArea, Stack, Text, Tooltip } from '@mantine/core';
import { IconChevronDown, IconDownload, IconFileTypeDocx, IconFileTypePdf } from '@tabler/icons-react';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { draftsApi, type DraftContent, type ExportFormat, type ExportMode } from '../../api/drafts';
import type { Id } from '../../api/types';
import { useNotifyError } from '../../components';
import { filingCheck } from './filingCheck';

export interface DraftExportMenuProps {
  draftId: Id;
  draftTitle: string;
  /** Displayed version (null: none yet). */
  versionNo: number | null;
  /** Its content, for the filing check (null while it loads: the filing copy waits for it). */
  content: DraftContent | null;
  /** `Meta.pdf_export`: LibreOffice is installed on the server. */
  pdfAvailable: boolean;
}

/**
 * Export menu of the draft editor (India-profile firms): the review copy (AI notice, review comments,
 * sources) and the clean filing copy, each as Word or PDF. Before a filing copy is downloaded, a dialog
 * lists the version's missing information and the paragraphs still to review; with nothing to list the
 * file downloads at once. PDF items are disabled, with a tooltip, where the server has no LibreOffice.
 */
export function DraftExportMenu({ draftId, draftTitle, versionNo, content, pdfAvailable }: DraftExportMenuProps) {
  const { t } = useTranslation('drafts');
  const notifyError = useNotifyError();
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState<ExportFormat | null>(null);
  const check = filingCheck(content);

  const download = async (format: ExportFormat, mode: ExportMode): Promise<void> => {
    if (versionNo === null) return;
    setBusy(true);
    try {
      const suffix = mode === 'filing' ? '-filing' : '';
      await draftsApi.exportFile(draftId, versionNo, format, mode, `${draftTitle}-v${versionNo}${suffix}.${format}`);
    } catch (error) {
      notifyError(error);
    } finally {
      setBusy(false);
    }
  };

  const chooseFiling = (format: ExportFormat): void => {
    if (check.missing.length > 0 || check.paragraphs.length > 0) setChecking(format);
    else void download(format, 'filing');
  };

  const item = (format: ExportFormat, mode: ExportMode, label: string): ReactNode => {
    const icon =
      format === 'pdf' ? <IconFileTypePdf size={16} aria-hidden="true" /> : <IconFileTypeDocx size={16} aria-hidden="true" />;
    const testId = `export-${mode}-${format}`;
    if (format === 'pdf' && !pdfAvailable) {
      // aria-disabled, not disabled: a disabled button gets no pointer or focus events, so no tooltip.
      return (
        <Tooltip
          key={testId}
          label={t('export_menu.pdf_unavailable')}
          position="left"
          multiline
          maw={280}
          withinPortal
          events={{ hover: true, focus: true, touch: true }}
        >
          <Menu.Item
            leftSection={icon}
            aria-disabled="true"
            data-disabled
            closeMenuOnClick={false}
            onClick={(event) => event.preventDefault()}
            data-testid={testId}
          >
            {label}
          </Menu.Item>
        </Tooltip>
      );
    }
    return (
      <Menu.Item
        key={testId}
        leftSection={icon}
        disabled={mode === 'filing' && content === null}
        onClick={() => (mode === 'filing' ? chooseFiling(format) : void download(format, mode))}
        data-testid={testId}
      >
        {label}
      </Menu.Item>
    );
  };

  const confirm = (): void => {
    const format = checking;
    setChecking(null);
    if (format) void download(format, 'filing');
  };

  return (
    <>
      <Menu position="bottom-end" withinPortal shadow="md">
        <Menu.Target>
          <Button
            leftSection={<IconDownload size={18} aria-hidden="true" />}
            rightSection={<IconChevronDown size={16} aria-hidden="true" />}
            loading={busy}
            disabled={versionNo === null}
            variant="filled"
            color="navy"
            data-testid="draft-export-menu"
          >
            {t('export_menu.button')}
          </Button>
        </Menu.Target>
        <Menu.Dropdown maw={360}>
          <Text size="xs" c="dimmed" px="sm" py={6}>
            {t('export_menu.intro')}
          </Text>
          <Menu.Divider />
          {item('docx', 'review', t('export_menu.review_docx'))}
          {item('pdf', 'review', t('export_menu.review_pdf'))}
          <Menu.Divider />
          {item('docx', 'filing', t('export_menu.filing_docx'))}
          {item('pdf', 'filing', t('export_menu.filing_pdf'))}
        </Menu.Dropdown>
      </Menu>

      <Modal opened={checking !== null} onClose={() => setChecking(null)} title={t('export_menu.check_title')} size="lg">
        <Stack gap="md">
          <Text size="sm">{t('export_menu.check_intro')}</Text>
          <ScrollArea.Autosize mah={360} type="auto">
            <Stack gap="md">
              {check.missing.length > 0 && (
                <Stack gap={4}>
                  <Text size="sm" fw={600}>
                    {t('export_menu.check_missing')}
                  </Text>
                  <List size="sm" spacing={2} data-testid="filing-check-missing">
                    {check.missing.map((entry, index) => (
                      <List.Item key={index}>{entry}</List.Item>
                    ))}
                  </List>
                </Stack>
              )}
              {check.paragraphs.length > 0 && (
                <Stack gap={4}>
                  <Text size="sm" fw={600}>
                    {t('export_menu.check_paragraphs')}
                  </Text>
                  <List size="sm" spacing={2} data-testid="filing-check-paragraphs">
                    {check.paragraphs.map((paragraph) => (
                      <List.Item key={paragraph.key}>
                        <Text span size="sm" fw={500}>
                          {paragraph.section}
                        </Text>
                        {': '}
                        {paragraph.excerpt}
                      </List.Item>
                    ))}
                  </List>
                </Stack>
              )}
            </Stack>
          </ScrollArea.Autosize>
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setChecking(null)}>
              {t('common:actions.cancel')}
            </Button>
            <Button color="navy" onClick={confirm} data-testid="filing-check-download">
              {t('export_menu.download_anyway')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
