import { useState } from 'react';
import { updateAppliances } from '../api';
import type { DashboardResponse } from '../types';

interface Props {
  userId: string;
  data: DashboardResponse;
  onUpdated: (dashboard: DashboardResponse) => void;
  readOnly?: boolean;
}

export function WhatToCut({ userId, data, onUpdated, readOnly }: Props) {
  const [savingId, setSavingId] = useState<string | null>(null);
  const selected = data.user?.appliances || [];
  const cuts = data.whatToCut;
  const catalog = data.applianceCatalog || [];
  const isOffice = data.user?.purpose === 'office';

  async function toggleAppliance(id: string) {
    const next = selected.includes(id)
      ? selected.filter((item) => item !== id)
      : [...selected, id];
    setSavingId(id);
    try {
      const updated = await updateAppliances(userId, next);
      onUpdated(updated);
    } finally {
      setSavingId(null);
    }
  }

  return (
    <section className="card" aria-labelledby="what-to-cut-title">
      <h3 id="what-to-cut-title">What to Cut (Plain Language)</h3>
      <p className="hint" style={{ marginTop: 0 }}>
        {readOnly
          ? 'Sample appliances for this meter. Excess projected units convert into daily habits.'
          : `Tick the heavy appliances in your ${isOffice ? 'office' : 'home'}. We convert excess projected units into daily habits.`}
      </p>

      <fieldset>
        <legend>{isOffice ? 'Your Office Appliances' : 'Your Home Appliances'}</legend>
        <div className="choice-row">
          {catalog.map((app) => (
            <label key={app.id} className="choice-tile">
              <input
                type="checkbox"
                checked={selected.includes(app.id)}
                disabled={Boolean(readOnly) || savingId !== null}
                onChange={() => !readOnly && toggleAppliance(app.id)}
              />
              <span>{app.name}</span>
            </label>
          ))}
        </div>
      </fieldset>

      {!data.forecast?.forecastReady ? (
        <p className="hint" style={{ margin: 0 }}>
          {cuts?.headline ||
            `Tick the appliances in your ${isOffice ? 'office' : 'home'}. Suggestions appear once your forecast is ready.`}
        </p>
      ) : cuts && cuts.needsCut ? (
        <>
          <div className="banner banner-warn">
            To stay within your slab, trim <strong>{cuts.dailyUnitsToCut.toFixed(2)} units/day</strong> over the remaining{' '}
            <strong>{data.forecast?.daysRemaining} days</strong>:
          </div>
          {cuts.recommendations.length > 0 ? (
            <>
              <p className="hint" style={{ margin: '0.35rem 0 0', fontWeight: 600 }}>
                Any one of these is enough
              </p>
              <ul className="cut-list">
                {cuts.recommendations.map((rec) => (
                  <li key={rec.applianceId} className="cut-item">
                    <strong>{rec.text}</strong>
                    <span className="cut-mr">{rec.marathiText}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="hint" style={{ margin: 0 }}>
              {cuts.headline}
            </p>
          )}
        </>
      ) : (
        <div className="banner banner-safe">
          {cuts?.headline || 'On track — no appliance cuts needed right now.'}
        </div>
      )}
    </section>
  );
}
