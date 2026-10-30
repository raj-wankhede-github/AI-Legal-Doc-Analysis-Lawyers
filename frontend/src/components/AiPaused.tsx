import { Alert, Button, Tooltip, type ButtonProps } from '@mantine/core';
import { IconPlayerPause } from '@tabler/icons-react';
import type { ComponentPropsWithoutRef, MouseEvent } from 'react';
import { useAiPaused } from './useAiPaused';

/** Notice where AI work is started, shown while the firm's AI budget is used up (nothing otherwise). */
export function AiPausedNotice() {
  const paused = useAiPaused();
  if (paused === null) return null;
  return (
    <Alert role="note" color="orange" variant="light" icon={<IconPlayerPause size={18} />} data-testid="ai-paused-notice">
      {paused}
    </Alert>
  );
}

export type AiButtonProps = ButtonProps & Omit<ComponentPropsWithoutRef<'button'>, keyof ButtonProps>;

/**
 * A button that starts AI work (Send question, Run analysis, Generate draft, Start revision). While the firm's AI
 * budget is used up it stays visible but disabled, with the notice text as its tooltip. It is marked
 * `data-disabled` and `aria-disabled` instead of `disabled`, because a disabled button gets no mouse events and its
 * tooltip would never open (Mantine's advice); clicks are swallowed, so it neither submits its form nor calls
 * `onClick`, and it stays focusable, so the tooltip also opens on keyboard focus (and on touch). The forms check
 * {@link useAiPaused} as well, for submits that do not come from the button (Ctrl + Enter).
 */
export function AiButton({ onClick, disabled, ...props }: AiButtonProps) {
  const paused = useAiPaused();
  if (paused === null) return <Button {...props} disabled={disabled} onClick={onClick} />;
  return (
    <Tooltip label={paused} multiline maw={320} withArrow events={{ hover: true, focus: true, touch: true }}>
      <Button
        {...props}
        data-disabled
        aria-disabled
        data-ai-paused
        onClick={(event: MouseEvent<HTMLButtonElement>) => event.preventDefault()}
      />
    </Tooltip>
  );
}
