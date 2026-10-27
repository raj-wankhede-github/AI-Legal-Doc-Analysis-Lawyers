import { MantineProvider, type MantineProviderProps } from '@mantine/core';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { cssVariablesResolver, localizedTheme } from '../theme';

export type AppMantineProviderProps = Omit<MantineProviderProps, 'theme' | 'cssVariablesResolver'>;

/**
 * `MantineProvider` with the Verdictum theme in the current UI language ({@link localizedTheme}:
 * close buttons, password toggles and pagination controls named in that language) and the
 * contrast-safe `dimmed` colour. Used by the app and by the test providers, so both render the
 * same. Must sit inside the `I18nextProvider`.
 */
export function AppMantineProvider({ children, ...props }: AppMantineProviderProps) {
  const { t } = useTranslation();
  // `t` changes with the language, so the theme is rebuilt only on a language switch.
  const theme = useMemo(() => localizedTheme(t), [t]);
  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} {...props}>
      {children}
    </MantineProvider>
  );
}
