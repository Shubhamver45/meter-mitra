import { FormEvent, useState } from 'react';
import { loginAccount, registerAccount } from '../api';
import type { AccountInfo, MeterSummary } from '../types';

interface Props {
  onAuthenticated: (result: { account: AccountInfo; meters: MeterSummary[] }) => void;
  onTryDemo: () => void;
  demoLoading?: boolean;
}

export function AuthScreen({ onAuthenticated, onTryDemo, demoLoading }: Props) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [identifier, setIdentifier] = useState('');
  const [pin, setPin] = useState('');
  const [showPin, setShowPin] = useState(false);
  const [displayName, setDisplayName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    if (!form.checkValidity()) {
      form.reportValidity();
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const res =
        mode === 'register'
          ? await registerAccount({
              identifier: identifier.trim(),
              pin: pin.trim(),
              displayName: displayName.trim() || 'Meter Mitra User',
            })
          : await loginAccount({
              identifier: identifier.trim(),
              pin: pin.trim(),
            });
      onAuthenticated({ account: res.account, meters: res.meters });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="card" aria-labelledby="auth-heading">
      <h2 id="auth-heading">
        {mode === 'login' ? 'Sign In to Your Meters' : 'Create Your Meter Mitra Account'}
      </h2>
      <p className="auth-steps">
        <span>1. Snap your meter&apos;s kWh screen</span>{' '}
        <span>2. We forecast your month</span>{' '}
        <span>3. Get a warning before the slab</span>
      </p>

      <div style={{ marginBottom: '1rem' }}>
        <button
          type="button"
          className="btn btn-primary btn-hero btn-full"
          disabled={submitting || demoLoading}
          onClick={onTryDemo}
        >
          {demoLoading ? 'Loading sample...' : 'Try demo'}
        </button>
      </div>

      <div className="auth-divider">
        <span>or sign in with your account</span>
      </div>

      <div className="auth-tabs" role="tablist" aria-label="Account mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'login'}
          className={`btn btn-sm ${mode === 'login' ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => {
            setMode('login');
            setError(null);
          }}
        >
          Sign In
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          className={`btn btn-sm ${mode === 'register' ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => {
            setMode('register');
            setError(null);
          }}
        >
          Create Account
        </button>
      </div>

      <form onSubmit={handleSubmit} noValidate>
        {mode === 'register' && (
          <div className="form-group">
            <label htmlFor="auth-name">Your Name</label>
            <input
              id="auth-name"
              name="displayName"
              type="text"
              autoComplete="name"
              placeholder="e.g. Shubham"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              enterKeyHint="next"
            />
          </div>
        )}

        <div className="form-group">
          <label htmlFor="auth-identifier">
            Email or 10-digit Mobile <span aria-hidden="true">*</span>
          </label>
          <input
            id="auth-identifier"
            name="identifier"
            type="text"
            autoComplete="username"
            autoCorrect="off"
            autoCapitalize="none"
            spellCheck={false}
            required
            placeholder="you@example.com or 9876543210"
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            enterKeyHint="next"
          />
        </div>

        <div className="form-group">
          <label htmlFor="auth-pin">
            4 to 6 Digit PIN <span aria-hidden="true">*</span>
          </label>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <input
              id="auth-pin"
              name="pin"
              type={showPin ? 'text' : 'password'}
              inputMode="numeric"
              pattern="\d{4,6}"
              minLength={4}
              maxLength={6}
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              required
              placeholder="••••"
              value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 6))}
              enterKeyHint="done"
            />
            <button
              type="button"
              className="btn btn-secondary"
              aria-pressed={showPin}
              onClick={() => setShowPin((v) => !v)}
            >
              {showPin ? 'Hide' : 'Show'}
            </button>
          </div>
        </div>

        {error && (
          <div className="banner banner-danger" role="alert">
            {error}
          </div>
        )}

        <button type="submit" className="btn btn-secondary btn-full" disabled={submitting || demoLoading}>
          {submitting
            ? 'Please wait...'
            : mode === 'register'
              ? 'Create Account & Continue'
              : 'Sign In'}
        </button>
      </form>
    </section>
  );
}
