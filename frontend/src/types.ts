export interface AccountInfo {
  accountId: string;
  identifier: string;
  displayName: string;
  createdAt?: string;
}

export interface MeterSummary {
  meterId: string;
  householdName: string;
  purpose: 'home' | 'office';
  connectionType: 'SINGLE_PHASE' | 'THREE_PHASE' | 'COMMERCIAL_LT_II' | 'GOA_LTDS_II';
  baselineReading: number;
  baselineDate: string;
}

export interface SlabBreakdown {
  label: string;
  scaledMin: number;
  scaledMax: number | null;
  units: number;
  energyRate: number;
  energyAmount: number;
}

export interface BillEstimate {
  estimated: boolean;
  utility?: 'MSEDCL' | 'GOA_ED';
  billingModel?: 'msedcl' | 'demand_flat_duty';
  units: number;
  cycleDays: number;
  prorataScale: number;
  tariffId?: string;
  orderRef?: string;
  activeSlab: string;
  sanctionedLoadKw?: number;
  billingDemandKw?: number;
  fixedChargePerKw?: number;
  fixedCharge: number;
  energyCharge: number;
  wheelingCharge: number;
  facCharge: number;
  fuelAdjustment?: number;
  promptPaymentRebate?: number;
  electricityDutyPct: number;
  electricityDutyPerUnit?: number;
  electricityDuty: number;
  publicLightingDutyPerUnit?: number;
  publicLightingDuty?: number;
  taxOnSale: number;
  totalEstimatedBill: number;
  payableBill?: number;
  marginalUnitCostWithDuty: number;
  slabBreakdown: SlabBreakdown[];
}

export interface SlabRisk {
  severity: 'low' | 'medium' | 'high';
  isCrossingSlab: boolean;
  targetSlabLimit: number;
  excessUnits: number;
  unitsHeadroom: number;
  safeDailyBudgetUnits: number;
  potentialSavingsInr: number;
  projectedBill: BillEstimate;
  safeSlabBill: BillEstimate;
}

export interface Forecast {
  forecastReady: boolean;
  forecastMessage?: string;
  baselineReading: number;
  latestReading: number;
  unitsUsedSoFar: number;
  elapsedDays: number;
  daysRemaining: number;
  cycleDays: number;
  weightedDailyUnits: number;
  simpleDailyUnits: number;
  projectedUnits: number;
  readingCount: number;
}

export interface ApplianceSpec {
  id: string;
  name: string;
  kwhPerHour: number;
  tipOnly?: boolean;
}

export interface CutRecommendation {
  applianceId: string;
  applianceName: string;
  minutesPerDay: number;
  unitsSavedPerDay: number;
  text: string;
  marathiText: string;
}

export interface WhatToCut {
  needsCut: boolean;
  forecastReady?: boolean;
  excessUnits: number;
  dailyUnitsToCut: number;
  headline: string;
  recommendations: CutRecommendation[];
}

export interface AlertPreview {
  alertType: 'SNAP_REMINDER' | 'SLAB_WARNING' | 'ON_TRACK';
  subject: string;
  englishBody: string;
  marathiBody: string;
}

export interface MeterReading {
  readingId: string;
  timestamp: string;
  readingKwh: number;
  ocrProvider: string;
  ocrConfidence: number;
  userEdited: boolean;
}

export interface UserProfile {
  userId: string;
  meterId: string;
  utility?: 'MSEDCL' | 'GOA_ED';
  purpose: 'home' | 'office';
  householdName: string;
  baselineReading: number;
  baselineDate: string;
  connectionType: 'SINGLE_PHASE' | 'THREE_PHASE' | 'COMMERCIAL_LT_II' | 'GOA_LTDS_II';
  sanctionedLoadKw?: number | null;
  fuelAdjustment?: number;
  promptPaymentRebate?: number;
  cycleDays: number;
  appliances: string[];
  email?: string;
}

export interface DashboardResponse {
  setupComplete: boolean;
  readOnly?: boolean;
  account?: AccountInfo | null;
  meters: MeterSummary[];
  user?: UserProfile;
  readings?: MeterReading[];
  tariff?: {
    tariffId: string;
    category: string;
    orderRef: string;
    effectiveFrom: string;
    sourceUrl: string;
    facPerUnit: number;
  };
  forecast?: Forecast;
  slabRisk?: SlabRisk;
  whatToCut?: WhatToCut;
  alertPreview?: AlertPreview;
  applianceCatalog: ApplianceSpec[];
}

export interface AnalyzeMeterResponse {
  provider: 'rekognition' | 'bedrock_vision' | 'manual';
  bedrockFallbackUsed: boolean;
  unitUnconfirmed?: boolean;
  lowConfidence?: boolean;
  cloudOcrUnavailable?: boolean;
  uploadFailed?: boolean;
  readingKwh: number | null;
  confidence: number;
  screen: {
    screenType: string;
    isKwhScreen: boolean;
    message: string;
  };
  notes: string;
  previousReading: number | null;
  sanity?: {
    valid: boolean;
    needsOverride: boolean;
    errors: string[];
    warnings: string[];
  } | null;
}
