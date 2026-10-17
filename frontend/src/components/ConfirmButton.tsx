import { Button, type ButtonProps, Group, Modal, Stack, Text } from '@mantine/core';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ErrorAlert } from './ErrorAlert';

export interface ConfirmButtonProps extends Omit<ButtonProps, 'children' | 'onClick'> {
  children: ReactNode;
  /** Runs after the user confirms. A rejected promise keeps the dialog open and shows the error. */
  onConfirm: () => unknown;
  confirmTitle?: ReactNode;
  confirmMessage?: ReactNode;
  confirmLabel?: ReactNode;
  cancelLabel?: ReactNode;
  /** Red styling + "cannot be undone" note for destructive actions. */
  danger?: boolean;
  disabled?: boolean;
  type?: 'button' | 'submit';
  'aria-label'?: string;
}

/** Button that asks for confirmation in a modal before running `onConfirm`. */
export function ConfirmButton({
  children,
  onConfirm,
  confirmTitle,
  confirmMessage,
  confirmLabel,
  cancelLabel,
  danger = false,
  color,
  type = 'button',
  ...buttonProps
}: ConfirmButtonProps) {
  const { t } = useTranslation();
  const [opened, setOpened] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const close = (): void => {
    if (busy) return;
    setOpened(false);
    setError(null);
  };

  const confirm = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      setOpened(false);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        {...buttonProps}
        type={type}
        color={color ?? (danger ? 'red' : undefined)}
        onClick={() => setOpened(true)}
      >
        {children}
      </Button>
      <Modal opened={opened} onClose={close} title={confirmTitle ?? t('confirm.title')} closeOnClickOutside={!busy}>
        <Stack gap="md">
          {confirmMessage && (typeof confirmMessage === 'string' ? <Text size="sm">{confirmMessage}</Text> : confirmMessage)}
          {danger && (
            <Text size="sm" c="red.7" fw={500}>
              {t('confirm.irreversible')}
            </Text>
          )}
          <ErrorAlert error={error} />
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={close} disabled={busy}>
              {cancelLabel ?? t('actions.cancel')}
            </Button>
            <Button color={color ?? (danger ? 'red' : undefined)} loading={busy} onClick={() => void confirm()}>
              {confirmLabel ?? t('actions.confirm')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
