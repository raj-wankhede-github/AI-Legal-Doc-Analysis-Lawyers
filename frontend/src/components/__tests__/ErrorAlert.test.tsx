import { act, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import i18n, { setLanguage } from '../../i18n';
import { renderWithProviders } from '../../test/utils';
import { ConfirmButton } from '../ConfirmButton';
import { ErrorAlert } from '../ErrorAlert';
import { useNotifyError } from '../notify';

describe('ErrorAlert', () => {
  it('renders nothing without an error', () => {
    const { container } = renderWithProviders(<ErrorAlert error={null} />);
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });

  it('translates API error codes and shows the request id', async () => {
    renderWithProviders(
      <ErrorAlert error={new ApiError({ status: 402, code: 'ai_budget_exceeded', requestId: 'req-9' })} />,
    );
    expect(await screen.findByText(/havi MI-költségkerete elfogyott/)).toBeInTheDocument();
    expect(screen.getByText('Hivatkozási azonosító: req-9')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveAttribute('data-error-code', 'ai_budget_exceeded');
  });

  it('names the most accounts one browser may hold (409 account_limit_reached), from the server or the default', async () => {
    const { unmount } = renderWithProviders(
      <ErrorAlert
        error={new ApiError({ status: 409, code: 'account_limit_reached', details: { max_accounts: 4 } })}
      />,
    );
    expect(await screen.findByText(/Ebben a böngészőben már 4 fiókkal van bejelentkezve/)).toBeInTheDocument();
    unmount();
    renderWithProviders(
      <ErrorAlert
        error={new ApiError({ status: 409, code: 'account_limit_reached', details: { max_accounts: '<b>9</b>' } })}
      />,
    );
    expect(await screen.findByText(/Ebben a böngészőben már 3 fiókkal van bejelentkezve/)).toBeInTheDocument();
  });

  it('explains 409 account_changed', async () => {
    renderWithProviders(<ErrorAlert error={new ApiError({ status: 409, code: 'account_changed' })} />);
    expect(await screen.findByText(/Ez a böngésző időközben másik fiókra váltott/)).toBeInTheDocument();
  });

  it('lists password policy reasons for weak_password', async () => {
    renderWithProviders(
      <ErrorAlert
        error={
          new ApiError({
            status: 422,
            code: 'weak_password',
            details: { field: 'password', reasons: ['password_too_common', 'password_contains_email', 'evil.key'] },
          })
        }
      />,
    );
    expect(await screen.findByText('A jelszó nem felel meg a jelszóházirendnek.')).toBeInTheDocument();
    expect(screen.getByText('Ez a jelszó túl gyakori, könnyen kitalálható.')).toBeInTheDocument();
    expect(screen.getByText(/nem tartalmazhatja az e-mail-címét/)).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
  });

  it('gives the Retry-After wait in minutes or hours, not raw seconds', async () => {
    renderWithProviders(
      <>
        <ErrorAlert error={new ApiError({ status: 429, code: 'too_many_attempts', retryAfterSeconds: 896 })} />
        <ErrorAlert error={new ApiError({ status: 429, code: 'rate_limited', retryAfterSeconds: 14400 })} />
      </>,
    );
    expect(await screen.findByText('Próbálja újra 15 perc múlva.')).toBeInTheDocument();
    expect(screen.getByText('Próbálja újra 4 óra múlva.')).toBeInTheDocument();
    expect(screen.queryByText(/másodperc/)).not.toBeInTheDocument();
    await act(() => i18n.changeLanguage('en'));
    expect(await screen.findByText('Please try again in 15 minutes.')).toBeInTheDocument();
    expect(screen.getByText('Please try again in 4 hours.')).toBeInTheDocument();
    await act(() => setLanguage('hi'));
    expect(await screen.findByText('कृपया 15 मिनट बाद पुनः प्रयास करें।')).toBeInTheDocument();
  });

  it('names invalid fields for validation errors', async () => {
    renderWithProviders(
      <ErrorAlert
        error={new ApiError({ status: 422, code: 'validation_error', details: { fields: { title: ['x'], case_type: ['y'] } } })}
      />,
    );
    expect(await screen.findByText('Ellenőrizze a következő mezőket: title, case_type')).toBeInTheDocument();
  });

  it('falls back to the generic message for unknown codes and non-API errors', async () => {
    renderWithProviders(
      <>
        <ErrorAlert error={new ApiError({ status: 418, code: 'brand_new_code' })} />
        <ErrorAlert error={new Error('boom: secret internals')} />
      </>,
    );
    expect(await screen.findAllByText('Ismeretlen hiba történt.')).toHaveLength(2);
    expect(screen.queryByText(/secret internals/)).not.toBeInTheDocument();
  });

  it('offers a retry button', async () => {
    const onRetry = vi.fn();
    const { user } = renderWithProviders(
      <ErrorAlert error={new ApiError({ status: 0, code: 'network_error' })} onRetry={onRetry} />,
    );
    await user.click(await screen.findByRole('button', { name: 'Újrapróbálás' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe('useNotifyError', () => {
  function Trigger() {
    const notifyError = useNotifyError();
    return (
      <button type="button" onClick={() => notifyError(new ApiError({ status: 403, code: 'forbidden' }))}>
        trigger
      </button>
    );
  }

  it('shows a translated error notification', async () => {
    const { user } = renderWithProviders(<Trigger />);
    await user.click(await screen.findByRole('button', { name: 'trigger' }));
    expect(await screen.findByText('Nincs jogosultsága ehhez a művelethez.')).toBeInTheDocument();
    expect(screen.getByText('Hiba történt')).toBeInTheDocument();
  });

  it('uses the language active at call time', async () => {
    const { user } = renderWithProviders(<Trigger />);
    const button = await screen.findByRole('button', { name: 'trigger' });
    await act(async () => {
      await i18n.changeLanguage('en');
    });
    await user.click(button);
    expect(await screen.findByText('You do not have permission to perform this action.')).toBeInTheDocument();
  });
});

describe('ConfirmButton', () => {
  it('runs the action only after confirmation', async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const { user } = renderWithProviders(
      <ConfirmButton onConfirm={onConfirm} danger confirmMessage="A dokumentum véglegesen törlődik.">
        Törlés
      </ConfirmButton>,
    );
    await user.click(await screen.findByRole('button', { name: 'Törlés' }));
    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByText('A dokumentum véglegesen törlődik.')).toBeInTheDocument();
    expect(screen.getByText('Ez a művelet nem vonható vissza.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Megerősítés' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('keeps the dialog open and shows the translated error when the action fails', async () => {
    const onConfirm = vi.fn().mockRejectedValue(new ApiError({ status: 409, code: 'last_owner' }));
    const { user } = renderWithProviders(<ConfirmButton onConfirm={onConfirm}>Eltávolítás</ConfirmButton>);
    await user.click(await screen.findByRole('button', { name: 'Eltávolítás' }));
    await user.click(screen.getByRole('button', { name: 'Megerősítés' }));
    expect(await screen.findByText('Az ügynek legalább egy tulajdonossal kell rendelkeznie.')).toBeInTheDocument();
  });

  it('cancels without running the action', async () => {
    const onConfirm = vi.fn();
    const { user } = renderWithProviders(<ConfirmButton onConfirm={onConfirm}>Archiválás</ConfirmButton>);
    await user.click(await screen.findByRole('button', { name: 'Archiválás' }));
    await user.click(screen.getByRole('button', { name: 'Mégse' }));
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
