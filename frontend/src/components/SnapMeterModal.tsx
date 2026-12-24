import { FormEvent, useEffect, useRef, useState } from 'react';
import { ApiError, confirmMeterReading, uploadAndAnalyzeMeter } from '../api';
import type { AnalyzeMeterResponse, DashboardResponse } from '../types';

interface Props {
  meterId: string;
  open: boolean;
  previousReading?: number;
  onClose: () => void;
  onSaved: (dashboard: DashboardResponse) => void;
}

export function SnapMeterModal({ meterId, open, previousReading, onClose, onSaved }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [s3Key, setS3Key] = useState<string>('');
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [analysis, setAnalysis] = useState<AnalyzeMeterResponse | null>(null);
  const [readingInput, setReadingInput] = useState('');
  const [initialOcrReading, setInitialOcrReading] = useState<number | null>(null);
  const [overrideConfirmed, setOverrideConfirmed] = useState(false);
  const [unitConfirmed, setUnitConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setError(null);
      setOverrideConfirmed(false);
      setUnitConfirmed(false);
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  function handleDialogClose() {
    const dialog = dialogRef.current;
    if (dialog) {
      dialog.returnValue = '';
    }
    onClose();
  }

  async function runAnalysis(file: File) {
    setAnalyzing(true);
    setError(null);
    setAnalysis(null);
    setReadingInput('');
    setInitialOcrReading(null);
    setOverrideConfirmed(false);
    setUnitConfirmed(false);
    try {
      const { s3Key: key, analysis: res } = await uploadAndAnalyzeMeter(meterId, file);
      setS3Key(key);
      setAnalysis(res);
      if (res.readingKwh !== null && res.readingKwh !== undefined) {
        setReadingInput(String(res.readingKwh));
        setInitialOcrReading(res.readingKwh);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.s3Key) {
          setS3Key(err.s3Key);
        }
        const candidate = err.data?.readingKwh;
        if (typeof candidate === 'number' && Number.isFinite(candidate)) {
          setReadingInput(String(candidate));
          setInitialOcrReading(candidate);
        }
      }
      setError(err instanceof Error ? err.message : 'OCR analysis failed.');
    } finally {
      setAnalyzing(false);
    }
  }

  function handleFileChange(file: File | null) {
    if (!file) return;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(URL.createObjectURL(file));
    runAnalysis(file);
  }

  async function handleConfirm(e: FormEvent) {
    e.preventDefault();
    const numeric = Number(readingInput);
    if (!Number.isFinite(numeric) || numeric <= 0) {
      setError('Enter the numeric kWh reading shown on your meter.');
      return;
    }
    if (previousReading !== undefined && numeric < previousReading) {
      setError(
        `This reading is lower than your last one (${previousReading}). Check the number or edit your setup.`,
      );
      return;
    }
    if (analysis?.unitUnconfirmed && !unitConfirmed) {
      setError("We couldn't see the unit label. Check that your meter shows kWh, then confirm");
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const updated = await confirmMeterReading(meterId, {
        readingKwh: numeric,
        s3Key,
        ocrProvider: analysis?.provider || 'manual',
        ocrConfidence: analysis?.confidence || 100,
        userEdited: initialOcrReading === null || Math.abs(numeric - initialOcrReading) > 0.01,
        overrideConfirmed,
        unitUnconfirmed: Boolean(analysis?.unitUnconfirmed),
        unitUnconfirmedConfirmed: unitConfirmed,
      });
      setReadingInput('');
      setAnalysis(null);
      setUnitConfirmed(false);
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        setPreviewUrl(null);
      }
      onSaved(updated);
      dialogRef.current?.close();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not save reading.';
      setError(msg);
    } finally {
      setSaving(false);
    }
  }

  const needsUnitConfirmation = Boolean(analysis?.unitUnconfirmed);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="snap-modal-title"
      onClose={handleDialogClose}
    >
      <div className="dialog-head">
        <h1 id="snap-modal-title">Snap &amp; Confirm Meter Reading</h1>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => dialogRef.current?.close()}
        >
          Close
        </button>
      </div>

      <div className="lcd-guide">
        <strong>Meter Photo Checklist</strong>
        <p className="hint" style={{ margin: '0.25rem 0 0.6rem' }}>
          Wait until the cycling display shows <strong>kWh</strong> (not kW, MD, kVAh, or Date). Tilt slightly to avoid plastic cover glare.
        </p>

        <label className="btn btn-primary btn-full" style={{ cursor: 'pointer' }}>
          <span>Take / Upload Meter Photo</span>
          <input
            type="file"
            accept="image/*"
            capture="environment"
            className="visually-hidden"
            onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
          />
        </label>

        {previewUrl && (
          <img
            src={previewUrl}
            alt="Captured electricity meter preview"
            className="lcd-preview-img"
          />
        )}
      </div>

      {analyzing && (
        <div className="banner banner-warn" role="status" aria-live="polite">
          Shrinking photo, uploading to S3, and reading digits...
        </div>
      )}

      {analysis && !analyzing && (
        <div
          className={`banner ${
            analysis.cloudOcrUnavailable || needsUnitConfirmation
              ? 'banner-warn'
              : !analysis.screen.isKwhScreen
                ? 'banner-danger'
                : analysis.bedrockFallbackUsed
                  ? 'banner-warn'
                  : 'banner-safe'
          }`}
          role="status"
          aria-live="polite"
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem', flexWrap: 'wrap' }}>
            <strong>
              {analysis.cloudOcrUnavailable
                ? 'Manual Confirmation Mode'
                : analysis.provider === 'bedrock_vision'
                  ? 'AI-read (glare)'
                  : 'Auto-read'}
            </strong>
            {!analysis.cloudOcrUnavailable && (
              <span>Confidence: {analysis.confidence.toFixed(0)}%</span>
            )}
          </div>
          <p style={{ margin: '0.35rem 0 0' }}>
            {analysis.lowConfidence || analysis.screen.screenType === 'low_confidence'
              ? analysis.screen.message
              : needsUnitConfirmation
                ? "We couldn't see the unit label. Check that your meter shows kWh, then confirm"
                : analysis.screen.message}
          </p>
          {analysis.notes &&
            analysis.notes !== analysis.screen.message &&
            !needsUnitConfirmation && (
              <p className="hint" style={{ margin: '0.25rem 0 0' }}>
                {analysis.notes}
              </p>
            )}
        </div>
      )}

      {analysis?.sanity?.warnings && analysis.sanity.warnings.length > 0 && (
        <div className="banner banner-warn">
          <strong>Sanity Check Warning:</strong> {analysis.sanity.warnings[0]}
        </div>
      )}

      <form onSubmit={handleConfirm}>
        <div className="form-group">
          <label htmlFor="confirm-kwh">
            Confirm or Fix kWh Reading {previousReading !== undefined ? `(Last: ${previousReading})` : ''}
          </label>
          <input
            id="confirm-kwh"
            name="readingKwh"
            type="text"
            inputMode="decimal"
            required
            autoFocus
            placeholder="e.g. 4485.4"
            value={readingInput}
            onChange={(e) => setReadingInput(e.target.value.replace(',', '.'))}
          />
        </div>

        {needsUnitConfirmation && (
          <>
            <div className="kwh-example-box">
              <p className="hint" style={{ margin: 0, flex: 1 }}>
                <strong>Look for the small kWh label next to the digits.</strong>
              </p>
              <svg
                width="124"
                height="42"
                viewBox="0 0 124 42"
                role="img"
                aria-label="Example digital meter showing kWh next to the digits"
              >
                <rect x="1" y="1" width="122" height="40" rx="6" fill="#065f46" stroke="#047857" strokeWidth="1.5" />
                <text x="12" y="28" fill="#d1fae5" fontFamily="monospace" fontSize="16" fontWeight="700">
                  03297.7
                </text>
                <rect x="85" y="7" width="32" height="14" rx="3" fill="#fde68a" />
                <text x="89" y="17" fill="#78350f" fontFamily="sans-serif" fontSize="9.5" fontWeight="700">
                  kWh
                </text>
              </svg>
            </div>
            <label className="choice-tile" style={{ marginBottom: '0.9rem' }}>
              <input
                type="checkbox"
                checked={unitConfirmed}
                onChange={(e) => setUnitConfirmed(e.target.checked)}
              />
              <span>I checked my meter and it shows kWh</span>
            </label>
          </>
        )}

        {error && (
          <div className="banner banner-danger" role="alert">
            <p style={{ margin: 0 }}>{error}</p>
            {error.includes('sanity limit') && (
              <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginTop: '0.5rem' }}>
                <input
                  type="checkbox"
                  checked={overrideConfirmed}
                  onChange={(e) => setOverrideConfirmed(e.target.checked)}
                />
                I verified the meter photo — save this high jump anyway
              </label>
            )}
          </div>
        )}

        <button
          type="submit"
          className="btn btn-primary btn-full"
          disabled={
            saving ||
            analyzing ||
            (needsUnitConfirmation && !unitConfirmed) ||
            (analysis !== null && !analysis.cloudOcrUnavailable && !analysis.screen.isKwhScreen && !readingInput)
          }
        >
          {saving ? 'Saving & Recalculating...' : 'Confirm & Update Forecast'}
        </button>
      </form>
    </dialog>
  );
}
