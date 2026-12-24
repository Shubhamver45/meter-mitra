import type {
  AccountInfo,
  AnalyzeMeterResponse,
  DashboardResponse,
  MeterSummary,
} from './types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');
const TOKEN_STORAGE_KEY = 'meterMitraSessionToken';
const ACTIVE_METER_KEY = 'meterMitraActiveMeterId';

export class AuthError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'AuthError';
  }
}

export class ApiError extends Error {
  data?: Record<string, unknown>;
  s3Key?: string;

  constructor(message: string, data?: Record<string, unknown>, s3Key?: string) {
    super(message);
    this.name = 'ApiError';
    this.data = data;
    this.s3Key = s3Key;
  }
}

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      window.localStorage.removeItem(ACTIVE_METER_KEY);
    }
  } catch {
    // Ignore storage failures in restricted contexts.
  }
}

export function getStoredMeterId(): string | null {
  try {
    return window.localStorage.getItem(ACTIVE_METER_KEY);
  } catch {
    return null;
  }
}

export function setStoredMeterId(meterId: string | null): void {
  try {
    if (meterId) {
      window.localStorage.setItem(ACTIVE_METER_KEY, meterId);
    } else {
      window.localStorage.removeItem(ACTIVE_METER_KEY);
    }
  } catch {
    // Ignore storage failures.
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers || {}),
    },
  });
  const data = await res.json();
  if (res.status === 401 && path !== '/auth/login') {
    setStoredToken(null);
    throw new AuthError(data.error || 'Session expired. Please sign in again.');
  }
  if (!res.ok) {
    throw new ApiError(
      data.error || `Request failed (${res.status})`,
      data as Record<string, unknown>,
    );
  }
  return data as T;
}

export async function registerAccount(payload: {
  identifier: string;
  pin: string;
  displayName: string;
}): Promise<{ token: string; account: AccountInfo; meters: MeterSummary[] }> {
  const data = await requestJson<{ token: string; account: AccountInfo; meters: MeterSummary[] }>(
    '/auth/register',
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
  setStoredToken(data.token);
  return data;
}

export async function loginAccount(payload: {
  identifier: string;
  pin: string;
}): Promise<{ token: string; account: AccountInfo; meters: MeterSummary[] }> {
  const data = await requestJson<{ token: string; account: AccountInfo; meters: MeterSummary[] }>(
    '/auth/login',
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
  setStoredToken(data.token);
  return data;
}

export function fetchDashboard(meterId?: string | null): Promise<DashboardResponse> {
  const query = meterId ? `?meterId=${encodeURIComponent(meterId)}` : '';
  return requestJson<DashboardResponse>(`/dashboard${query}`);
}

export function fetchDemoDashboard(): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/demo');
}

export function submitSetup(payload: {
  meterId?: string;
  utility?: 'MSEDCL' | 'GOA_ED';
  purpose: 'home' | 'office';
  householdName: string;
  baselineReading: number;
  baselineDate: string;
  connectionType: 'SINGLE_PHASE' | 'THREE_PHASE' | 'COMMERCIAL_LT_II' | 'GOA_LTDS_II';
  sanctionedLoadKw?: number;
  fuelAdjustment?: number;
  promptPaymentRebate?: number;
  cycleDays: number;
  email?: string;
  todayDate?: string;
}): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/setup', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function resetMeterData(meterId: string): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/reset', {
    method: 'POST',
    body: JSON.stringify({ meterId }),
  });
}

export function updateAppliances(meterId: string, appliances: string[]): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/appliances', {
    method: 'POST',
    body: JSON.stringify({ meterId, appliances }),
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
  meterId: string,
  file: File,
): Promise<{ s3Key: string; analysis: AnalyzeMeterResponse }> {
  const preparedFile = await shrinkPhotoForUpload(file, 1600, 0.85);
  const uploadMeta = await requestJson<{
    uploadUrl: string;
    s3Key: string;
    contentType: string;
    mode: string;
  }>('/upload-url', {
    method: 'POST',
    body: JSON.stringify({ meterId, filename: preparedFile.name }),
  });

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

  try {
    const analysis = await requestJson<AnalyzeMeterResponse>('/analyze-meter', {
      method: 'POST',
      body: JSON.stringify({
        meterId,
        s3Key: uploadMeta.s3Key,
      }),
    });

    return { s3Key: uploadMeta.s3Key, analysis };
  } catch (err) {
    if (err instanceof ApiError) {
      throw new ApiError(err.message, err.data, uploadMeta.s3Key);
    }
    throw err;
  }
}

export function confirmMeterReading(
  meterId: string,
  payload: {
    readingKwh: number;
    s3Key?: string;
    ocrProvider: string;
    ocrConfidence: number;
    userEdited: boolean;
    overrideConfirmed?: boolean;
    unitUnconfirmed?: boolean;
    unitUnconfirmedConfirmed?: boolean;
  },
): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/readings', {
    method: 'POST',
    body: JSON.stringify({ meterId, ...payload }),
  });
}

export function deleteMeterReading(
  meterId: string,
  readingId: string,
): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>('/readings/delete', {
    method: 'POST',
    body: JSON.stringify({ meterId, readingId }),
  });
}

export function sendTestAlert(
  meterId: string,
  email?: string,
): Promise<{
  alert: DashboardResponse['alertPreview'];
  delivery: { delivered: boolean; mode: string; message?: string; messageId?: string };
}> {
  return requestJson('/alerts/test', {
    method: 'POST',
    body: JSON.stringify({ meterId, email }),
  });
}
