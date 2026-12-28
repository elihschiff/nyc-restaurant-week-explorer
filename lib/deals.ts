export type Verdict = "book" | "catch" | "mixed" | "skip";
export type Evidence = "menu" | "tracker" | "claims";

/** The part of a deal review that travels with the list. */
export type DealSummary = {
  verdict: Verdict;
  rank: number;
  meal: string;
  saving: number | null;
  /** own: the restaurant's own price; best: priciest dishes, per prix.nyc; third: secondhand. */
  savingBasis: "own" | "best" | "third" | "none";
  evidence: Evidence;
  /** The Restaurant Week the review looked at. */
  season: string;
  /** The review is from a different season than the list being shown. */
  older?: boolean;
  /** None of the prices reviewed are on the current list. */
  priceGone?: boolean;
};

export type DealOpinion = { who: string; note: string; url: string };

/** The rest, loaded from data/ui/deals.json. */
export type DealReview = {
  /** True when the verdict follows from the saving alone and nobody weighed it up. */
  byRule: boolean;
  trackerSaving: number | null;
  regular: string;
  why: string;
  catch: string;
  recommends: DealOpinion[];
  disagrees: DealOpinion[];
  links: Array<{ label: string; url: string }>;
  winter2027: { status: string; note: string; url: string };
};

export const UNREVIEWED = "unreviewed";

export const VERDICT_LABELS: Record<string, string> = {
  book: "Worth booking",
  catch: "Good with a catch",
  mixed: "Mixed",
  [UNREVIEWED]: "Not reviewed",
  skip: "Skip",
};

export const EVIDENCE_LABELS: Record<string, string> = {
  menu: "AI read the menu",
  tracker: "Price estimate only",
  claims: "Other people’s word only",
};

export const VERDICT_HELP: Array<[string, string]> = [
  ["book", "A real price gap, a lot of food, or strong first-hand praise."],
  ["catch", "Worth it if you know the limit, which is written on the restaurant’s page."],
  ["mixed", "Thin or conflicting evidence, or a small saving."],
  ["skip", "Little or no saving, or a bad report."],
];

export function verdictOf(item: { deal?: DealSummary }): string {
  return item.deal?.verdict ?? UNREVIEWED;
}

/** Best deals first; places nobody reviewed sit above the ones to skip. */
export function compareDeals(a: { deal?: DealSummary }, b: { deal?: DealSummary }): number {
  const order = Object.keys(VERDICT_LABELS);
  return (
    order.indexOf(verdictOf(a)) - order.indexOf(verdictOf(b)) ||
    (a.deal?.rank ?? 0) - (b.deal?.rank ?? 0)
  );
}

export function savingText(deal: DealSummary): string {
  if (deal.saving === null) return "";
  if (deal.saving < 0) return `costs about $${-deal.saving} more than usual`;
  if (deal.saving === 0) return "no saving";
  return `${deal.savingBasis === "best" ? "saves up to" : "saves about"} $${deal.saving}`;
}
