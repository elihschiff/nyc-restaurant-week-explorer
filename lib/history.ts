import type { Restaurant } from "./types";

export type MealPrices = Record<string, number[]>;

export type SeasonInfo = {
  id: string;
  label: string;
  start: string;
  end: string;
  listing: "complete" | "partial";
  restaurants: number;
  withMenus: number;
  source: string;
};

export type SeasonRecord = {
  mealPrices: MealPrices | null;
  weeks: number | null;
  menuUrl: string | null;
  menuText?: string | null;
  hasMenuText?: boolean;
  sourceUrl: string | null;
};

export type HistoryData = {
  generatedAt: string;
  seasons: SeasonInfo[];
  restaurants: Record<string, { name: string; seasons: Record<string, SeasonRecord> }>;
};

export type PriceMove = { meal: string; from: number; to: number };

export type SeasonChange = {
  /** "unknown" whenever the archive cannot support a claim. */
  status: "up" | "down" | "mixed" | "same" | "new" | "unknown";
  comparedWith: string | null;
  moves: PriceMove[];
  added: string[];
  dropped: string[];
};

export const MEAL_LABELS: Record<string, string> = {
  lunch: "Lunch",
  dinner: "Dinner",
  sunday_lunch_brunch: "Sunday brunch",
  sunday_dinner: "Sunday dinner",
};

export const MEAL_KEYS = Object.keys(MEAL_LABELS);

export const CHANGE_LABELS: Record<string, string> = {
  down: "Price went down",
  up: "Price went up",
  mixed: "Some up, some down",
  same: "Same prices",
  new: "Not in the previous list",
};

const UNKNOWN: SeasonChange = {
  status: "unknown",
  comparedWith: null,
  moves: [],
  added: [],
  dropped: [],
};

function lowest(prices: MealPrices, meal: string): number | null {
  const values = prices[meal];
  return values?.length ? Math.min(...values) : null;
}

/** Compare a restaurant with the latest earlier season that has its prices. */
export function changeSince(
  restaurant: Pick<Restaurant, "slug" | "mealPrices">,
  history: HistoryData | null,
  currentId: string,
): SeasonChange {
  if (!history) return UNKNOWN;
  const currentIndex = history.seasons.findIndex((season) => season.id === currentId);
  const earlier = (
    currentIndex < 0 ? history.seasons : history.seasons.slice(0, currentIndex)
  ).toReversed();
  const records = history.restaurants[restaurant.slug]?.seasons ?? {};
  const previous = earlier.find((season) => records[season.id]?.mealPrices);

  // Only a complete list can show that a restaurant was absent.
  const last = earlier[0];
  if (last?.listing === "complete" && !records[last.id]) {
    return { ...UNKNOWN, status: "new", comparedWith: last.label };
  }
  if (!previous) return UNKNOWN;

  const before = records[previous.id].mealPrices as MealPrices;
  const moves: PriceMove[] = [];
  const added: string[] = [];
  const dropped: string[] = [];
  for (const meal of MEAL_KEYS) {
    const from = lowest(before, meal);
    const to = lowest(restaurant.mealPrices, meal);
    if (from !== null && to !== null) {
      if (from !== to) moves.push({ meal, from, to });
    } else if (to !== null) added.push(meal);
    else if (from !== null) dropped.push(meal);
  }
  const up = moves.some((move) => move.to > move.from);
  const down = moves.some((move) => move.to < move.from);
  const comparable = MEAL_KEYS.some(
    (meal) => lowest(before, meal) !== null && lowest(restaurant.mealPrices, meal) !== null,
  );
  return {
    status: up && down ? "mixed" : up ? "up" : down ? "down" : comparable ? "same" : "unknown",
    comparedWith: previous.label,
    moves,
    added,
    dropped,
  };
}

const MENU_NOISE =
  /restaurant week|prix[- ]?fixe|per person|choice of|choose one|gratuity|consum|allerg|raw or under|foodborne|\bsummer 20|\bwinter 20|^page\b/i;

/** Dish-like lines from extracted PDF text; headings and legal text are dropped. */
export function menuLines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter((line) => line.length > 3 && /\p{L}{3}/u.test(line) && !MENU_NOISE.test(line));
}

function wordsOf(text: string): Set<string> {
  const plain = text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  return new Set(plain.match(/[a-z]{4,}/g) ?? []);
}

export type MenuLine = { text: string; shared: boolean };

/** Mark the lines whose main words also appear in the other menu. */
export function compareMenus(
  before: string,
  after: string,
): { before: MenuLine[]; after: MenuLine[]; carriedOver: number } {
  const mark = (own: string, other: string): MenuLine[] => {
    const otherWords = menuLines(other).map(wordsOf);
    return menuLines(own).map((text) => {
      const words = [...wordsOf(text)];
      const shared =
        words.length > 0 &&
        otherWords.some(
          (line) =>
            words.filter((word) => line.has(word)).length / words.length >= 0.75,
        );
      return { text, shared };
    });
  };
  const afterLines = mark(after, before);
  const shared = afterLines.filter((line) => line.shared).length;
  return {
    before: mark(before, after),
    after: afterLines,
    carriedOver: afterLines.length ? shared / afterLines.length : 0,
  };
}
