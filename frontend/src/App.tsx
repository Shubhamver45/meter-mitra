import { useEffect, useState } from 'react';
import {
  AuthError,
  fetchDashboard,
  getStoredMeterId,
  getStoredToken,
  setStoredMeterId,
  setStoredToken,
} from './api';
import { AlertPreview } from './components/AlertPreview';
import { AuthScreen } from './components/AuthScreen';
import { Dashboard } from './components/Dashboard';
import { SetupScreen } from './components/SetupScreen';
import { SnapMeterModal } from './components/SnapMeterModal';
import { WhatToCut } from './components/WhatToCut';
import type { AccountInfo, DashboardResponse, MeterSummary } from './types';

export default function App() {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [account, setAccount] = useState<AccountInfo | null>(null);
  const [meters, setMeters] = useState<MeterSummary[]>([]);
  const [activeMeterId, setActiveMeterId] = useState<string | null>(() => getStoredMeterId());
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(getStoredToken()));
  const [setupMode, setSetupMode] = useState<'none' | 'add' | 'edit'>('none');
  const [snapOpen, setSnapOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    fetchDashboard(activeMeterId)
      .then((res) => {
        setDashboard(res);
        setAccount(res.account || null);
        setMeters(res.meters || []);
        const resolvedId = res.user?.meterId || res.meters?.[0]?.meterId || null;
        setActiveMeterId(resolvedId);
        setStoredMeterId(resolvedId);
      })
      .catch((err) => {
        if (err instanceof AuthError) {
          setToken(null);
          setAccount(null);
          setMeters([]);
          setDashboard(null);
        }
        setError(err instanceof Error ? err.message : 'Unable to reach API');
      })
      .finally(() => setLoading(false));
  }, [token, activeMeterId]);

  function handleSignOut() {
    setStoredToken(null);
    setToken(null);
    setAccount(null);
    setMeters([]);
    setActiveMeterId(null);
    setDashboard(null);
    setSetupMode('none');
    setError(null);
  }

  function applyDashboardUpdate(updated: DashboardResponse) {
    setDashboard(updated);
    if (updated.account) setAccount(updated.account);
    if (updated.meters) setMeters(updated.meters);
    const nextMid = updated.user?.meterId || updated.meters?.[0]?.meterId || null;
    setActiveMeterId(nextMid);
    setStoredMeterId(nextMid);
    setSetupMode('none');
  }

  const latestReading = dashboard?.forecast?.latestReading;
  const currentMeterId = dashboard?.user?.meterId || activeMeterId;
  const showSetup =
    token && !loading && (setupMode !== 'none' || !dashboard?.setupComplete);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            MM
          </div>
          <div>
            <h1 className="brand-title">Meter Mitra</h1>
            <p className="brand-sub">
              {account ? `Signed in as ${account.displayName}` : 'Catch MSEDCL slabs before the bill'}
            </p>
          </div>
        </div>
        {token && (
          <div className="topbar-actions">
            {dashboard?.setupComplete && setupMode === 'none' && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSetupMode('edit')}
              >
                Edit Setup
              </button>
            )}
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleSignOut}>
              Sign Out
            </button>
          </div>
        )}
      </header>

      {token && meters.length > 0 && (
        <nav className="meter-bar" aria-label="Your electricity meters">
          {meters.map((m) => (
            <button
              key={m.meterId}
              type="button"
              className={`btn btn-sm ${
                currentMeterId === m.meterId && setupMode !== 'add' ? 'btn-primary' : 'btn-secondary'
              }`}
              onClick={() => {
                setSetupMode('none');
                setActiveMeterId(m.meterId);
                setStoredMeterId(m.meterId);
              }}
            >
              {m.purpose === 'office' ? 'Office:' : 'Home:'} {m.householdName}
            </button>
          ))}
          <button
            type="button"
            className={`btn btn-sm ${setupMode === 'add' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setSetupMode('add')}
          >
            + Add Meter
          </button>
        </nav>
      )}

      <main>
        {error && (
          <div className="banner banner-danger" role="alert">
            {error}
          </div>
        )}

        {!token ? (
          <AuthScreen
            onAuthenticated={({ account: acct, meters: acctMeters }) => {
              setToken(getStoredToken());
              setAccount(acct);
              setMeters(acctMeters);
              const firstMid = acctMeters[0]?.meterId || null;
              setActiveMeterId(firstMid);
              setStoredMeterId(firstMid);
              setSetupMode('none');
              setError(null);
            }}
          />
        ) : loading && !dashboard ? (
          <section className="card">
            <p>Loading your meters...</p>
          </section>
        ) : showSetup ? (
          <SetupScreen
            initialUser={setupMode === 'edit' ? dashboard?.user : undefined}
            onComplete={applyDashboardUpdate}
            onReset={applyDashboardUpdate}
            onCancel={dashboard?.setupComplete ? () => setSetupMode('none') : undefined}
          />
        ) : dashboard && currentMeterId ? (
          <>
            <Dashboard data={dashboard} />
            <WhatToCut userId={currentMeterId} data={dashboard} onUpdated={applyDashboardUpdate} />
            <AlertPreview userId={currentMeterId} data={dashboard} />
          </>
        ) : null}
      </main>

      {token && dashboard?.setupComplete && !showSetup && currentMeterId && (
        <div className="sticky-snap-bar">
          <button type="button" className="btn btn-primary btn-full" onClick={() => setSnapOpen(true)}>
            Snap Meter Photo
          </button>
        </div>
      )}

      {currentMeterId && (
        <SnapMeterModal
          meterId={currentMeterId}
          open={snapOpen}
          previousReading={latestReading}
          onClose={() => setSnapOpen(false)}
          onSaved={applyDashboardUpdate}
        />
      )}
    </div>
  );
}
