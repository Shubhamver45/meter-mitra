import { FormEvent, useState } from 'react';
import { resetMeterData, submitSetup } from '../api';
import type { DashboardResponse, MeterSummary, UserProfile } from '../types';

interface Props {
  initialUser?: UserProfile;
  existingMeters?: MeterSummary[];
  onComplete: (dashboard: DashboardResponse) => void;
  onReset: (dashboard: DashboardResponse) => void;
  onCancel?: () => void;
}

function normalizeLabel(label: string): string {
  return label.trim().toLowerCase().replace(/\s+/g, ' ');
}

function nextSuggestedLabel(
  baseLabel: string,
  existingMeters: MeterSummary[] = [],
  currentMeterId?: string,
): string {
  const otherLabels = new Map<string, string>();
  for (const m of existingMeters) {
    if (m.meterId !== currentMeterId && m.householdName) {
      otherLabels.set(normalizeLabel(m.householdName), m.householdName.trim());
    }
  }
  const normalizedBase = normalizeLabel(baseLabel);
  if (!otherLabels.has(normalizedBase)) {
    return baseLabel;
  }
  const canonical = otherLabels.get(normalizedBase) || baseLabel;
  const stem = canonical.replace(/\s+\d+$/, '').trim() || canonical;
  let idx = 2;
  while (otherLabels.has(normalizeLabel(`${stem} ${idx}`))) {
    idx += 1;
  }
  return `${stem} ${idx}`;
}

function getLocalIsoDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function SetupScreen({
  initialUser,
  existingMeters = [],
  onComplete,
  onReset,
  onCancel,
}: Props) {
  const today = getLocalIsoDate();
  const initialUtility: 'MSEDCL' | 'GOA_ED' =
    initialUser?.utility === 'GOA_ED' || initialUser?.connectionType === 'GOA_LTDS_II'
      ? 'GOA_ED'
      : 'MSEDCL';
  const [utility, setUtility] = useState<'MSEDCL' | 'GOA_ED'>(initialUtility);
  const [purpose, setPurpose] = useState<'home' | 'office'>(initialUser?.purpose || 'home');
  const [householdName, setHouseholdName] = useState(() => {
    if (initialUser?.householdName) return initialUser.householdName;
    const base = initialUser?.purpose === 'office' ? 'My Office' : 'My Home';
    return nextSuggestedLabel(base, existingMeters, initialUser?.meterId);
  });
  const [baselineReading, setBaselineReading] = useState(
    initialUser ? String(initialUser.baselineReading) : '',
  );
  const [baselineDate, setBaselineDate] = useState(initialUser?.baselineDate || today);
  const [connectionType, setConnectionType] = useState<
    'SINGLE_PHASE' | 'THREE_PHASE' | 'COMMERCIAL_LT_II' | 'GOA_LTDS_II'
  >(initialUser?.connectionType || 'SINGLE_PHASE');
  const [sanctionedLoadKw, setSanctionedLoadKw] = useState(
    initialUser?.sanctionedLoadKw !== undefined && initialUser?.sanctionedLoadKw !== null
      ? String(initialUser.sanctionedLoadKw)
      : '4.46',
  );
  const [fuelAdjustment, setFuelAdjustment] = useState(
    initialUser?.fuelAdjustment !== undefined ? String(initialUser.fuelAdjustment) : '0',
  );
  const [promptPaymentRebate, setPromptPaymentRebate] = useState(
    initialUser?.promptPaymentRebate !== undefined ? String(initialUser.promptPaymentRebate) : '0',
  );
  const [cycleDays, setCycleDays] = useState(String(initialUser?.cycleDays || 30));
  const [email, setEmail] = useState(initialUser?.email || '');
  const [submitting, setSubmitting] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function handleUtilityChange(nextUtility: 'MSEDCL' | 'GOA_ED') {
    setUtility(nextUtility);
    if (nextUtility === 'GOA_ED') {
      setPurpose('home');
      setConnectionType('GOA_LTDS_II');
    } else if (connectionType === 'GOA_LTDS_II') {
      setConnectionType(purpose === 'office' ? 'COMMERCIAL_LT_II' : 'SINGLE_PHASE');
    }
  }

  function handlePurposeChange(nextPurpose: 'home' | 'office') {
    setPurpose(nextPurpose);
    if (!initialUser && utility === 'MSEDCL') {
      if (nextPurpose === 'office') {
        if (householdName.startsWith('My Home') || !householdName.trim()) {
          setHouseholdName(nextSuggestedLabel('My Office', existingMeters));
        }
        setConnectionType('COMMERCIAL_LT_II');
      } else {
        if (householdName.startsWith('My Office') || !householdName.trim()) {
          setHouseholdName(nextSuggestedLabel('My Home', existingMeters));
        }
        if (connectionType === 'COMMERCIAL_LT_II') setConnectionType('SINGLE_PHASE');
      }
    }
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    if (!form.checkValidity()) {
      form.reportValidity();
      return;
    }

    const chosenLabel =
      householdName.trim() || (purpose === 'office' ? 'My Office' : 'My Home');
    const duplicate = existingMeters.some(
      (m) =>
        m.meterId !== initialUser?.meterId &&
        normalizeLabel(m.householdName || '') === normalizeLabel(chosenLabel),
    );
    if (duplicate) {
      const suggestion = nextSuggestedLabel(chosenLabel, existingMeters, initialUser?.meterId);
      setError(
        `You already have a meter named "${chosenLabel}". Use a different label (for example, "${suggestion}").`,
      );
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
      const data = await submitSetup({
        meterId: initialUser?.meterId,
        utility,
        purpose: utility === 'GOA_ED' ? 'home' : purpose,
        householdName: householdName.trim() || (purpose === 'office' ? 'My Office' : 'My Home'),
        baselineReading: parsedReading,
        baselineDate,
        connectionType: utility === 'GOA_ED' ? 'GOA_LTDS_II' : connectionType,
        ...(utility === 'GOA_ED'
          ? {
              sanctionedLoadKw: Number(sanctionedLoadKw) || 4.46,
              fuelAdjustment: Number(fuelAdjustment) || 0,
              promptPaymentRebate: Number(promptPaymentRebate) || 0,
            }
          : {}),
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
    if (!initialUser?.meterId) return;
    setResetting(true);
    setError(null);
    try {
      const resetDash = await resetMeterData(initialUser.meterId);
      setConfirmingReset(false);
      onReset(resetDash);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset meter data.');
    } finally {
      setResetting(false);
    }
  }

  return (
    <section className="card" aria-labelledby="setup-heading">
      <h2 id="setup-heading">{initialUser ? 'Edit Meter Setup' : 'Add Electricity Meter'}</h2>
      <p className="hint">
        Enter 3 details from your last MSEDCL paper bill so Meter Mitra knows where this month started.
        {initialUser ? ' Changing the baseline reading starts a fresh cycle and clears prior snaps for this meter.' : ''}
      </p>

      <form onSubmit={handleSubmit} noValidate>
        <fieldset>
          <legend>Electricity Utility</legend>
          <div className="choice-row">
            <label className="choice-tile">
              <input
                type="radio"
                name="utility"
                value="MSEDCL"
                checked={utility === 'MSEDCL'}
                onChange={() => handleUtilityChange('MSEDCL')}
              />
              MSEDCL (Maharashtra)
            </label>
            <label className="choice-tile">
              <input
                type="radio"
                name="utility"
                value="GOA_ED"
                checked={utility === 'GOA_ED'}
                onChange={() => handleUtilityChange('GOA_ED')}
              />
              Goa Electricity Dept (LTDS-II)
            </label>
          </div>
        </fieldset>

        {utility === 'MSEDCL' && (
          <fieldset>
            <legend>Purpose</legend>
            <div className="choice-row">
              <label className="choice-tile">
                <input
                  type="radio"
                  name="purpose"
                  value="home"
                  checked={purpose === 'home'}
                  onChange={() => handlePurposeChange('home')}
                />
                Home (Residential)
              </label>
              <label className="choice-tile">
                <input
                  type="radio"
                  name="purpose"
                  value="office"
                  checked={purpose === 'office'}
                  onChange={() => handlePurposeChange('office')}
                />
                Office / Shop (Commercial)
              </label>
            </div>
          </fieldset>
        )}

        <div className="form-group">
          <label htmlFor="household-name">Meter Label</label>
          <input
            id="household-name"
            name="householdName"
            type="text"
            placeholder="e.g. Pune Home or MG Road Office"
            value={householdName}
            onChange={(e) => setHouseholdName(e.target.value)}
            enterKeyHint="next"
          />
        </div>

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

        {utility === 'MSEDCL' ? (
          <fieldset>
            <legend>MSEDCL Connection Tariff</legend>
            <div className="choice-row">
              <label className="choice-tile">
                <input
                  type="radio"
                  name="connectionType"
                  value="SINGLE_PHASE"
                  checked={connectionType === 'SINGLE_PHASE'}
                  onChange={() => setConnectionType('SINGLE_PHASE')}
                />
                Home 1-Phase (LT-I)
              </label>
              <label className="choice-tile">
                <input
                  type="radio"
                  name="connectionType"
                  value="THREE_PHASE"
                  checked={connectionType === 'THREE_PHASE'}
                  onChange={() => setConnectionType('THREE_PHASE')}
                />
                Home 3-Phase (LT-I)
              </label>
              <label className="choice-tile" style={{ gridColumn: '1 / -1' }}>
                <input
                  type="radio"
                  name="connectionType"
                  value="COMMERCIAL_LT_II"
                  checked={connectionType === 'COMMERCIAL_LT_II'}
                  onChange={() => setConnectionType('COMMERCIAL_LT_II')}
                />
                Office / Shop Commercial (LT-II)
              </label>
            </div>
          </fieldset>
        ) : (
          <fieldset>
            <legend>Goa LTDS-II Domestic Details (Optional Adjustments)</legend>
            <div className="form-group">
              <label htmlFor="sanctioned-load">Sanctioned Load (kW)</label>
              <input
                id="sanctioned-load"
                name="sanctionedLoadKw"
                type="text"
                inputMode="decimal"
                value={sanctionedLoadKw}
                onChange={(e) => setSanctionedLoadKw(e.target.value.replace(',', '.'))}
              />
            </div>
            <div className="choice-row">
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label htmlFor="fuel-adj">Fuel Adjustment (₹)</label>
                <input
                  id="fuel-adj"
                  name="fuelAdjustment"
                  type="text"
                  inputMode="decimal"
                  value={fuelAdjustment}
                  onChange={(e) => setFuelAdjustment(e.target.value.replace(',', '.'))}
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label htmlFor="pp-rebate">Prompt Rebate (₹)</label>
                <input
                  id="pp-rebate"
                  name="promptPaymentRebate"
                  type="text"
                  inputMode="decimal"
                  placeholder="-1.48"
                  value={promptPaymentRebate}
                  onChange={(e) => setPromptPaymentRebate(e.target.value.replace(',', '.'))}
                />
              </div>
            </div>
          </fieldset>
        )}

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
            placeholder="you@example.com"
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
            {submitting ? 'Saving...' : initialUser ? 'Save Setup' : 'Start Tracking Meter'}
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
                Delete <strong>{initialUser.householdName}</strong> and all its snapped meter readings?
              </p>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={resetting}
                  onClick={handleResetData}
                >
                  {resetting ? 'Deleting...' : 'Confirm reset'}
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
