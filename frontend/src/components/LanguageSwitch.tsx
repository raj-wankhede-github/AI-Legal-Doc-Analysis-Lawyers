import { SegmentedControl, type MantineSize } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { useUpdateMe } from '../api/auth';
import { isLocale, setLanguage } from '../i18n';
import { notifyWarning } from './notify';

export interface LanguageSwitchProps {
  /** Also save the choice to the user's account (`PATCH /api/auth/me`). */
  persist?: boolean;
  size?: MantineSize;
}

/** HU / EN switch. The UI changes immediately; persistence failures only show a warning. */
export function LanguageSwitch({ persist = false, size = 'xs' }: LanguageSwitchProps) {
  const { t, i18n } = useTranslation();
  const updateMe = useUpdateMe();
  const language = isLocale(i18n.resolvedLanguage) ? i18n.resolvedLanguage : 'hu';

  const change = (value: string): void => {
    if (!isLocale(value) || value === language) return;
    void setLanguage(value);
    if (persist) {
      updateMe.mutate(
        { locale: value },
        // `i18n.t` (not the render-time `t`) so the warning uses the newly selected language.
        { onError: () => notifyWarning(i18n.t('common:language_save_failed')) },
      );
    }
  };

  return (
    <SegmentedControl
      size={size}
      value={language}
      onChange={change}
      aria-label={t('nav.language')}
      data={[
        { value: 'hu', label: <span title={t('languages.hu')}>HU</span> },
        { value: 'en', label: <span title={t('languages.en')}>EN</span> },
      ]}
    />
  );
}
