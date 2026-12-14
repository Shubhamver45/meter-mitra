import type { AnalyzeMeterResponse, DashboardResponse } from './types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');
const REAL_USER_STORAGE_KEY = 'meterMitraRealUserId';
export const DEMO_USER_ID = 'demo-home';

export function getOrCreateRealUserId(): string {
  try {
    const existing = window.localStorage.getItem(REAL_USER_STORAGE_KEY);
    if (existing && existing !== DEMO_USER_ID) {
      return existing;
    }
    const suffix =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID().slice(0, 8)
        : Math.random().toString(36).slice(2, 10);
    const created = `home-${suffix}`;
    window.localStorage.setItem(REAL_USER_STORAGE_KEY, created);
    return created;
  } catch {
    return 'home-local';
  }
}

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

export function fetchDashboard(userId: string): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>(`/dashboard?userId=${encodeURIComponent(userId)}`);
}

export function submitSetup(
  userId: string,
  payload: {
    householdName: string;
    baselineReading: number;
    baselineDate: string;
    connectionType: 'SINGLE_PHASE' | 'THREE_PHASE';
    cycleDays: number;
    email?: string;
    todayDate?: string;
  },
): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/setup', {
    method: 'POST',
    body: JSON.stringify({ userId, ...payload }),
  });
}

export function resetUserData(userId: string): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/reset', {
    method: 'POST',
    body: JSON.stringify({ userId }),
  });
}

export function seedDemoScenario(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/demo/seed', {
    method: 'POST',
    body: JSON.stringify({ userId: DEMO_USER_ID }),
  });
}

export function updateAppliances(userId: string, appliances: string[]): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/appliances', {
    method: 'POST',
    body: JSON.stringify({ userId, appliances }),
  });
}

async function shrinkPhotoForUpload(file: File, maxWidth = 1600, quality = 0.85): Promise<File> {
  if (typeof document === 'undefined' || typeof createImageBitmap !== 'function') {
    return file;
  }
  try {
    const bitmap = await createImageBitmap(file);
    const scale = bitmap.width > maxWidth ? maxWidth / bitmap.width : 1;
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      bitmap.close();
      return file;
    }
    ctx.drawImage(bitmap, 0, 0, width, height);
    bitmap.close();

    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, 'image/jpeg', quality),
    );
    if (!blob) return file;

    const baseName = file.name.replace(/\.[^.]+$/, '') || 'meter';
    return new File([blob], `${baseName}.jpg`, { type: 'image/jpeg' });
  } catch {
    return file;
  }
}

export async function uploadAndAnalyzeMeter(
  userId: string,
  file: File | null,
  simulationMode?: 'clear' | 'glare' | 'non_kwh',
): Promise<{ s3Key: string; analysis: AnalyzeMeterResponse }> {
  const preparedFile = file ? await shrinkPhotoForUpload(file, 1600, 0.85) : null;
  const filename = preparedFile?.name || `demo-${simulationMode || 'clear'}.jpg`;
  const uploadMeta = await requestJson<{
    uploadUrl: string;
    s3Key: string;
    contentType: string;
    mode: string;
  }>('/upload-url', {
    method: 'POST',
    body: JSON.stringify({ userId, filename }),
  });

  if (preparedFile) {
    const putUrl =
      uploadMeta.mode === 'local' && uploadMeta.uploadUrl.startsWith('/api')
        ? `${API_BASE}${uploadMeta.uploadUrl.replace(/^\/api/, '')}`
        : uploadMeta.uploadUrl;
    let putRes: Response;
    try {
      putRes = await fetch(putUrl, {
        method: 'PUT',
        headers: { 'Content-Type': uploadMeta.contentType },
        body: preparedFile,
      });
    } catch {
      throw new Error('Photo upload failed, please try again');
    }
    if (!putRes.ok) {
      throw new Error('Photo upload failed, please try again');
    }
  }

  const analysis = await requestJson<AnalyzeMeterResponse>('/analyze-meter', {
    method: 'POST',
    body: JSON.stringify({
      userId,
      s3Key: uploadMeta.s3Key,
      simulationMode,
    }),
  });

  return { s3Key: uploadMeta.s3Key, analysis };
}

export function confirmMeterReading(
  userId: string,
  payload: {
    readingKwh: number;
    s3Key?: string;
    ocrProvider: string;
    ocrConfidence: number;
    userEdited: boolean;
    overrideConfirmed?: boolean;
  },
): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/readings', {
    method: 'POST',
    body: JSON.stringify({ userId, ...payload }),
  });
}

export function sendTestAlert(
  userId: string,
  email?: string,
): Promise<{
  alert: DashboardResponse['alertPreview'];
  delivery: { delivered: boolean; mode: string; message?: string; messageId?: string };
}> {
  return requestJson('/alerts/test', {
    method: 'POST',
    body: JSON.stringify({ userId, email }),
  });
}
