import { FormEvent, useEffect, useRef, useState } from 'react';
import { confirmMeterReading, uploadAndAnalyzeMeter } from '../api';
import type { AnalyzeMeterResponse, DashboardResponse } from '../types';

interface Props {
  userId: string;
  open: boolean;
  previousReading?: number;
  onClose: () => void;
  onSaved: (dashboard: DashboardResponse) => void;
}

export function SnapMeterModal({ userId, open, previousReading, onClose, onSaved }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [s3Key, setS3Key] = useState<string>('');
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [analysis, setAnalysis] = useState<AnalyzeMeterResponse | null>(null);
  const [readingInput, setReadingInput] = useState('');
  const [initialOcrReading, setInitialOcrReading] = useState<number | null>(null);
  const [overrideConfirmed, setOverrideConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setError(null);
      setOverrideConfirmed(false);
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

  async function runAnalysis(file: File | null, simMode?: 'clear' | 'glare' | 'non_kwh') {
    setAnalyzing(true);
    setError(null);
    setOverrideConfirmed(false);
    try {
      const { s3Key: key, analysis: res } = await uploadAndAnalyzeMeter(userId, file, simMode);
      setS3Key(key);
      setAnalysis(res);
      if (res.readingKwh !== null && res.readingKwh !== undefined) {
        setReadingInput(String(res.readingKwh));
        setInitialOcrReading(res.readingKwh);
      } else {
        setReadingInput('');
        setInitialOcrReading(null);
      }
    } catch (err) {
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

    setSaving(true);
    setError(null);
    try {
      const updated = await confirmMeterReading(userId, {
        readingKwh: numeric,
        s3Key,
        ocrProvider: analysis?.provider || 'manual',
        ocrConfidence: analysis?.confidence || 100,
        userEdited: initialOcrReading === null || Math.abs(numeric - initialOcrReading) > 0.01,
        overrideConfirmed,
      });
      onSaved(updated);
      dialogRef.current?.close();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not save reading.';
      setError(msg);
    } finally {
      setSaving(false);
    }
  }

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

      <div>
        <span className="hint" style={{ display: 'block', marginBottom: '0.35rem' }}>
          Quick Test / Demo OCR Scenarios (no camera needed):
        </span>
        <div className="demo-sim-row">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={analyzing}
            onClick={() => runAnalysis(null, 'clear')}
          >
            Clear kWh
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={analyzing}
            onClick={() => runAnalysis(null, 'glare')}
          >
            Glare (Bedrock)
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={analyzing}
            onClick={() => runAnalysis(null, 'non_kwh')}
          >
            Wrong Screen
          </button>
        </div>
      </div>

      {analyzing && (
        <div className="banner banner-warn" role="status" aria-live="polite">
          Uploading to S3 and reading digits via Rekognition / Bedrock Vision...
        </div>
      )}

      {analysis && !analyzing && (
        <div
          className={`banner ${
            !analysis.screen.isKwhScreen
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
              {analysis.provider === 'bedrock_vision'
                ? 'Bedrock Vision Fallback'
                : 'Amazon Rekognition OCR'}
            </strong>
            <span>Confidence: {analysis.confidence.toFixed(0)}%</span>
          </div>
          <p style={{ margin: '0.35rem 0 0' }}>{analysis.screen.message}</p>
          {analysis.notes && (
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
          disabled={saving || analyzing || (analysis !== null && !analysis.screen.isKwhScreen && !readingInput)}
        >
          {saving ? 'Saving & Recalculating...' : 'Confirm & Update Forecast'}
        </button>
      </form>
    </dialog>
  );
}
