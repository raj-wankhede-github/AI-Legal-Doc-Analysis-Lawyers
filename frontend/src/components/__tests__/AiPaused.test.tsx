import { act, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { setLanguage } from '../../i18n';
import { makeFirm, makeIndiaFirm, makeMe } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import { AiButton, AiPausedNotice } from '../AiPaused';

const PAUSED_HU = 'Az MI-funkciók szünetelnek, amíg egy adminisztrátor meg nem emeli az iroda MI-költségkeretét.';
const PAUSED_EN = "AI features are paused until an administrator raises the firm's AI budget.";

const usedUp = () => makeMe({ firm: makeFirm({ ai_available: false }) });

function Form({ onSubmit, onClick }: { onSubmit: () => void; onClick: () => void }) {
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <AiPausedNotice />
      <AiButton type="submit" onClick={onClick} data-testid="ai-action">
        Indítás
      </AiButton>
    </form>
  );
}

describe('AiPausedNotice and AiButton', () => {
  it('show nothing special while the firm may use AI', async () => {
    const onSubmit = vi.fn();
    const onClick = vi.fn();
    const { user } = renderWithProviders(<Form onSubmit={onSubmit} onClick={onClick} />, { me: makeMe() });
    const button = screen.getByRole('button', { name: 'Indítás' });
    expect(screen.queryByTestId('ai-paused-notice')).not.toBeInTheDocument();
    expect(button).not.toHaveAttribute('aria-disabled');
    expect(button).not.toHaveAttribute('data-ai-paused');
    await user.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it('keep the normal disabled state of the button while AI is available', () => {
    renderWithProviders(
      <AiButton disabled data-testid="ai-action">
        Indítás
      </AiButton>,
      { me: makeMe() },
    );
    expect(screen.getByRole('button', { name: 'Indítás' })).toBeDisabled();
  });

  it('show the notice and disable the button, with the same text as its tooltip, once the budget is used up', async () => {
    const onSubmit = vi.fn();
    const onClick = vi.fn();
    const { user } = renderWithProviders(<Form onSubmit={onSubmit} onClick={onClick} />, { me: usedUp() });
    expect(screen.getByTestId('ai-paused-notice')).toHaveTextContent(PAUSED_HU);
    expect(screen.getByRole('note')).toBe(screen.getByTestId('ai-paused-notice'));
    const button = screen.getByRole('button', { name: 'Indítás' });
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(button).toHaveAttribute('data-disabled', 'true');

    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();

    await user.hover(button);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(PAUSED_HU);
  });

  it('opens the tooltip from the keyboard too, and Enter on the focused button sends nothing', async () => {
    const onSubmit = vi.fn();
    const { user } = renderWithProviders(<Form onSubmit={onSubmit} onClick={() => {}} />, { me: usedUp() });
    await user.tab();
    expect(screen.getByRole('button', { name: 'Indítás' })).toHaveFocus();
    expect(await screen.findByRole('tooltip')).toHaveTextContent(PAUSED_HU);
    await user.keyboard('{Enter}');
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('even when the caller disables the button for another reason, the paused button keeps its tooltip', async () => {
    const { user } = renderWithProviders(
      <AiButton disabled data-testid="ai-action">
        Indítás
      </AiButton>,
      { me: usedUp() },
    );
    const button = screen.getByRole('button', { name: 'Indítás' });
    expect(button).not.toBeDisabled(); // a disabled button would get no mouse events, so no tooltip
    expect(button).toHaveAttribute('aria-disabled', 'true');
    await user.hover(button);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(PAUSED_HU);
  });

  it('speaks the interface language', async () => {
    renderWithProviders(<AiPausedNotice />, { me: makeMe({ locale: 'en', firm: makeIndiaFirm({ ai_available: false }) }) });
    await act(async () => {
      await setLanguage('en');
    });
    expect(screen.getByTestId('ai-paused-notice')).toHaveTextContent(PAUSED_EN);
  });

  it('treat a signed-out or loading state as available', () => {
    renderWithProviders(<AiPausedNotice />, { me: null });
    expect(screen.queryByTestId('ai-paused-notice')).not.toBeInTheDocument();
  });
});
