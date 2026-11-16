import { Alert, Button, Card, Group, Skeleton, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconAlertTriangle, IconLink, IconRss } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useCreateHearingFeed, useHearingFeed, useRevokeHearingFeed } from '../../api/hearings';
import { ConfirmButton } from '../../components/ConfirmButton';
import { CopyTextButton } from '../../components/CopyTextButton';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { useFormatters } from '../../i18n/format';

/**
 * *Subscribe in your calendar app* on the Calendar page (India profile, FU-48): one private link
 * per user that Google Calendar, Outlook or a phone fetches by itself, so hearings added or moved in
 * Verdictum reach it without a new download. The link is shown once, right after it is made (only
 * its hash is stored); it can be replaced (the old one stops working) and revoked. Whoever holds it
 * sees the case titles of the user's upcoming hearings without signing in, which the card says.
 */
export function CalendarFeedCard() {
  const { t, i18n } = useTranslation('cases');
  const format = useFormatters();
  const status = useHearingFeed();
  const create = useCreateHearingFeed();
  const revoke = useRevokeHearingFeed();
  // The link just made: kept in this component only, never in a query cache, and gone once dismissed.
  const [shownUrl, setShownUrl] = useState<string | null>(null);

  const makeLink = async (): Promise<void> => {
    const created = await create.mutateAsync();
    setShownUrl(created.url);
    create.reset();
  };

  const revokeLink = async (): Promise<void> => {
    await revoke.mutateAsync();
    setShownUrl(null);
    notifySuccess(i18n.t('cases:calendar.feed.revoked'));
  };

  const active = status.data?.active === true;

  return (
    <Card data-testid="calendar-feed-card" component="section" aria-labelledby="calendar-feed-title">
      <Stack gap="md">
        <Group gap="xs" wrap="nowrap">
          <IconRss size={20} aria-hidden="true" />
          <Title order={2} size="h4" id="calendar-feed-title">
            {t('calendar.feed.title')}
          </Title>
        </Group>
        <Text size="sm" c="dimmed" maw={760}>
          {t('calendar.feed.intro')}
        </Text>

        {shownUrl && (
          <Alert
            color="orange"
            variant="light"
            icon={<IconAlertTriangle size={18} />}
            title={t('calendar.feed.shown_title')}
            data-testid="calendar-feed-new-link"
          >
            <Stack gap="sm">
              <Text size="sm">{t('calendar.feed.warning')}</Text>
              <Group gap="xs" wrap="nowrap" align="flex-end">
                <TextInput
                  label={t('calendar.feed.link_label')}
                  value={shownUrl}
                  readOnly
                  onFocus={(event) => event.currentTarget.select()}
                  style={{ flex: 1, minWidth: 0 }}
                  data-testid="calendar-feed-url"
                />
                <CopyTextButton value={shownUrl} label={t('calendar.feed.copy')} />
              </Group>
              <Text size="xs" c="dimmed">
                {t('calendar.feed.how_to')}
              </Text>
              <Group justify="flex-end">
                <Button variant="default" size="xs" onClick={() => setShownUrl(null)}>
                  {t('calendar.feed.done')}
                </Button>
              </Group>
            </Stack>
          </Alert>
        )}

        {status.isError ? (
          <ErrorAlert error={status.error} onRetry={() => void status.refetch()} />
        ) : !status.data ? (
          <Skeleton height={36} />
        ) : active ? (
          <Stack gap="sm" data-testid="calendar-feed-active">
            <Text size="sm">
              {t('calendar.feed.active_since', {
                date: status.data.created_at ? format.dateTime(status.data.created_at) : '',
              })}{' '}
              {status.data.last_used_at
                ? t('calendar.feed.last_used', { date: format.dateTime(status.data.last_used_at) })
                : t('calendar.feed.never_used')}
            </Text>
            <Group gap="sm">
              <ConfirmButton
                variant="light"
                leftSection={<IconLink size={16} aria-hidden="true" />}
                confirmTitle={t('calendar.feed.replace_title')}
                confirmMessage={t('calendar.feed.replace_message')}
                confirmLabel={t('calendar.feed.replace')}
                onConfirm={makeLink}
              >
                {t('calendar.feed.replace')}
              </ConfirmButton>
              <ConfirmButton
                variant="subtle"
                color="red"
                danger
                confirmTitle={t('calendar.feed.revoke_title')}
                confirmMessage={t('calendar.feed.revoke_message')}
                confirmLabel={t('calendar.feed.revoke')}
                onConfirm={revokeLink}
              >
                {t('calendar.feed.revoke')}
              </ConfirmButton>
            </Group>
          </Stack>
        ) : (
          <Group>
            <Button
              variant="light"
              leftSection={<IconLink size={16} aria-hidden="true" />}
              loading={create.isPending}
              onClick={() => void makeLink().catch(() => undefined)}
            >
              {t('calendar.feed.create')}
            </Button>
          </Group>
        )}
        {!active && <ErrorAlert error={create.error} />}
      </Stack>
    </Card>
  );
}
