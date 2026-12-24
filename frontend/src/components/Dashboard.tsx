import { useState } from 'react';
import type { DashboardResponse } from '../types';

interface Props {
  data: DashboardResponse;
  onDeleteReading?: (readingId: string) => Promise<void> | void;
}

function formatOcrProvider(provider: string): string {
  if (provider === 'rekognition') return 'Auto-read';
  if (provider === 'bedrock_vision') return 'AI-read (glare)';
  return provider;
}

export function Dashboard({ data, onDeleteReading }: Props) {
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const forecast = data.forecast!;
  const risk = data.slabRisk!;
  const bill = risk.projectedBill;
  const targetLimit = risk.targetSlabLimit;
  const readings = data.readings || [];

  const slabMarkerUnits = Math.round(targetLimit);
  const maxBar = Math.max(forecast.projectedUnits, slabMarkerUnits, 1);
  const usedPct = Math.min(100, (forecast.unitsUsedSoFar / maxBar) * 100);
  const projDelta = Math.max(0, forecast.projectedUnits - forecast.unitsUsedSoFar);
  const safeExtra = Math.max(
    0,
    Math.min(forecast.projectedUnits, slabMarkerUnits) - forecast.unitsUsedSoFar,
  );
  const safeExtraPct = Math.min(100 - usedPct, (safeExtra / maxBar) * 100);
  const overUnits = Math.max(0, forecast.projectedUnits - slabMarkerUnits);
  const overPct = Math.min(100 - usedPct - safeExtraPct, (overUnits / maxBar) * 100);
  const markerPct = Math.min(100, (slabMarkerUnits / maxBar) * 100);

  const connectionLabel =
    data.user?.connectionType === 'GOA_LTDS_II'
      ? 'Goa LTDS-II Domestic'
      : data.user?.connectionType === 'COMMERCIAL_LT_II'
        ? 'Office Commercial LT-II'
        : data.user?.connectionType === 'THREE_PHASE'
          ? 'Home 3-Phase'
          : 'Home 1-Phase';

  return (
    <>
      <section className={`card hero-card status-${risk.severity}`} aria-labelledby="forecast-heading">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <div>
            <h2 id="forecast-heading" style={{ margin: 0 }}>
              {data.user?.householdName}
            </h2>
            <span className="hint">
              {data.user?.purpose === 'office' ? 'Office / Commercial' : 'Home / Residential'} · {connectionLabel}
            </span>
          </div>
          <span
            className={`pill ${
              !forecast.forecastReady
                ? 'pill-warn'
                : risk.isCrossingSlab
                  ? 'pill-danger'
                  : risk.severity === 'medium'
                    ? 'pill-warn'
                    : 'pill-safe'
            }`}
          >
            {!forecast.forecastReady
              ? forecast.readingCount > 0 || readings.length > 0
                ? "Waiting for tomorrow's snap"
                : 'Needs First Snap'
              : risk.isCrossingSlab
                ? `Crossing ${targetLimit.toFixed(0)}-unit slab (+${risk.excessUnits.toFixed(0)})`
                : `Within ${targetLimit.toFixed(0)}-unit slab`}
          </span>
        </div>

        {!forecast.forecastReady ? (
          <div className="banner banner-warn" style={{ marginTop: '0.9rem' }}>
            {forecast.forecastMessage || 'Take another photo tomorrow to see your forecast'}
          </div>
        ) : (
          <>
            <div className="metric-grid">
              <div className="metric-box">
                <span className="metric-label">Projected Cycle Units</span>
                <span className="metric-value">{forecast.projectedUnits.toFixed(0)} kWh</span>
                <span className="metric-sub">
                  Used {forecast.unitsUsedSoFar.toFixed(1)} · {forecast.daysRemaining}d left
                </span>
              </div>
              <div className="metric-box">
                <span className="metric-label">
                  Estimated Bill ({bill.utility === 'GOA_ED' ? 'Goa ED' : 'MSEDCL'})
                </span>
                <span className="metric-value">
                  ₹{(bill.payableBill ?? bill.totalEstimatedBill).toFixed(0)}
                </span>
                <span className="metric-sub">
                  Estimated · {bill.activeSlab}
                </span>
              </div>
              <div className="metric-box">
                <span className="metric-label">Recent Daily Pace</span>
                <span className="metric-value">{forecast.weightedDailyUnits.toFixed(1)} u/day</span>
                <span className="metric-sub">Recency-weighted average</span>
              </div>
              <div className="metric-box">
                <span className="metric-label">
                  {risk.isCrossingSlab ? 'Potential Slab Savings' : 'Safe Daily Budget'}
                </span>
                <span className="metric-value">
                  {risk.isCrossingSlab
                    ? `₹${risk.potentialSavingsInr.toFixed(0)}`
                    : `${risk.safeDailyBudgetUnits.toFixed(1)} u/day`}
                </span>
                <span className="metric-sub">
                  {risk.isCrossingSlab
                    ? `If kept ≤ ${targetLimit.toFixed(0)} units`
                    : `To stay ≤ ${targetLimit.toFixed(0)} units`}
                </span>
              </div>
            </div>

            <div className="slab-bar-wrap">
              <div
                className="slab-bar-track"
                role="img"
                aria-label={`Used ${forecast.unitsUsedSoFar} units, projected ${forecast.projectedUnits} units against ${slabMarkerUnits} unit slab`}
              >
                <div className="slab-bar-fill">
                  <div className="slab-bar-used" style={{ width: `${usedPct}%` }} />
                  {projDelta > 0 && <div className="slab-bar-projected" style={{ width: `${safeExtraPct}%` }} />}
                  {overUnits > 0 && <div className="slab-bar-over" style={{ width: `${overPct}%` }} />}
                </div>
                <div className="slab-marker-line" style={{ left: `${markerPct}%` }} aria-hidden="true" />
              </div>
              <div className="slab-marker-label-row">
                <span className="slab-marker-label" style={{ left: `${markerPct}%` }}>
                  {slabMarkerUnits} u slab
                </span>
              </div>
              <div className="slab-legend">
                <span>0 u</span>
                <span>Used: {forecast.unitsUsedSoFar.toFixed(0)} u</span>
                <span>Projected: {forecast.projectedUnits.toFixed(0)} u</span>
              </div>
            </div>

            {risk.isCrossingSlab && (
              <div className="banner banner-danger">
                <strong>Before-the-Bill Warning:</strong> You are projected to cross the{' '}
                <strong>{targetLimit.toFixed(0)}-unit</strong> slab by{' '}
                <strong>{risk.excessUnits.toFixed(0)} units</strong>. Marginal unit cost jumps to{' '}
                <strong>₹{bill.marginalUnitCostWithDuty.toFixed(2)}/unit</strong>.
              </div>
            )}
          </>
        )}
      </section>

      {forecast.forecastReady && (
        <section className="card" aria-labelledby="bill-breakdown-title">
          <details>
            <summary style={{ fontWeight: 700, cursor: 'pointer' }} id="bill-breakdown-title">
              Estimated Bill Breakdown (₹{bill.totalEstimatedBill.toFixed(2)} — Estimated)
            </summary>
            <p className="hint" style={{ marginTop: '0.5rem' }}>
              Tariff loaded from DynamoDB store: {data.tariff?.orderRef || 'MERC Case No. 75 of 2025'} ({forecast.cycleDays}-day pro-rata scale {bill.prorataScale}×).
            </p>
            <table className="bill-table">
              <thead>
                <tr>
                  <th>Component</th>
                  <th>Amount (Est.)</th>
                </tr>
              </thead>
              <tbody>
                {bill.billingModel === 'demand_flat_duty' ? (
                  <>
                    <tr>
                      <td>
                        Fixed Charge ({bill.billingDemandKw?.toFixed(2)} kW @ ₹{bill.fixedChargePerKw?.toFixed(0)}/kW)
                      </td>
                      <td>₹{bill.fixedCharge.toFixed(2)}</td>
                    </tr>
                    {bill.slabBreakdown
                      .filter((s) => s.units > 0)
                      .map((s) => (
                        <tr key={s.label}>
                          <td>
                            Energy ({s.label}: {s.units.toFixed(1)} u × ₹{s.energyRate.toFixed(2)})
                          </td>
                          <td>₹{s.energyAmount.toFixed(2)}</td>
                        </tr>
                      ))}
                    <tr>
                      <td>Fuel Adjustment</td>
                      <td>₹{(bill.fuelAdjustment ?? 0).toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>Prompt-Payment Rebate</td>
                      <td>₹{(bill.promptPaymentRebate ?? 0).toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>Electricity Duty ({bill.units.toFixed(1)} u × ₹{(bill.electricityDutyPerUnit ?? 0.2).toFixed(2)})</td>
                      <td>₹{bill.electricityDuty.toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>Public Lighting Duty ({bill.units.toFixed(1)} u × ₹{(bill.publicLightingDutyPerUnit ?? 0.05).toFixed(2)})</td>
                      <td>₹{(bill.publicLightingDuty ?? 0).toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>
                        <strong>Estimated Total (Payable ₹{(bill.payableBill ?? bill.totalEstimatedBill).toFixed(2)})</strong>
                      </td>
                      <td>
                        <strong>₹{bill.totalEstimatedBill.toFixed(2)}</strong>
                      </td>
                    </tr>
                  </>
                ) : (
                  <>
                    <tr>
                      <td>Fixed Charge ({connectionLabel})</td>
                      <td>₹{bill.fixedCharge.toFixed(2)}</td>
                    </tr>
                    {bill.slabBreakdown
                      .filter((s) => s.units > 0)
                      .map((s) => (
                        <tr key={s.label}>
                          <td>
                            Energy ({s.label}: {s.units.toFixed(1)} u × ₹{s.energyRate.toFixed(2)})
                          </td>
                          <td>₹{s.energyAmount.toFixed(2)}</td>
                        </tr>
                      ))}
                    <tr>
                      <td>Wheeling Charge ({bill.units.toFixed(1)} u × ₹1.60)</td>
                      <td>₹{bill.wheelingCharge.toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>FAC (Fuel Adjustment Charge)</td>
                      <td>₹{bill.facCharge.toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>Electricity Duty ({bill.electricityDutyPct}%)</td>
                      <td>₹{bill.electricityDuty.toFixed(2)}</td>
                    </tr>
                    <tr>
                      <td>
                        <strong>Estimated Total</strong>
                      </td>
                      <td>
                        <strong>₹{bill.totalEstimatedBill.toFixed(2)}</strong>
                      </td>
                    </tr>
                  </>
                )}
              </tbody>
            </table>
          </details>
        </section>
      )}

      <section className="card" aria-labelledby="history-title">
        <h3 id="history-title">Meter Snap History</h3>
        <ul className="reading-history">
          <li>
            <span>Baseline ({data.user?.baselineDate})</span>
            <strong>{data.user?.baselineReading} kWh</strong>
          </li>
          {readings.map((r) => (
            <li key={r.readingId}>
              <span>
                {r.timestamp.slice(0, 10)} ·{' '}
                <span className="pill pill-neutral" style={{ fontSize: '0.7rem', padding: '0.1rem 0.45rem' }}>
                  {formatOcrProvider(r.ocrProvider)}
                  {r.userEdited ? ' (edited)' : ''}
                </span>
              </span>
              <span className="reading-row-actions">
                <strong>{r.readingKwh} kWh</strong>
                {onDeleteReading && (
                  confirmDeleteId === r.readingId ? (
                    <>
                      <button
                        type="button"
                        className="btn-link-danger"
                        disabled={deletingId === r.readingId}
                        onClick={async () => {
                          setDeletingId(r.readingId);
                          try {
                            await onDeleteReading(r.readingId);
                          } finally {
                            setDeletingId(null);
                            setConfirmDeleteId(null);
                          }
                        }}
                      >
                        {deletingId === r.readingId ? 'Removing...' : 'Confirm'}
                      </button>
                      <button
                        type="button"
                        className="btn-link-muted"
                        disabled={deletingId === r.readingId}
                        onClick={() => setConfirmDeleteId(null)}
                      >
                        Cancel
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn-link-muted"
                      aria-label={`Remove reading ${r.readingKwh} kWh`}
                      onClick={() => setConfirmDeleteId(r.readingId)}
                    >
                      Remove
                    </button>
                  )
                )}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
