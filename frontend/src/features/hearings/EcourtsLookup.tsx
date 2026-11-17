import { Button, Menu, Text } from '@mantine/core';
import { IconChevronDown, IconClipboardText, IconExternalLink } from '@tabler/icons-react';
import type { MouseEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { notifySuccess, notifyWarning } from '../../components/notify';
import { ECOURTS_DISTRICT_URL, ECOURTS_HIGH_COURT_URL, openEcourtsWindow } from './ecourtsBridge';

export { ECOURTS_DISTRICT_URL, ECOURTS_HIGH_COURT_URL } from './ecourtsBridge';

export interface EcourtsLookupProps {
  cnr: string;
  /**
   * The user may fill in details from eCourts (case editors and owners): after an eCourts site opens, and
   * from the menu's *Fill in from an eCourts page*, the dialog that waits for its text opens
   * (`EcourtsImportModal`). The argument is the site that was opened, `null` from the menu entry.
   */
  onImport?: (portal: string | null) => void;
}

/**
 * *Check on eCourts* next to a case's CNR number (India profile, FU-47). Each site entry copies the
 * CNR number to the clipboard and opens the official eCourts case status page in a small window over
 * Verdictum, where the lawyer pastes the number and answers the site's CAPTCHA (Verdictum never gets
 * around it). Verdictum sends nothing to eCourts and cannot read the page: the lawyer brings its text
 * back with the *Send to Verdictum* bookmark, the clipboard or a paste (`EcourtsImportModal`).
 */
export function EcourtsLookup({ cnr, onImport }: EcourtsLookupProps) {
  const { t, i18n } = useTranslation('cases');

  const copy = (): void => {
    const clipboard = typeof navigator === 'undefined' ? undefined : navigator.clipboard;
    const failed = (): void => notifyWarning(i18n.t('cases:court.ecourts_copy_failed', { cnr }));
    if (!clipboard) {
      failed();
      return;
    }
    clipboard.writeText(cnr).then(() => notifySuccess(i18n.t('cases:court.ecourts_copied', { cnr })), failed);
  };

  const open = (event: MouseEvent<HTMLAnchorElement>, href: string): void => {
    copy();
    // A plain click opens the small window; a click with a modifier key keeps the browser's own choice
    // (a new tab or window).
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openEcourtsWindow(href);
    onImport?.(href);
  };

  const portal = (href: string, label: string, testId: string) => (
    <Menu.Item
      component="a"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(event: MouseEvent<HTMLAnchorElement>) => open(event, href)}
      rightSection={<IconExternalLink size={14} aria-hidden="true" />}
      data-testid={testId}
    >
      {label}
    </Menu.Item>
  );

  return (
    <Menu position="bottom-start" withinPortal shadow="md">
      <Menu.Target>
        <Button
          variant="subtle"
          size="compact-xs"
          rightSection={<IconChevronDown size={14} aria-hidden="true" />}
          data-testid="ecourts-lookup"
        >
          {t('court.ecourts_check')}
        </Button>
      </Menu.Target>
      <Menu.Dropdown maw={340}>
        <Text size="xs" c="dimmed" px="sm" py={6}>
          {t('court.ecourts_hint')}
        </Text>
        <Menu.Divider />
        {portal(ECOURTS_DISTRICT_URL, t('court.ecourts_district'), 'ecourts-district')}
        {portal(ECOURTS_HIGH_COURT_URL, t('court.ecourts_high_court'), 'ecourts-high-court')}
        {onImport && (
          <>
            <Menu.Divider />
            <Menu.Item
              leftSection={<IconClipboardText size={14} aria-hidden="true" />}
              onClick={() => onImport(null)}
              data-testid="ecourts-import"
            >
              {t('court.ecourts_import')}
            </Menu.Item>
          </>
        )}
      </Menu.Dropdown>
    </Menu>
  );
}
