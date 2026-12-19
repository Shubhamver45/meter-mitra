import { FormEvent, useState } from 'react';
import { sendTestAlert } from '../api';
import type { DashboardResponse } from '../types';

interface Props {
  userId: string;
  data: DashboardResponse;
  readOnly?: boolean;
}

export function AlertPreview({ userId, data, readOnly }: Props) {
  const [email, setEmail] = useState(data.user?.email || '');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const preview = data.alertPreview;
  if (!preview) return null;

  async function handleSendTest(e: FormEvent) {
    e.preventDefault();
    setSending(true);
    setStatusMsg(null);
    try {
      const res = await sendTestAlert(userId, email.trim() || undefined);
      setStatusMsg(
        res.delivery.delivered
          ? `Sent via AWS SNS (MessageId: ${res.delivery.messageId || 'ok'}).`
          : res.delivery.message || 'Alert preview generated in local mode.',
      );
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Failed to trigger test alert.');
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="card" aria-labelledby="alerts-title">
      <h3 id="alerts-title">Daily alert</h3>
      <p className="hint" style={{ marginTop: 0 }}>
        Runs daily at 8:00 PM IST via EventBridge Scheduler → Lambda → Amazon SNS Email (India SMS requires TRAI DLT registration, so Email + Web Push ship first).
      </p>

      <div className="alert-box">
        <div style={{ marginBottom: '0.4rem' }}>
          <strong>Subject:</strong> {preview.subject}
        </div>
        <p style={{ margin: '0 0 0.5rem' }}>{preview.englishBody}</p>
        <p className="cut-mr" style={{ margin: 0 }}>
          <strong>मराठी:</strong> {preview.marathiBody}
        </p>
      </div>

      {!readOnly && (
        <form onSubmit={handleSendTest} style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <label htmlFor="sns-email" className="visually-hidden">
            Notification email
          </label>
          <input
            id="sns-email"
            type="email"
            placeholder="Email for SNS alert"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            style={{ flex: '1 1 200px' }}
          />
          <button type="submit" className="btn btn-secondary" disabled={sending}>
            {sending ? 'Sending...' : 'Test Daily Alert'}
          </button>
        </form>
      )}

      {statusMsg && (
        <p className="hint" role="status" aria-live="polite" style={{ marginTop: '0.5rem' }}>
          {statusMsg}
        </p>
      )}
    </section>
  );
}
