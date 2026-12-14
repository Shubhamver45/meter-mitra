import { useEffect, useMemo, useState } from 'react';
import {
  DEMO_USER_ID,
  fetchDashboard,
  getOrCreateRealUserId,
  seedDemoScenario,
} from './api';
import { AlertPreview } from './components/AlertPreview';
import { Dashboard } from './components/Dashboard';
import { SetupScreen } from './components/SetupScreen';
import { SnapMeterModal } from './components/SnapMeterModal';
import { WhatToCut } from './components/WhatToCut';
import type { DashboardResponse } from './types';

export default function App() {
  const realUserId = useMemo(() => getOrCreateRealUserId(), []);
  const [activeUserId, setActiveUserId] = useState<string>(realUserId);
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [editingSetup, setEditingSetup] = useState(false);
  const [snapOpen, setSnapOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    fetchDashboard(activeUserId)
      .then((res) => setDashboard(res))
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to reach API'))
      .finally(() => setLoading(false));
  }, [activeUserId]);

  async function handleLoadDemo() {
    setLoading(true);
    setError(null);
    try {
      const res = await seedDemoScenario();
      setActiveUserId(DEMO_USER_ID);
      setDashboard(res);
      setEditingSetup(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load demo scenario');
    } finally {
      setLoading(false);
    }
  }

  function handleExitDemo() {
    setEditingSetup(false);
    setActiveUserId(realUserId);
  }

  const isDemoMode = activeUserId === DEMO_USER_ID;
  const latestReading = dashboard?.forecast?.latestReading;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            MM
          </div>
          <div>
            <h1 className="brand-title">Meter Mitra</h1>
            <p className="brand-sub">Catch MSEDCL slabs before the bill</p>
          </div>
        </div>
        <div className="topbar-actions">
          {isDemoMode ? (
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleExitDemo}>
              Exit Demo
            </button>
          ) : (
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleLoadDemo}>
              Load Demo
            </button>
          )}
          {dashboard?.setupComplete && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setEditingSetup((v) => !v)}
            >
              {editingSetup ? 'Back' : 'Edit Setup'}
            </button>
          )}
        </div>
      </header>

      <main>
        {isDemoMode && (
          <div className="banner banner-warn" style={{ marginTop: 0 }}>
            Viewing sample demo (<strong>demo-home</strong>). Your real meter data stays separate.
          </div>
        )}

        {error && (
          <div className="banner banner-danger" role="alert">
            {error}
          </div>
        )}

        {loading && !dashboard ? (
          <section className="card">
            <p>Loading Meter Mitra...</p>
          </section>
        ) : !dashboard?.setupComplete || editingSetup ? (
          <SetupScreen
            userId={activeUserId}
            initialUser={dashboard?.user}
            onComplete={(updated) => {
              setDashboard(updated);
              setEditingSetup(false);
            }}
            onReset={(resetDash) => {
              setDashboard(resetDash);
              setEditingSetup(false);
            }}
            onCancel={dashboard?.setupComplete ? () => setEditingSetup(false) : undefined}
          />
        ) : (
          <>
            <Dashboard data={dashboard} />
            <WhatToCut userId={activeUserId} data={dashboard} onUpdated={setDashboard} />
            <AlertPreview userId={activeUserId} data={dashboard} />
          </>
        )}
      </main>

      {dashboard?.setupComplete && !editingSetup && (
        <div className="sticky-snap-bar">
          <button type="button" className="btn btn-primary btn-full" onClick={() => setSnapOpen(true)}>
            Snap Meter Photo
          </button>
        </div>
      )}

      <SnapMeterModal
        userId={activeUserId}
        open={snapOpen}
        previousReading={latestReading}
        onClose={() => setSnapOpen(false)}
        onSaved={(updated) => setDashboard(updated)}
      />
    </div>
  );
}
