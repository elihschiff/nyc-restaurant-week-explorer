import assert from "node:assert/strict";
import { bookingUrl } from "../lib/booking.ts";
import { billFor } from "../lib/bill.ts";
import { compareDeals, savingText, type DealSummary } from "../lib/deals.ts";
import { test } from "node:test";
import { changeSince, compareMenus, type HistoryData } from "../lib/history.ts";
import { menuMatch, mealPeriodMatches, priceLevel, searchScore, weekSummary, scoreDisagrees } from "../lib/explorer.ts";
import { seasonNotice } from "../lib/season.ts";

const base = {
  name: "Café Boulud",
  slug: "cafe-boulud",
  borough: "Manhattan",
  neighborhood: "Upper East Side",
  summary: null,
  description: null,
  cuisines: ["French"],
  dietaryNeeds: [],
  amenities: [],
  costCategories: ["$$$$", "Gift Cards Available"],
  mealPrices: { dinner: [60], sunday_dinner: [60] },
  reservation: { partner: "OpenTable", partner_id: "123" },
} as never;

const season = (id: string, listing: "complete" | "partial") => ({
  id, label: id, start: "", end: "", listing, restaurants: 1, withMenus: 0, source: "",
});
const record = (mealPrices: Record<string, number[]> | null) => ({
  mealPrices, weeks: null, menuUrl: null, sourceUrl: null,
});
const history = (listing: "complete" | "partial", entry?: Record<string, number[]> | null) =>
  ({
    generatedAt: "",
    seasons: [season("old", listing), season("now", "complete")],
    restaurants:
      entry === undefined
        ? {}
        : { "cafe-boulud": { name: "", seasons: { old: record(entry) } } },
  }) as HistoryData;

test("search ignores accents and needs every word", () => {
  assert.ok(searchScore(base, "cafe boulud") > 0);
  assert.ok(searchScore(base, "french upper east") > 0);
  assert.equal(searchScore(base, "french brooklyn"), 0);
  assert.equal(searchScore(base, "duck"), 0);
  assert.ok(searchScore(base, "french duck", "Roast DUCK breast") > 0);
});

test("a menu match shows the dish", () => {
  assert.equal(menuMatch(base, "french duck", "Soup\nRoast  Duck breast"), "Roast Duck breast");
  assert.equal(menuMatch(base, "french", "French toast"), null);
});

test("weekday dinner does not count Sunday-only dinner", () => {
  const sunday = { mealPrices: { sunday_dinner: [60] } } as never;
  assert.equal(mealPeriodMatches(sunday, "weekday-dinner"), false);
  assert.equal(mealPeriodMatches(sunday, "sunday-dinner"), true);
});

test("booking links carry the plan only where the service supports it", () => {
  const plan = { date: "2027-01-20", time: "19:30", people: 4 };
  const at = (service: string, url: string) => bookingUrl({ service, url }, plan);
  assert.equal(
    at("OpenTable", "https://www.opentable.com/restaurant/profile/1"),
    "https://www.opentable.com/restaurant/profile/1?dateTime=2027-01-20T19%3A30&covers=4",
  );
  assert.equal(at("Resy", "https://resy.com/cities/ny/x"), "https://resy.com/cities/ny/x?date=2027-01-20&seats=4");
  assert.equal(at("Tock", "https://www.exploretock.com/x"), "https://www.exploretock.com/x");
  assert.equal(bookingUrl({ service: "Resy", url: "https://resy.com/x" }, { ...plan, date: "" }), "https://resy.com/x");
});

test("weeks collapse to one line", () => {
  const all = ["Week 1 (July 20 - July 26)", "Week 2 (July 27 - Aug 2)", "Week 3 (Aug 3 - Aug 9)", "Week 4 (Aug 10 - Aug 16)", "Week 5 (Aug 17 - Aug 23)", "Week 6 (Aug 24 - Aug 31)", "Week 7 (Sept 1 - Sept 6)"];
  const summary = (...numbers: number[]) => weekSummary(numbers.map((n) => all[n - 1]), "2026-08-16");
  assert.equal(summary(1, 2, 3, 4), "The whole event, July 20 to Aug 16");
  assert.equal(summary(4, 2, 1, 3, 5, 6), "The whole event, and extended to Aug 31");
  assert.equal(summary(1, 2, 3, 4, 5, 6, 7), "The whole event, and extended to Sept 6");
  assert.equal(summary(1, 2, 3), "Only July 20 to Aug 9");
  assert.equal(summary(1, 3, 4), "Only July 20 to July 26, and Aug 3 to Aug 16");
});

test("price levels are numbered", () => assert.equal(priceLevel("$$$$"), "4 of 5 ($$$$)"));

test("price changes compare the same meal", () => {
  const down = changeSince(base, history("complete", { dinner: [75], lunch: [45] }), "now");
  assert.equal(down.status, "down");
  assert.deepEqual(down.moves, [{ meal: "dinner", from: 75, to: 60 }]);
  assert.deepEqual(down.dropped, ["lunch"]);
  assert.deepEqual(down.added, ["sunday_dinner"]);
  assert.equal(changeSince(base, history("complete", { dinner: [60] }), "now").status, "same");
});

test("a partial archive never proves a restaurant is new", () => {
  assert.equal(changeSince(base, history("complete"), "now").status, "new");
  assert.equal(changeSince(base, history("partial"), "now").status, "unknown");
  assert.equal(changeSince(base, history("complete", null), "now").status, "unknown");
  assert.equal(changeSince(base, null, "now").status, "unknown");
});

test("menu comparison spots kept and new dishes", () => {
  const result = compareMenus(
    "Steak Frites\nOnion Soup",
    "STEAK FRITES, bearnaise\nSteak Frites\nLobster Roll",
  );
  assert.deepEqual(result.after.map((line) => line.shared), [false, true, false]);
  assert.deepEqual(result.before.map((line) => line.shared), [true, false]);
});

test("season notice follows the calendar", () => {
  const dataset = {
    event: { name: "NYC Restaurant Week Summer 2026", official_program_end: "2026-08-16" },
  } as never;
  assert.equal(seasonNotice(dataset, new Date("2026-08-01T12:00:00Z")), null);
  assert.match(seasonNotice(dataset, new Date("2026-12-28T12:00:00Z"))?.main ?? "", /open Jan 6/);
  assert.match(seasonNotice(dataset, new Date("2027-01-07T12:00:00Z"))?.main ?? "", /is out/);
});

test("deals sort by verdict, then rank, with unreviewed places above skips", () => {
  const deal = (verdict: "book" | "catch" | "mixed" | "skip", rank: number) => ({
    deal: { verdict, rank, meal: "", saving: null, savingBasis: "none", evidence: "menu", season: "Summer 2026" } as const,
  });
  const items: Array<{ deal?: DealSummary }> = [deal("skip", 9), {}, deal("book", 2), deal("mixed", 5), deal("book", 1), deal("catch", 3)];
  assert.deepEqual(
    items.sort(compareDeals).map((item) => item.deal?.rank ?? "none"),
    [1, 2, 3, 5, "none", 9],
  );
});

test("savings say how firm they are", () => {
  const base = { verdict: "book", rank: 1, meal: "", evidence: "menu", season: "Summer 2026" } as const;
  assert.equal(savingText({ ...base, saving: 45, savingBasis: "own" }), "saves about $45");
  assert.equal(savingText({ ...base, saving: 42, savingBasis: "best" }), "saves up to $42");
  assert.equal(savingText({ ...base, saving: -6, savingBasis: "own" }), "costs about $6 more than usual");
  assert.equal(savingText({ ...base, saving: null, savingBasis: "none" }), "");
});

test("the bill adds extras, tax and a pre-tax tip", () => {
  assert.deepEqual(billFor(60, 10, 2, 0.2), { food: 140, tax: 12.43, tip: 28, total: 180.43 });
});

test("a posted grade that the latest score would not earn is pointed out", () => {
  assert.equal(scoreDisagrees("A", 13), null);
  assert.equal(scoreDisagrees("A", 25), "B");
  assert.equal(scoreDisagrees("C", 5), "A");
  assert.equal(scoreDisagrees("Not Yet Graded", 30), null);
  assert.equal(scoreDisagrees("A", null), null);
});
