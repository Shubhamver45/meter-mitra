import { useEffect, useState } from 'react';
import { fetchDashboard, seedDemoScenario } from './api';
import { AlertPreview } from './components/AlertPreview';
import { Dashboard } from './components/Dashboard';
import { SetupScreen } from './components/SetupScreen';
import { SnapMeterModal } from './components/SnapMeterModal';
import { WhatToCut } from './components/WhatToCut';
import type { DashboardResponse } from './types';

export default function App() {
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [editingSetup, setEditingSetup] = useState(false);
  const [snapOpen, setSnapOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchDashboard()
      .then((res) => setDashboard(res))
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to reach API'))
      .finally(() => setLoading(false));
  }, []);

  async function handleLoadDemo() {
    setLoading(true);
    setError(null);
    try {
      const res = await seedDemoScenario();
      setDashboard(res);
      setEditingSetup(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load demo scenario');
    } finally {
      setLoading(false);
    }
  }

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
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleLoadDemo}>
            Load Demo
          </button>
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
            initialUser={dashboard?.user}
            onComplete={(updated) => {
              setDashboard(updated);
              setEditingSetup(false);
            }}
            onCancel={dashboard?.setupComplete ? () => setEditingSetup(false) : undefined}
          />
        ) : (
          <>
            <Dashboard data={dashboard} />
            <WhatToCut data={dashboard} onUpdated={setDashboard} />
            <AlertPreview data={dashboard} />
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
        open={snapOpen}
        previousReading={latestReading}
        onClose={() => setSnapOpen(false)}
        onSaved={(updated) => setDashboard(updated)}
      />
    </div>
  );
}
