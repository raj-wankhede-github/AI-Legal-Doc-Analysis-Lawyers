import { Button, Menu, Text } from '@mantine/core';
import { IconChevronDown, IconExternalLink } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { notifySuccess, notifyWarning } from '../../components/notify';

/**
 * The official eCourts case status services (India). District and taluka courts are searched on
 * the eCourts services portal, High Courts on their own portal; both search by CNR number.
 */
export const ECOURTS_DISTRICT_URL = 'https://services.ecourts.gov.in/';
export const ECOURTS_HIGH_COURT_URL = 'https://hcservices.ecourts.gov.in/';

/**
 * *Check on eCourts* next to a case's CNR number (India profile, FU-47): a manual lookup aid. Each
 * entry copies the CNR number to the clipboard and opens the official eCourts case status page in a
 * new tab, where the lawyer pastes the number and answers the site's CAPTCHA. Verdictum sends
 * nothing to eCourts and reads nothing back: there is no public eCourts interface for third parties,
 * so nothing is fetched or filled in automatically.
 */
export function EcourtsLookup({ cnr }: { cnr: string }) {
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

  const portal = (href: string, label: string, testId: string) => (
    <Menu.Item
      component="a"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      onClick={copy}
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
      </Menu.Dropdown>
    </Menu>
  );
}
