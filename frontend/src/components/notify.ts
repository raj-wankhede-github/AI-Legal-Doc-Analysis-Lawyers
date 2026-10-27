/** Notification helpers with consistent styling and translated API errors. */
import { notifications } from '@mantine/notifications';
import { IconAlertCircle, IconCheck } from '@tabler/icons-react';
import { createElement, useCallback, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { describeError } from './errorMessages';

export function notifySuccess(message: ReactNode, title?: ReactNode): void {
  notifications.show({
    color: 'teal',
    icon: createElement(IconCheck, { size: 18 }),
    title,
    message,
  });
}

export function notifyWarning(message: ReactNode, title?: ReactNode): void {
  notifications.show({
    color: 'orange',
    icon: createElement(IconAlertCircle, { size: 18 }),
    title,
    message,
    autoClose: 8_000,
  });
}

/**
 * Returns `(error, title?) => void` that shows a red notification with the translated error.
 * Uses `i18n.t` at call time so async callbacks started before a language switch still
 * notify in the current language.
 */
export function useNotifyError(): (error: unknown, title?: ReactNode) => void {
  const { i18n } = useTranslation();
  return useCallback(
    (error: unknown, title?: ReactNode) => {
      const t = i18n.getFixedT(i18n.language);
      const description = describeError(error, t, i18n.language);
      notifications.show({
        color: 'red',
        icon: createElement(IconAlertCircle, { size: 18 }),
        title: title ?? t('errors:alert.title'),
        message: description.message,
        autoClose: 10_000,
      });
    },
    [i18n],
  );
}
