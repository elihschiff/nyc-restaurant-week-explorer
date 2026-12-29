import type { BookingLink } from "./booking";
import type { DealSummary } from "./deals";
import type { Michelin } from "./michelin";

export type Coordinates = {
  lat: number;
  lon?: number;
  lng?: number;
};

export type HealthInspectionSummary = {
  date: string | null;
  result: string | null;
  score: number | null;
  violationCount: number;
  criticalViolationCount: number;
};

export type HealthInspection = {
  camis: string;
  grade: string;
  score: number | null;
  inspectionDate: string | null;
  inspectionResult: string | null;
  violationCount: number;
  criticalViolationCount: number;
  inspectionHistory: HealthInspectionSummary[];
  officialUrl: string;
  matchedName: string;
  /** Why this record was matched by hand, for the few that needed it. */
  matchNote?: string;
  matchedAddress: string;
  matchedAt: string;
};

export type Violation = { description: string; critical: boolean };

export type Restaurant = {
  deal?: DealSummary;
  michelin?: Michelin;
  booking?: BookingLink;
  /** Set by hand in overrides.json when a listed restaurant has shut. */
  closed?: { lastDay: string; source: string };
  name: string;
  slug: string;
  officialDetailUrl: string;
  borough: string;
  neighborhood: string;
  summary: string | null;
  description: string | null;
  website: string | null;
  phone: string | null;
  address: {
    raw: string;
    street?: string;
    locality?: string;
    state?: string;
    postal_code?: string;
  } | null;
  coordinates: Coordinates | null;
  cuisines: string[];
  accessibility: string[];
  dietaryNeeds: string[];
  amenities: string[];
  costCategories: string[];
  mealTypes: string[];
  mealPrices: Record<string, number[]>;
  weeksParticipating: string[];
  collections: string[];
  menu: {
    url: string | null;
    pages: number | null;
    extractionMethod: string | null;
    /** The season the file itself names, and when it was put online. */
    season?: string | null;
    uploaded?: string | null;
  } | null;
  /** A menu already out for the coming season; `onFile` means it is the one in the Menu tab. */
  nextMenu?: { season: string; url: string | null; offer?: string | null; onFile?: boolean };
  reservation: {
    partner: string | null;
    partner_id: string | null;
  } | null;
  gridImage: {
    url: string | null;
    alt: string | null;
  } | null;
  images: Array<{
    url: string;
    alt: string | null;
    credit: string | null;
  }>;
  social: Record<string, string>;
  detailSourceError: boolean;
  healthInspection?: HealthInspection;
  distanceMiles?: number;
};

export type RestaurantDataset = {
  generatedAt: string;
  event: {
    name: string;
    official_program_start: string;
    official_program_end: string;
    official_landing_page: string;
  };
  stats: {
    restaurants: number;
    mappedRestaurants: number;
    restaurantsWithMenus: number;
    boroughs: Record<string, number>;
    healthInspectionsMatched?: number;
    healthGrades?: Record<string, number>;
  };
  healthInspectionsUpdatedAt?: string;
  restaurants: Restaurant[];
};

export type LocationPoint = {
  lat: number;
  lon: number;
};

export type ViewMode = "split" | "list" | "map";

export type SortMode =
  | "best-match"
  | "name"
  | "distance"
  | "price"
  | "weeks"
  | "neighborhood"
  | "splurge"
  | "saving"
  | "health-grade"
  | "health-score"
  | "michelin";

export type FilterState = {
  boroughs: string[];
  neighborhoods: string[];
  cuisines: string[];
  lunchPrices: string[];
  dinnerPrices: string[];
  mealPeriods: string[];
  weeks: string[];
  collections: string[];
  accessibility: string[];
  dietaryNeeds: string[];
  amenities: string[];
  healthGrades: string[];
  usualPrices: string[];
  changes: string[];
  deals: string[];
  evidence: string[];
  michelin: string[];
  nextMenus: string[];
  healthScoreMin: number | null;
  healthScoreMax: number | null;
  hasMenu: boolean;
  hasReservation: boolean;
  savedOnly: boolean;
  maxDistance: number | null;
};

export const EMPTY_FILTERS: FilterState = {
  boroughs: [],
  neighborhoods: [],
  cuisines: [],
  lunchPrices: [],
  dinnerPrices: [],
  mealPeriods: [],
  weeks: [],
  collections: [],
  accessibility: [],
  dietaryNeeds: [],
  amenities: [],
  healthGrades: [],
  usualPrices: [],
  changes: [],
  deals: [],
  evidence: [],
  michelin: [],
  nextMenus: [],
  healthScoreMin: null,
  healthScoreMax: null,
  hasMenu: false,
  hasReservation: false,
  savedOnly: false,
  maxDistance: null,
};
