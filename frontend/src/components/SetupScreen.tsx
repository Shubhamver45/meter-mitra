import { FormEvent, useState } from 'react';
import { resetUserData, submitSetup } from '../api';
import type { DashboardResponse, UserProfile } from '../types';

interface Props {
  userId: string;
  initialUser?: UserProfile;
  onComplete: (dashboard: DashboardResponse) => void;
  onReset: (dashboard: DashboardResponse) => void;
  onCancel?: () => void;
}

function getLocalIsoDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function SetupScreen({ userId, initialUser, onComplete, onReset, onCancel }: Props) {
  const today = getLocalIsoDate();
  const [householdName, setHouseholdName] = useState(initialUser?.householdName || 'My Home');
  const [baselineReading, setBaselineReading] = useState(
    initialUser ? String(initialUser.baselineReading) : '',
  );
  const [baselineDate, setBaselineDate] = useState(initialUser?.baselineDate || today);
  const [connectionType, setConnectionType] = useState<'SINGLE_PHASE' | 'THREE_PHASE'>(
    initialUser?.connectionType || 'SINGLE_PHASE',
  );
  const [cycleDays, setCycleDays] = useState(String(initialUser?.cycleDays || 30));
  const [email, setEmail] = useState(initialUser?.email || '');
  const [submitting, setSubmitting] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    if (!form.checkValidity()) {
      form.reportValidity();
      return;
    }

    const parsedReading = Number(baselineReading);
    if (!Number.isFinite(parsedReading) || parsedReading < 0) {
      setError('Enter a valid non-negative meter reading from your last paper bill.');
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const data = await submitSetup(userId, {
        householdName: householdName.trim() || 'My Home',
        baselineReading: parsedReading,
        baselineDate,
        connectionType,
        cycleDays: Number(cycleDays) || 30,
        email: email.trim() || undefined,
        todayDate: today,
      });
      onComplete(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save setup.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResetData() {
    setResetting(true);
    setError(null);
    try {
      const resetDash = await resetUserData(userId);
      setConfirmingReset(false);
      onReset(resetDash);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset your data.');
    } finally {
      setResetting(false);
    }
  }

  return (
    <section className="card" aria-labelledby="setup-heading">
      <h2 id="setup-heading">{initialUser ? 'Edit Setup' : '30-Second Bill Setup'}</h2>
      <p className="hint">
        Enter 3 details from your last MSEDCL paper bill so Meter Mitra knows where this month started.
        {initialUser ? ' Changing the baseline reading starts a fresh cycle and clears prior snaps.' : ''}
      </p>

      <form onSubmit={handleSubmit} noValidate>
        <div className="form-group">
          <label htmlFor="baseline-reading">
            Last Bill Meter Reading (kWh) <span aria-hidden="true">*</span>
          </label>
          <span id="reading-hint" className="hint">
            Example: 4420 or 4420.5
          </span>
          <input
            id="baseline-reading"
            name="baselineReading"
            type="text"
            inputMode="decimal"
            pattern="[0-9]+([.,][0-9]{1,2})?"
            required
            aria-describedby="reading-hint"
            value={baselineReading}
            onChange={(e) => setBaselineReading(e.target.value.replace(',', '.'))}
            enterKeyHint="next"
          />
        </div>

        <div className="form-group">
          <label htmlFor="baseline-date">
            Last Reading Date <span aria-hidden="true">*</span>
          </label>
          <input
            id="baseline-date"
            name="baselineDate"
            type="date"
            required
            value={baselineDate}
            onChange={(e) => setBaselineDate(e.target.value)}
          />
        </div>

        <fieldset>
          <legend>Connection Type (MSEDCL LT-I Residential)</legend>
          <div className="choice-row">
            <label className="choice-tile">
              <input
                type="radio"
                name="connectionType"
                value="SINGLE_PHASE"
                checked={connectionType === 'SINGLE_PHASE'}
                onChange={() => setConnectionType('SINGLE_PHASE')}
              />
              Single-Phase Home
            </label>
            <label className="choice-tile">
              <input
                type="radio"
                name="connectionType"
                value="THREE_PHASE"
                checked={connectionType === 'THREE_PHASE'}
                onChange={() => setConnectionType('THREE_PHASE')}
              />
              Three-Phase Home
            </label>
          </div>
        </fieldset>

        <div className="form-group">
          <label htmlFor="household-name">Home Label</label>
          <input
            id="household-name"
            name="householdName"
            type="text"
            value={householdName}
            onChange={(e) => setHouseholdName(e.target.value)}
            enterKeyHint="next"
          />
        </div>

        <div className="form-group">
          <label htmlFor="cycle-days">Billing Cycle Length (days)</label>
          <span id="cycle-hint" className="hint">
            MSEDCL scales slabs pro-rata if your reading cycle is not 30 days.
          </span>
          <input
            id="cycle-days"
            name="cycleDays"
            type="text"
            inputMode="numeric"
            pattern="[0-9]{1,2}"
            aria-describedby="cycle-hint"
            value={cycleDays}
            onChange={(e) => setCycleDays(e.target.value)}
          />
        </div>

        <div className="form-group">
          <label htmlFor="alert-email">Alert Email (optional, for SNS slab warnings)</label>
          <input
            id="alert-email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="family@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            enterKeyHint="done"
          />
        </div>

        {error && (
          <div className="banner banner-danger" role="alert">
            {error}
          </div>
        )}

        <div style={{ display: 'flex', gap: '0.6rem' }}>
          <button type="submit" className="btn btn-primary btn-full" disabled={submitting || resetting}>
            {submitting ? 'Saving...' : initialUser ? 'Save Setup' : 'Start Tracking'}
          </button>
          {onCancel && (
            <button type="button" className="btn btn-secondary" onClick={onCancel}>
              Cancel
            </button>
          )}
        </div>
      </form>

      {initialUser && (
        <div style={{ marginTop: '1.1rem', paddingTop: '0.9rem', borderTop: '1px solid var(--border)' }}>
          {!confirmingReset ? (
            <button
              type="button"
              className="btn btn-danger btn-full"
              onClick={() => setConfirmingReset(true)}
            >
              Reset my data
            </button>
          ) : (
            <div className="banner banner-danger" style={{ margin: 0 }}>
              <p style={{ margin: '0 0 0.6rem' }}>
                This deletes your setup and all snapped meter readings for this profile.
              </p>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={resetting}
                  onClick={handleResetData}
                >
                  {resetting ? 'Resetting...' : 'Confirm reset'}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={resetting}
                  onClick={() => setConfirmingReset(false)}
                >
                  Keep data
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
