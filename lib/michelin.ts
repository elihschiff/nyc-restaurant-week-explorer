/** awards: distinction by guide year, newest first. */
export type Michelin = {
  current: MichelinLevel | null;
  guideYear: number;
  awards: Record<string, MichelinLevel>;
};
export type MichelinLevel = "3" | "2" | "1" | "bib" | "listed";
export type MichelinStatus = MichelinLevel | "past";

export const MICHELIN_LABELS: Record<string, string> = {
  "3": "Three Michelin stars",
  "2": "Two Michelin stars",
  "1": "One Michelin star",
  bib: "Michelin Bib Gourmand",
  listed: "In the Michelin Guide, no award",
  past: "Had a Michelin award before",
};
export const MICHELIN_ORDER = Object.keys(MICHELIN_LABELS);

export function michelinStatus(michelin: Michelin | undefined): MichelinStatus | null {
  return michelin ? (michelin.current ?? "past") : null;
}

/** "2019–2021, 2023" from the years an award was held. */
function yearRanges(years: number[]): string {
  const sorted = [...years].sort((a, b) => a - b);
  const ranges: Array<[number, number]> = [];
  for (const year of sorted) {
    const last = ranges.at(-1);
    if (last && year === last[1] + 1) last[1] = year;
    else ranges.push([year, year]);
  }
  return ranges.map(([from, to]) => (from === to ? `${from}` : `${from}–${to}`)).join(", ");
}

/** One line per award level, best first, with the years it was held. */
export function michelinHistory(michelin: Michelin): string[] {
  return MICHELIN_ORDER.flatMap((level) => {
    const years = Object.keys(michelin.awards).filter((year) => michelin.awards[year] === level).map(Number);
    return years.length ? [`${MICHELIN_LABELS[level]}: ${yearRanges(years)}`] : [];
  });
}

/** Best first; restaurants with no known history come last. */
export function michelinRank(michelin: Michelin | undefined): number {
  const status = michelinStatus(michelin);
  return status ? MICHELIN_ORDER.indexOf(status) : MICHELIN_ORDER.length;
}
