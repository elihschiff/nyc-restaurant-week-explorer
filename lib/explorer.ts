import type { LocationPoint, Restaurant } from "./types";

export const COLLECTION_LABELS: Record<string, string> = {
  "around-the-boroughs": "Around the boroughs",
  "celebrity-chefs": "Celebrity chefs",
  "classic-restaurants": "NYC classics",
  "date-night": "Date night",
  "dress-for-the-occasion": "Dress up",
  "for-the-foodies": "For foodies",
  "hidden-gems": "Hidden gems",
  "summer-vibes": "Summer vibes",
  "winter-vibes": "Winter vibes",
};

export const BOROUGH_ORDER = [
  "Manhattan",
  "Brooklyn",
  "Queens",
  "The Bronx",
  "Staten Island",
];

export const HEALTH_GRADE_ORDER = [
  "A",
  "B",
  "C",
  "Grade Pending",
  "Not Yet Graded",
];

export function displayHealthGrade(value: string): string {
  if (value === "Grade Pending") return "Pending";
  if (value === "Not Yet Graded") return "Not yet graded";
  return `Grade ${value}`;
}

export function healthGradeClass(value: string): string {
  if (value === "A") return "grade-a";
  if (value === "B") return "grade-b";
  if (value === "C") return "grade-c";
  return "grade-pending";
}

export function longitudeOf(restaurant: Restaurant): number | null {
  if (!restaurant.coordinates) return null;
  return restaurant.coordinates.lon ?? restaurant.coordinates.lng ?? null;
}

export function haversineMiles(
  first: LocationPoint,
  second: LocationPoint,
): number {
  const radiusMiles = 3958.8;
  const radians = (degrees: number) => (degrees * Math.PI) / 180;
  const deltaLat = radians(second.lat - first.lat);
  const deltaLon = radians(second.lon - first.lon);
  const lat1 = radians(first.lat);
  const lat2 = radians(second.lat);
  const a =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLon / 2) ** 2;
  return 2 * radiusMiles * Math.asin(Math.sqrt(a));
}

export function restaurantDistance(
  restaurant: Restaurant,
  origin: LocationPoint | null,
): number | null {
  const lon = longitudeOf(restaurant);
  if (!origin || !restaurant.coordinates || lon === null) return null;
  return haversineMiles(origin, {
    lat: restaurant.coordinates.lat,
    lon,
  });
}

/** Within reach of the city; farther away, "near me" would show an empty map. */
export function isNearNewYork(point: LocationPoint): boolean {
  return haversineMiles(point, { lat: 40.74, lon: -73.96 }) < 40;
}

export function minimumPrice(restaurant: Restaurant): number | null {
  const prices = Object.values(restaurant.mealPrices).flat();
  return prices.length ? Math.min(...prices) : null;
}

export function uniquePrices(restaurant: Restaurant): number[] {
  return [...new Set(Object.values(restaurant.mealPrices).flat())].sort(
    (a, b) => a - b,
  );
}

export function mealPrices(
  restaurant: Restaurant,
  meal: "lunch" | "dinner",
): number[] {
  const keys =
    meal === "lunch"
      ? ["lunch", "sunday_lunch_brunch"]
      : ["dinner", "sunday_dinner"];
  return [
    ...new Set(keys.flatMap((key) => restaurant.mealPrices[key] ?? [])),
  ].sort((a, b) => a - b);
}

export function displayWeek(value: string): string {
  return value.replace(/^Week (\d+) \((.*)\)$/, "$2");
}

export function displayCollection(value: string): string {
  return COLLECTION_LABELS[value] ?? value.replaceAll("-", " ");
}

export function imageFor(restaurant: Restaurant): string | null {
  return restaurant.images[0]?.url ?? restaurant.gridImage?.url ?? null;
}

const PERIOD_KEYS: Record<string, string> = {
  "weekday-lunch": "lunch",
  "weekday-dinner": "dinner",
  "sunday-lunch": "sunday_lunch_brunch",
  "sunday-dinner": "sunday_dinner",
};

export function mealPeriodMatches(restaurant: Restaurant, period: string): boolean {
  return Boolean(restaurant.mealPrices[PERIOD_KEYS[period]]?.length);
}

/** NYC Tourism's everyday price tag, 1–5 dollar signs; 0 when not given. */
export function usualPrice(restaurant: Restaurant): string {
  return restaurant.costCategories.find((value) => /^\$+$/.test(value)) ?? "";
}

/** The letter the latest score would earn, when it differs from the posted grade. */
export function scoreDisagrees(grade: string, score: number | null): string | null {
  if (score === null || !/^[ABC]$/.test(grade)) return null;
  const earned = score <= 13 ? "A" : score <= 27 ? "B" : "C";
  return earned === grade ? null : earned;
}

/** "$$$$" becomes "4 of 5 ($$$$)": a row of dollar signs is hard to count. */
export function priceLevel(value: string): string {
  return value ? `${value.length} of 5 (${value})` : "";
}

/**
 * When a restaurant takes part, in one line. Nearly all run the whole event, so
 * dates are only spelled out for the rest.
 */
export function weekSummary(weeks: string[], officialEnd: string): string {
  const parsed = weeks
    .flatMap((value) => {
      const match = /^Week (\d+) \((.+?) - (.+)\)$/.exec(value);
      return match ? [{ number: Number(match[1]), start: match[2], end: match[3] }] : [];
    })
    .sort((a, b) => a.number - b.number);
  if (parsed.length !== weeks.length) return weeks.map(displayWeek).join(", ");
  if (!parsed.length) return "";
  const runs: Array<{ first: number; last: number; start: string; end: string }> = [];
  for (const week of parsed) {
    const run = runs.at(-1);
    if (run && week.number === run.last + 1) Object.assign(run, { last: week.number, end: week.end });
    else runs.push({ first: week.number, last: week.number, start: week.start, end: week.end });
  }
  const dayOf = (text: string) => new Date(`${text}, ${officialEnd.slice(0, 4)} 12:00`).getTime();
  const lastDay = new Date(`${officialEnd}T12:00:00`).getTime();
  const [run] = runs;
  if (runs.length === 1 && run.first === 1 && dayOf(run.end) >= lastDay) {
    return dayOf(run.end) > lastDay
      ? `The whole event, and extended to ${run.end}`
      : `The whole event, ${run.start} to ${run.end}`;
  }
  return `Only ${runs.map(({ start, end }) => `${start} to ${end}`).join(", and ")}`;
}

/** Lower-case without accents, so "cafe" finds "Café". */
export function fold(value: string): string {
  return value
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/[’‘`]/g, "'")
    .toLowerCase();
}

export function queryTerms(rawQuery: string): string[] {
  return fold(rawQuery).split(/\s+/).filter(Boolean);
}

type SearchIndex = {
  name: string;
  place: string;
  cuisines: string;
  about: string;
};

const indexCache = new WeakMap<Restaurant, SearchIndex>();
const menuCache = new Map<string, { source: string; folded: string }>();

function searchIndex(restaurant: Restaurant): SearchIndex {
  let index = indexCache.get(restaurant);
  if (!index) {
    index = {
      name: fold(restaurant.name),
      place: fold(`${restaurant.neighborhood} ${restaurant.borough}`),
      cuisines: fold(restaurant.cuisines.join(" ")),
      about: fold(
        [
          restaurant.summary,
          restaurant.description,
          ...restaurant.dietaryNeeds,
          ...restaurant.amenities,
        ].join(" "),
      ),
    };
    indexCache.set(restaurant, index);
  }
  return index;
}

function foldedMenu(slug: string, menu: string | undefined): string {
  if (!menu) return "";
  const cached = menuCache.get(slug);
  if (cached?.source === menu) return cached.folded;
  const folded = fold(menu).replace(/\s+/g, " ");
  menuCache.set(slug, { source: menu, folded });
  return folded;
}

/** Every word must match somewhere; 0 means no match. */
export function searchScore(restaurant: Restaurant, rawQuery: string, menu?: string): number {
  const terms = queryTerms(rawQuery);
  if (!terms.length) return 0;
  const index = searchIndex(restaurant);
  const menuText = foldedMenu(restaurant.slug, menu);
  const phrase = terms.join(" ");
  let score = 0;
  if (index.name === phrase) score += 160;
  else if (index.name.startsWith(phrase)) score += 100;
  else if (index.name.includes(phrase)) score += 60;
  if (terms.length > 1 && menuText.includes(phrase)) score += 30;
  for (const term of terms) {
    let best = 0;
    if (index.name.includes(term)) best = 30;
    else if (index.cuisines.includes(term)) best = 24;
    else if (index.place.includes(term)) best = 22;
    else if (menuText.includes(term)) best = 10;
    else if (index.about.includes(term)) best = 6;
    if (!best) return 0;
    score += best;
  }
  return score;
}

/** The menu line that explains a match the card itself does not show. */
export function menuMatch(
  restaurant: Restaurant,
  rawQuery: string,
  menu: string | undefined,
): string | null {
  const terms = queryTerms(rawQuery);
  if (!menu || !terms.length) return null;
  const index = searchIndex(restaurant);
  const visible = `${index.name} ${index.cuisines} ${index.place}`;
  const missing = terms.filter((term) => !visible.includes(term));
  if (!missing.length) return null;
  let best: { line: string; hits: number } | null = null;
  for (const raw of menu.split("\n")) {
    const line = raw.replace(/\s+/g, " ").trim();
    const folded = fold(line);
    const hits = missing.filter((term) => folded.includes(term)).length;
    if (hits > (best?.hits ?? 0)) best = { line, hits };
  }
  return best ? (best.line.length > 90 ? `${best.line.slice(0, 88)}…` : best.line) : null;
}

export function formatDistance(distance: number | null | undefined): string {
  if (distance === null || distance === undefined) return "";
  if (distance < 0.1) return `${Math.round(distance * 5280)} ft`;
  return `${distance.toFixed(distance < 10 ? 1 : 0)} mi`;
}
