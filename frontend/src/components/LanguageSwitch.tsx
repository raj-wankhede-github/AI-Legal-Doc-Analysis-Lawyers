import {
  Badge,
  Group,
  Select,
  Text,
  Tooltip,
  useMantineTheme,
  type ComboboxItem,
  type MantineSize,
  type SelectProps,
} from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconCheck, IconWorld } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useUpdateMe } from '../api/auth';
import { DEFAULT_LANGUAGE, isLocale, rememberSignInLanguage, setLanguage } from '../i18n';
import { LANGUAGE_CHOICES } from '../i18n/languages';
import { notifyWarning } from './notify';

export interface LanguageSwitchProps {
  /** Also save the choice to the user's account (`PATCH /api/auth/me`). */
  persist?: boolean;
  size?: MantineSize;
}

/** Languages whose translation is machine-made and awaits native review ("MT" badge). */
const MACHINE_TRANSLATED = new Set<string>(
  LANGUAGE_CHOICES.flatMap(({ value, review }) => (review === 'machine' ? [value] : [])),
);

/**
 * Language dropdown (globe icon + current language). Every listed language switches the UI and
 * is remembered on this device; Hindi and Marathi load their translation first (a separate chunk,
 * see `ensureLanguageLoaded`) and carry an "MT" badge: machine translation, native review pending
 * (tooltip). With `persist` the choice is also saved to the account, after the new language is
 * shown, so a failed save warns in that language. Without it (sign-in pages) the choice is
 * remembered for this tab and saved to the account after sign-in.
 *
 * The closed control shows the native name only (English, Magyar, हिन्दी, मराठी); on phone-width
 * screens the language code (EN / HU / HI / MR) to keep the header compact. The open list always
 * shows the full names.
 */
export function LanguageSwitch({ persist = false, size = 'xs' }: LanguageSwitchProps) {
  const { t, i18n } = useTranslation();
  const updateMe = useUpdateMe();
  const theme = useMantineTheme();
  const narrow = useMediaQuery(`(max-width: ${theme.breakpoints.xs})`);
  const language = isLocale(i18n.resolvedLanguage) ? i18n.resolvedLanguage : DEFAULT_LANGUAGE;

  const change = async (value: string | null): Promise<void> => {
    if (!isLocale(value) || value === language) return;
    if (!persist) {
      // Sign-in pages: saved to the account after sign-in instead of being overridden (AuthProvider).
      rememberSignInLanguage(value);
    }
    await setLanguage(value);
    if (persist) {
      updateMe.mutate(
        { locale: value },
        // `i18n.t` (not the render-time `t`) so the warning uses the newly selected language.
        { onError: () => notifyWarning(i18n.t('common:language_save_failed')) },
      );
    }
  };

  const data: ComboboxItem[] = LANGUAGE_CHOICES.map(({ value, nativeName }) => ({
    value,
    label: narrow ? value.toUpperCase() : nativeName,
  }));

  const renderOption: SelectProps['renderOption'] = ({ option, checked }) => (
    <Group gap="md" wrap="nowrap" justify="space-between" w="100%">
      <Text component="span" size="sm" lang={option.value}>
        {t(`languages.${option.value}`)}
      </Text>
      {(MACHINE_TRANSLATED.has(option.value) || checked) && (
        <Group gap={6} wrap="nowrap">
          {MACHINE_TRANSLATED.has(option.value) && (
            <Tooltip label={t('languages_review_hint')}>
              <Badge size="xs" variant="light" color="gray" tt="none" data-testid="language-review-badge">
                {t('languages_review_badge')}
              </Badge>
            </Tooltip>
          )}
          {checked && <IconCheck size={14} aria-hidden="true" />}
        </Group>
      )}
    </Group>
  );

  return (
    <Select
      size={size}
      w={narrow ? 84 : 140}
      data={data}
      value={language}
      onChange={(value) => void change(value)}
      allowDeselect={false}
      aria-label={t('nav.language')}
      data-testid="language-switch"
      leftSection={<IconWorld size={14} aria-hidden="true" />}
      leftSectionPointerEvents="none"
      renderOption={renderOption}
      withScrollArea={false}
      comboboxProps={{ position: 'bottom-end', width: 'max-content', shadow: 'md' }}
    />
  );
}
