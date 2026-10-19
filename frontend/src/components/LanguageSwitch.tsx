import {
  Badge,
  Group,
  Select,
  Text,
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

/**
 * Language dropdown (globe icon + current language). English and Magyar switch the UI
 * immediately and are remembered on this device; Hindi and Marathi are listed greyed out as
 * "coming soon" and cannot be chosen by mouse or keyboard (Mantine skips and ignores disabled
 * options, and anything that is not a UI locale is dropped here as well). With `persist` the
 * choice is also saved to the account; a failed save only shows a warning. Without it (sign-in
 * pages) the choice is remembered for this tab and saved to the account after sign-in.
 *
 * On phone-width screens the closed control shows the language code (EN / HU) to keep the
 * header compact; the open list always shows the full names.
 */
export function LanguageSwitch({ persist = false, size = 'xs' }: LanguageSwitchProps) {
  const { t, i18n } = useTranslation();
  const updateMe = useUpdateMe();
  const theme = useMantineTheme();
  const narrow = useMediaQuery(`(max-width: ${theme.breakpoints.xs})`);
  const language = isLocale(i18n.resolvedLanguage) ? i18n.resolvedLanguage : DEFAULT_LANGUAGE;

  const change = (value: string | null): void => {
    if (!isLocale(value) || value === language) return;
    void setLanguage(value);
    if (persist) {
      updateMe.mutate(
        { locale: value },
        // `i18n.t` (not the render-time `t`) so the warning uses the newly selected language.
        { onError: () => notifyWarning(i18n.t('common:language_save_failed')) },
      );
    } else {
      // Sign-in pages: saved to the account after sign-in instead of being overridden (AuthProvider).
      rememberSignInLanguage(value);
    }
  };

  const data: ComboboxItem[] = LANGUAGE_CHOICES.map(({ value, available }) => ({
    value,
    label: narrow ? value.toUpperCase() : t(`languages.${value}`),
    disabled: !available,
  }));

  const renderOption: SelectProps['renderOption'] = ({ option, checked }) => (
    <Group gap="md" wrap="nowrap" justify="space-between" w="100%">
      <Text component="span" size="sm" lang={option.value} c={option.disabled ? 'dimmed' : undefined}>
        {t(`languages.${option.value}`)}
      </Text>
      {option.disabled ? (
        <Badge size="xs" variant="light" color="gray" tt="none">
          {t('languages.coming_soon')}
        </Badge>
      ) : (
        checked && <IconCheck size={14} aria-hidden="true" />
      )}
    </Group>
  );

  return (
    <Select
      size={size}
      w={narrow ? 84 : 124}
      data={data}
      value={language}
      onChange={change}
      allowDeselect={false}
      aria-label={t('nav.language')}
      data-testid="language-switch"
      leftSection={<IconWorld size={14} aria-hidden="true" />}
      leftSectionPointerEvents="none"
      renderOption={renderOption}
      withScrollArea={false}
      classNames={{ option: 'vd-language-option' }}
      comboboxProps={{ position: 'bottom-end', width: 'max-content', shadow: 'md' }}
    />
  );
}
