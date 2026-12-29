// Split the full dataset so the list paints before the bulky parts arrive.
// public/data/restaurants.json stays the single source; public/data/ui/ is
// generated (and git-ignored) by the dev and build commands.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

const read = (path) => JSON.parse(readFileSync(path, "utf8"));
const write = (name, value) =>
  writeFileSync(`public/data/ui/${name}.json`, JSON.stringify(value));

mkdirSync("public/data/ui", { recursive: true });

const optional = (path, fallback) => (existsSync(path) ? read(path) : fallback);

const dataset = read("public/data/restaurants.json");
const structured = optional("public/data/menus.json", { menus: {} }).menus;
const healthHistory = optional("public/data/health-history.json", { restaurants: {}, codes: {} });
const plainName = (name) =>
  name.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
const slugs = new Set(dataset.restaurants.map((restaurant) => restaurant.slug));
const reviews = Object.entries(read("reviews.json").reviews).map(([slug, review], index) => ({
  ...review,
  slug,
  rank: index + 1,
}));
const reviewBySlug = new Map(reviews.map((review) => [review.slug, review]));
// Reviews of places missing from the list they were written against wait for a name match.
const reviewByName = new Map(
  reviews.filter((review) => !slugs.has(review.slug)).map((review) => [plainName(review.name), review]),
);
const bookingLinks = optional("public/data/booking-links.json", { restaurants: {} }).restaurants;
// Menus restaurants posted for the coming season before the official list came out.
const early = optional("data/next-season-menus.json", { season: null, restaurants: {} });
const replacedTexts = {};
const overrides = read("overrides.json");
const guide = optional("data/michelin.json", { guideYear: 0, restaurants: [] });
const guideByName = new Map();
for (const place of guide.restaurants) {
  const key = plainName(place.name);
  // The guide has had a few places with the same name; those need an override.
  guideByName.set(key, guideByName.has(key) ? null : place);
}
function michelinFor({ slug, name }) {
  const names = overrides.michelin[slug]?.names ?? [name];
  const awards = Object.assign({}, ...names.map((entry) => guideByName.get(plainName(entry))?.awards ?? {}));
  if (!Object.keys(awards).length) return undefined;
  return { current: awards[guide.guideYear] ?? null, guideYear: guide.guideYear, awards };
}
const listSeason = dataset.event.name.replace(/^NYC Restaurant Week\s*/i, "");
for (const restaurant of dataset.restaurants) {
  restaurant.michelin = michelinFor(restaurant);
  const fixedHealth = overrides.health[restaurant.slug];
  if (restaurant.healthInspection?.camis === fixedHealth?.camis && fixedHealth) {
    restaurant.healthInspection.matchNote = fixedHealth.why;
  }
}
// Research notes join the review of the same restaurant: newest first, a few of each.
const notes = {};
for (const row of optional("data/evidence.json", { rows: [] }).rows) {
  if (row.kind !== "quality") (notes[row.slug] ??= []).push(row);
}
const NOTES_SHOWN = 5;
function opinions(slug, given, liked) {
  const links = new Set(given.map(({ url }) => url));
  const rows = (notes[slug] ?? [])
    // A good deal in any week is a reason not to wait for this one.
    .filter((row) => row.kind !== "year_round_deal" || row.sentiment === "bad")
    .filter((row) => (row.sentiment === "good") === liked && !links.has(row.url))
    .sort((a, b) => (a.seen === "snippet") - (b.seen === "snippet") || (b.date ?? "").localeCompare(a.date ?? ""));
  const added = [];
  const perSource = {};
  for (const { who, note, url } of rows) {
    if (added.length === NOTES_SHOWN) break;
    perSource[url] = (perSource[url] ?? 0) + 1;
    if (perSource[url] <= 3) added.push({ who, note, url });
  }
  return [...given, ...added];
}
const deals = {};
const menus = {};
const violations = {};
for (const restaurant of dataset.restaurants) {
  const review = reviewBySlug.get(restaurant.slug) ?? reviewByName.get(plainName(restaurant.name));
  if (review) {
    const { verdict, rank, meal, saving, savingBasis, evidence, season } = review;
    // "$45 lunch" no longer applies if the current list has no $45 meal at all.
    const reviewed = [...meal.matchAll(/\$(\d+)/g)].map((match) => Number(match[1]));
    const offered = Object.values(restaurant.mealPrices).flat();
    restaurant.deal = { verdict, rank, meal, saving, savingBasis, evidence, season };
    if (season !== listSeason) restaurant.deal.older = true;
    // A review of the coming season's menu is ahead of the list, not behind it.
    if (season !== early.season && offered.length && !reviewed.some((price) => offered.includes(price))) {
      restaurant.deal.priceGone = true;
    }
    deals[restaurant.slug] = {
      regular: review.regular,
      byRule: review.byRule,
      trackerSaving: review.trackerSaving,
      why: review.why,
      catch: review.catch,
      recommends: opinions(restaurant.slug, review.for, true),
      disagrees: opinions(restaurant.slug, review.against, false),
      links: review.links,
    };
  }
  const fixedBooking = overrides.booking[restaurant.slug];
  const takesBookings = Boolean(restaurant.reservation?.partner_id);
  if (fixedBooking) {
    restaurant.booking = {
      service: fixedBooking.service,
      url: fixedBooking.url,
      foundOn: restaurant.website,
    };
  } else if (bookingLinks[restaurant.slug]) {
    const { service, url, foundOn, confirmed } = bookingLinks[restaurant.slug];
    restaurant.booking = { service, url, foundOn, confirmed };
  } else if (takesBookings && restaurant.website) {
    // NYC Tourism's OpenTable numbers can be out of date, so an unconfirmed one is not linked.
    restaurant.booking = { service: "its website", url: restaurant.website };
  }
  const closed = overrides.closed[restaurant.slug];
  if (closed) {
    restaurant.closed = { lastDay: closed.lastDay, source: closed.source };
    delete restaurant.booking;
  }
  const badLink = overrides.menuLinkRemoved[restaurant.slug];
  if (badLink) {
    restaurant.menu.url = null;
    delete structured[restaurant.slug];
  }
  if (restaurant.menu?.text) {
    const parsed = structured[restaurant.slug];
    restaurant.menu.season = parsed?.season ?? null;
    restaurant.menu.uploaded = parsed?.uploaded ?? null;
    if (early.season !== listSeason) {
      if (parsed?.season === early.season) {
        restaurant.nextMenu = { season: early.season, url: restaurant.menu.url, onFile: true };
        // The file was replaced, so the list's own text is the older menu.
        replacedTexts[restaurant.slug] = restaurant.menu.text;
      }
    }
    menus[restaurant.slug] =
      parsed?.quality === "good"
        ? { menus: parsed.menus }
        : { text: parsed?.text ?? restaurant.menu.text };
    delete restaurant.menu.text;
  }
  const posted = early.restaurants[restaurant.slug];
  if (posted && early.season !== listSeason && !restaurant.nextMenu) {
    restaurant.nextMenu = { season: early.season, url: posted.url, offer: posted.offer };
  }
  if (restaurant.healthInspection?.violations?.length) {
    violations[restaurant.slug] = restaurant.healthInspection.violations;
    delete restaurant.healthInspection.violations;
  }
}
write("list", dataset);
write("deals", deals);
write("menus", menus);
write("violations", violations);

write("health-history", healthHistory);

const history = optional("public/data/history.json", {
  generatedAt: "",
  seasons: [],
  restaurants: {},
});
const pastMenus = optional("public/data/history-menus.json", {});
const listSeasonId = listSeason.toLowerCase().replace(/\s+/g, "-");
for (const [slug, text] of Object.entries(replacedTexts)) (pastMenus[slug] ??= {})[listSeasonId] = text;
for (const [slug, entry] of Object.entries(history.restaurants)) {
  for (const [season, record] of Object.entries(entry.seasons)) {
    if (record.menuText) (pastMenus[slug] ??= {})[season] = record.menuText;
    delete record.menuText;
    record.hasMenuText = Boolean(pastMenus[slug]?.[season]);
  }
}
write("history", history);
write("history-menus", pastMenus);
console.log(
  `UI data: ${dataset.restaurants.length} restaurants, ${Object.keys(deals).length} deal reviews, ${Object.keys(menus).length} menus, ${history.seasons.length} seasons`,
);
