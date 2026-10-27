import { ModalsProvider } from '@mantine/modals';
import { Notifications } from '@mantine/notifications';
import { QueryClientProvider } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { I18nextProvider, useTranslation } from 'react-i18next';
import { RouterProvider } from 'react-router/dom';
import { createQueryClient } from './api/queryClient';
import { AuthProvider } from './auth/AuthProvider';
import { AppMantineProvider } from './components/AppMantineProvider';
import i18n from './i18n';
import { createAppRouter } from './router';

function TranslatedModalsProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <ModalsProvider labels={{ confirm: t('actions.confirm'), cancel: t('actions.cancel') }}>
      {children}
    </ModalsProvider>
  );
}

/** Root component: providers (i18n → Mantine → React Query → modals/notifications → auth → router). */
export default function App() {
  const [queryClient] = useState(createQueryClient);
  const [router] = useState(createAppRouter);
  return (
    <I18nextProvider i18n={i18n}>
      <AppMantineProvider defaultColorScheme="light">
        <QueryClientProvider client={queryClient}>
          <TranslatedModalsProvider>
            <Notifications position="top-right" limit={4} />
            <AuthProvider>
              <RouterProvider router={router} />
            </AuthProvider>
          </TranslatedModalsProvider>
        </QueryClientProvider>
      </AppMantineProvider>
    </I18nextProvider>
  );
}
