import { useState } from 'react';
import { updateAppliances } from '../api';
import type { DashboardResponse } from '../types';

interface Props {
  userId: string;
  data: DashboardResponse;
  onUpdated: (dashboard: DashboardResponse) => void;
}

export function WhatToCut({ userId, data, onUpdated }: Props) {
  const [savingId, setSavingId] = useState<string | null>(null);
  const selected = data.user?.appliances || [];
  const cuts = data.whatToCut;
  const catalog = data.applianceCatalog || [];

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
        Tick the heavy appliances in your home. We convert excess projected units into daily habits.
      </p>

      <fieldset>
        <legend>Your Home Appliances</legend>
        <div className="choice-row">
          {catalog.map((app) => (
            <label key={app.id} className="choice-tile">
              <input
                type="checkbox"
                checked={selected.includes(app.id)}
                disabled={savingId !== null}
                onChange={() => toggleAppliance(app.id)}
              />
              <span>{app.name}</span>
            </label>
          ))}
        </div>
      </fieldset>

      {!data.forecast?.forecastReady ? (
        <p className="hint" style={{ margin: 0 }}>
          {cuts?.headline || 'Tick the appliances in your home. Suggestions appear once your forecast is ready.'}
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
