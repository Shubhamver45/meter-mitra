import type { AnalyzeMeterResponse, DashboardResponse } from './types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data as T;
}

export function fetchDashboard(userId = 'demo-home'): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>(`/dashboard?userId=${encodeURIComponent(userId)}`);
}

export function submitSetup(payload: {
  userId?: string;
  householdName: string;
  baselineReading: number;
  baselineDate: string;
  connectionType: 'SINGLE_PHASE' | 'THREE_PHASE';
  cycleDays: number;
  email?: string;
}): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/setup', {
    method: 'POST',
    body: JSON.stringify({ userId: 'demo-home', ...payload }),
  });
}

export function seedDemoScenario(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/demo/seed', {
    method: 'POST',
    body: JSON.stringify({ userId: 'demo-home' }),
  });
}

export function updateAppliances(appliances: string[]): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/appliances', {
    method: 'POST',
    body: JSON.stringify({ userId: 'demo-home', appliances }),
  });
}

export async function uploadAndAnalyzeMeter(
  file: File | null,
  simulationMode?: 'clear' | 'glare' | 'non_kwh',
): Promise<{ s3Key: string; analysis: AnalyzeMeterResponse }> {
  const filename = file?.name || `demo-${simulationMode || 'clear'}.jpg`;
  const uploadMeta = await requestJson<{
    uploadUrl: string;
    s3Key: string;
    contentType: string;
    mode: string;
  }>('/upload-url', {
    method: 'POST',
    body: JSON.stringify({ userId: 'demo-home', filename }),
  });

  if (file) {
    const putUrl =
      uploadMeta.mode === 'local' && uploadMeta.uploadUrl.startsWith('/api')
        ? `${API_BASE}${uploadMeta.uploadUrl.replace(/^\/api/, '')}`
        : uploadMeta.uploadUrl;
    await fetch(putUrl, {
      method: 'PUT',
      headers: { 'Content-Type': uploadMeta.contentType },
      body: file,
    });
  }

  const analysis = await requestJson<AnalyzeMeterResponse>('/analyze-meter', {
    method: 'POST',
    body: JSON.stringify({
      userId: 'demo-home',
      s3Key: uploadMeta.s3Key,
      simulationMode,
    }),
  });

  return { s3Key: uploadMeta.s3Key, analysis };
}

export function confirmMeterReading(payload: {
  readingKwh: number;
  s3Key?: string;
  ocrProvider: string;
  ocrConfidence: number;
  userEdited: boolean;
  overrideConfirmed?: boolean;
}): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/readings', {
    method: 'POST',
    body: JSON.stringify({ userId: 'demo-home', ...payload }),
  });
}

export function sendTestAlert(email?: string): Promise<{
  alert: DashboardResponse['alertPreview'];
  delivery: { delivered: boolean; mode: string; message?: string; messageId?: string };
}> {
  return requestJson('/alerts/test', {
    method: 'POST',
    body: JSON.stringify({ userId: 'demo-home', email }),
  });
}
