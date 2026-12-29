"use client";

import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  CircleHelp,
  Crosshair,
  Heart,
  LayoutGrid,
  List,
  LoaderCircle,
  LocateFixed,
  Map as MapIcon,
  Search,
  SlidersHorizontal,
  SquareSplitHorizontal,
  UtensilsCrossed,
  X,
} from "lucide-react";
import AboutDeals from "./about-deals";
import CompareDialog from "./compare-dialog";
import DetailDrawer from "./detail-drawer";
import FilterPanel, { type ExplorerFacets, type FacetOption } from "./filter-panel";
import MapView from "./map-view";
import RestaurantCard from "./restaurant-card";
import { EVIDENCE_LABELS, VERDICT_LABELS, compareDeals, verdictOf } from "@/lib/deals";
import { loadData, useData } from "@/lib/data";
import {
  HEALTH_GRADE_ORDER,
  displayCollection,
  displayHealthGrade,
  displayWeek,
  mealPeriodMatches,
  mealPrices,
  isNearNewYork,
  menuMatch,
  minimumPrice,
  priceLevel,
  restaurantDistance,
  searchScore,
  usualPrice,
} from "@/lib/explorer";
import { MICHELIN_LABELS, michelinRank, michelinStatus } from "@/lib/michelin";
import { CHANGE_LABELS, changeSince, type HistoryData, type SeasonChange } from "@/lib/history";
import { menuPlainText, type MenuDoc } from "@/lib/menu";
import { NEXT_SEASON, formatDay, seasonId, seasonLabel, seasonNotice } from "@/lib/season";
import {
  EMPTY_FILTERS,
  type FilterState,
  type LocationPoint,
  type Restaurant,
  type RestaurantDataset,
  type SortMode,
  type ViewMode,
} from "@/lib/types";

// Kept from the first release so existing saved lists survive.
const SAVED_KEY = "nyc-rw-2026-saved";
const PAGE = 30;
const SORTS: Array<[SortMode, string]> = [
  ["best-match", "Best deals"],
  ["saving", "Biggest estimated saving"],
  ["name", "Name A–Z"],
  ["price", "Lowest price"],
  ["splurge", "Usually most expensive"],
  ["distance", "Closest to me"],
  ["weeks", "Most weeks"],
  ["neighborhood", "Neighborhood"],
  ["health-grade", "Health grade"],
  ["health-score", "Fewest violation points"],
  ["michelin", "Michelin distinction"],
];
const VIEWS: Array<[ViewMode, string, typeof List]> = [
  ["list", "List", LayoutGrid],
  ["split", "List and map", SquareSplitHorizontal],
  ["map", "Map", MapIcon],
];

type ListKey = {
  [K in keyof FilterState]: FilterState[K] extends string[] ? K : never;
}[keyof FilterState];

/** Filter field, URL parameter. Order sets the order of the active chips. */
const LIST_FILTERS: Array<[ListKey, string]> = [
  ["deals", "deal"],
  ["evidence", "checked"],
  ["michelin", "michelin"],
  ["nextMenus", "newmenu"],
  ["boroughs", "borough"],
  ["neighborhoods", "neighborhood"],
  ["cuisines", "cuisine"],
  ["lunchPrices", "lunch-price"],
  ["dinnerPrices", "dinner-price"],
  ["mealPeriods", "meal"],
  ["changes", "change"],
  ["usualPrices", "usual"],
  ["weeks", "week"],
  ["collections", "collection"],
  ["accessibility", "access"],
  ["dietaryNeeds", "diet"],
  ["amenities", "amenity"],
  ["healthGrades", "grade"],
];
const QUICK_FILTERS: Array<[ListKey, string, string]> = [
  ["deals", "book", "Worth booking"],
  ["deals", "catch", "Good with a catch"],
  ["nextMenus", NEXT_SEASON.label, `${NEXT_SEASON.label} menu is out`],
  ["lunchPrices", "30", "$30 lunch"],
  ["lunchPrices", "45", "$45 lunch"],
  ["dinnerPrices", "45", "$45 dinner"],
  ["dinnerPrices", "60", "$60 dinner"],
  ["mealPeriods", "sunday-lunch", "Sunday brunch"],
  ["usualPrices", "$$$$$", "Priciest places (5 of 5)"],
  ["changes", "down", "Price went down"],
  ["michelin", "1", "Michelin star"],
  ["michelin", "bib", "Bib Gourmand"],
  ["healthGrades", "A", "Health grade A"],
];

function countFacet(
  restaurants: Restaurant[],
  readValues: (restaurant: Restaurant) => string[],
): FacetOption[] {
  const counts = new Map<string, number>();
  restaurants.forEach((restaurant) => {
    new Set(readValues(restaurant)).forEach((value) => {
      if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
    });
  });
  return [...counts.entries()]
    .map(([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
}

function activeFilterCount(filters: FilterState): number {
  return (
    LIST_FILTERS.reduce((total, [key]) => total + filters[key].length, 0) +
    Number(filters.healthScoreMin !== null || filters.healthScoreMax !== null) +
    Number(filters.hasMenu) +
    Number(filters.hasReservation) +
    Number(filters.savedOnly) +
    Number(filters.maxDistance !== null)
  );
}

function numberParam(params: URLSearchParams, key: string): number | null {
  const raw = params.get(key);
  return raw === null || raw === "" || !Number.isFinite(Number(raw)) ? null : Number(raw);
}

type Settings = {
  query: string;
  sort: SortMode;
  view: ViewMode;
  filters: FilterState;
  filtersOpen: boolean;
  detailSlug: string | null;
};

function initialBrowserSettings(): Settings {
  const settings: Settings = {
    query: "",
    sort: "best-match",
    view: "split",
    filters: EMPTY_FILTERS,
    filtersOpen: false,
    detailSlug: null,
  };
  if (typeof window === "undefined") return settings;
  const params = new URLSearchParams(window.location.search);
  const filters: FilterState = {
    ...EMPTY_FILTERS,
    healthScoreMin: numberParam(params, "score-min"),
    healthScoreMax: numberParam(params, "score-max"),
    hasMenu: params.get("menu") === "1",
    hasReservation: params.get("reservation") === "1",
    savedOnly: params.get("saved") === "1",
    maxDistance: numberParam(params, "radius"),
  };
  for (const [key, param] of LIST_FILTERS) {
    filters[key] = params.get(param)?.split("|").filter(Boolean) ?? [];
  }
  return {
    query: params.get("q") ?? "",
    view: VIEWS.find(([view]) => view === params.get("view"))?.[0] ?? "split",
    sort: SORTS.find(([sort]) => sort === params.get("sort"))?.[0] ?? "best-match",
    filters,
    filtersOpen: window.innerWidth >= 1400,
    detailSlug: params.get("r"),
  };
}

function initialSavedRestaurants(): Set<string> {
  if (typeof window === "undefined") return new Set();
  try {
    const stored = window.localStorage.getItem(SAVED_KEY);
    return stored ? new Set(JSON.parse(stored) as string[]) : new Set();
  } catch {
    return new Set();
  }
}

function gradeRank(restaurant: Restaurant): number {
  const rank = HEALTH_GRADE_ORDER.indexOf(restaurant.healthInspection?.grade ?? "");
  return rank < 0 ? 99 : rank;
}

function sortRestaurants(
  restaurants: Restaurant[],
  sort: SortMode,
  scores: Map<string, number> | null,
): Restaurant[] {
  const featured = (item: Restaurant) =>
    item.collections.length * 20 + Number(Boolean(item.menu)) * 4 + item.weeksParticipating.length;
  const compare: Record<SortMode, (a: Restaurant, b: Restaurant) => number> = {
    "best-match": (a, b) =>
      scores
        ? (scores.get(b.slug) ?? 0) - (scores.get(a.slug) ?? 0)
        : compareDeals(a, b) || featured(b) - featured(a),
    saving: (a, b) => (b.deal?.saving ?? -999) - (a.deal?.saving ?? -999),
    name: () => 0,
    distance: (a, b) => (a.distanceMiles ?? 9999) - (b.distanceMiles ?? 9999),
    price: (a, b) => (minimumPrice(a) ?? 999) - (minimumPrice(b) ?? 999),
    splurge: (a, b) =>
      usualPrice(b).length - usualPrice(a).length ||
      (minimumPrice(a) ?? 999) - (minimumPrice(b) ?? 999),
    weeks: (a, b) => b.weeksParticipating.length - a.weeksParticipating.length,
    neighborhood: (a, b) => a.neighborhood.localeCompare(b.neighborhood),
    "health-grade": (a, b) => gradeRank(a) - gradeRank(b),
    "health-score": (a, b) =>
      (a.healthInspection?.score ?? 9999) - (b.healthInspection?.score ?? 9999),
    michelin: (a, b) => michelinRank(a.michelin) - michelinRank(b.michelin),
  };
  return [...restaurants].sort((a, b) => compare[sort](a, b) || a.name.localeCompare(b.name));
}

function filterLabel(key: keyof FilterState, value: string): string {
  if (key === "lunchPrices") return `Lunch $${value}`;
  if (key === "dinnerPrices") return `Dinner $${value}`;
  if (key === "mealPeriods") {
    return {
      "weekday-lunch": "Weekday lunch",
      "weekday-dinner": "Weekday dinner",
      "sunday-lunch": "Sunday brunch",
      "sunday-dinner": "Sunday dinner",
    }[value] ?? value;
  }
  if (key === "weeks") return displayWeek(value);
  if (key === "collections") return displayCollection(value);
  if (key === "healthGrades") return displayHealthGrade(value);
  if (key === "deals") return VERDICT_LABELS[value] ?? value;
  if (key === "evidence") return EVIDENCE_LABELS[value] ?? value;
  if (key === "nextMenus") return `${value} menu is out`;
  if (key === "michelin") return MICHELIN_LABELS[value] ?? value;
  if (key === "changes") return CHANGE_LABELS[value] ?? value;
  if (key === "usualPrices") return `Price level ${priceLevel(value)}`;
  return value;
}

export default function RestaurantExplorer() {
  const [initial] = useState(initialBrowserSettings);
  const [dataset, setDataset] = useState<RestaurantDataset | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [query, setQuery] = useState(initial.query);
  const [sort, setSort] = useState<SortMode>(initial.sort);
  const [view, setView] = useState<ViewMode>(initial.view);
  const [filters, setFilters] = useState<FilterState>(initial.filters);
  const [filtersOpen, setFiltersOpen] = useState(initial.filtersOpen);
  const [visibleState, setVisibleState] = useState({ key: "", count: PAGE });
  const [saved, setSaved] = useState<Set<string>>(initialSavedRestaurants);
  const [userLocation, setUserLocation] = useState<LocationPoint | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [hoveredSlug, setHoveredSlug] = useState<string | null>(null);
  const [detailSlug, setDetailSlug] = useState<string | null>(initial.detailSlug);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [locationPending, setLocationPending] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const resultsRegion = useRef<HTMLElement>(null);
  const loadMoreSentinel = useRef<HTMLDivElement>(null);
  const openedHere = useRef(false);
  const deferredQuery = useDeferredValue(query);

  // Menus and past seasons follow the list, so the first paint stays quick.
  const { data: menus, failed: menusFailed } = useData<Record<string, MenuDoc>>("menus", Boolean(dataset));
  const { data: history } = useData<HistoryData>("history", Boolean(dataset));

  useEffect(() => {
    loadData<RestaurantDataset>("list").then(setDataset, (error: unknown) =>
      setLoadError(error instanceof Error ? error.message : "Could not load the restaurants"),
    );
  }, []);

  useEffect(() => {
    const params = new URLSearchParams();
    if (query.trim()) params.set("q", query.trim());
    if (view !== "split") params.set("view", view);
    if (sort !== "best-match") params.set("sort", sort);
    for (const [key, param] of LIST_FILTERS) {
      if (filters[key].length) params.set(param, filters[key].join("|"));
    }
    if (filters.hasMenu) params.set("menu", "1");
    if (filters.hasReservation) params.set("reservation", "1");
    if (filters.savedOnly) params.set("saved", "1");
    if (filters.maxDistance !== null) params.set("radius", String(filters.maxDistance));
    if (filters.healthScoreMin !== null) params.set("score-min", String(filters.healthScoreMin));
    if (filters.healthScoreMax !== null) params.set("score-max", String(filters.healthScoreMax));
    if (detailSlug) params.set("r", detailSlug);
    const search = params.toString();
    window.history.replaceState(
      window.history.state,
      "",
      search ? `?${search}` : window.location.pathname,
    );
  }, [detailSlug, filters, query, sort, view]);

  useEffect(() => {
    const onPopState = () => {
      openedHere.current = false;
      setDetailSlug(new URLSearchParams(window.location.search).get("r"));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2800);
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    const focusSearch = (event: KeyboardEvent) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName ?? "");
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey || typing) return;
      if (document.querySelector("dialog[open]")) return;
      event.preventDefault();
      searchInput.current?.focus();
    };
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, []);

  const restaurants = useMemo(() => dataset?.restaurants ?? [], [dataset]);
  const label = dataset ? seasonLabel(dataset) : "";
  const currentId = seasonId(label);
  const changes = useMemo(
    () =>
      new Map<string, SeasonChange>(
        restaurants.map((restaurant) => [
          restaurant.slug,
          changeSince(restaurant, history, currentId),
        ]),
      ),
    [currentId, history, restaurants],
  );
  const previousLabel = useMemo(() => {
    const index = history?.seasons.findIndex((season) => season.id === currentId) ?? -1;
    return index > 0 ? (history?.seasons[index - 1].label ?? null) : null;
  }, [currentId, history]);
  const menuTexts = useMemo(() => {
    const texts = new Map<string, string>();
    for (const [slug, doc] of Object.entries(menus ?? {})) texts.set(slug, menuPlainText(doc));
    return texts;
  }, [menus]);

  const facets = useMemo<ExplorerFacets>(() => {
    const scores = restaurants.flatMap((restaurant) => restaurant.healthInspection?.score ?? []);
    return {
      boroughs: countFacet(restaurants, (item) => [item.borough]),
      neighborhoods: countFacet(restaurants, (item) => [item.neighborhood]),
      cuisines: countFacet(restaurants, (item) => item.cuisines),
      weeks: countFacet(restaurants, (item) => item.weeksParticipating),
      collections: countFacet(restaurants, (item) => item.collections),
      accessibility: countFacet(restaurants, (item) => item.accessibility),
      dietaryNeeds: countFacet(restaurants, (item) => item.dietaryNeeds),
      amenities: countFacet(restaurants, (item) => item.amenities),
      healthGrades: countFacet(restaurants, (item) =>
        item.healthInspection ? [item.healthInspection.grade] : [],
      ),
      deals: countFacet(restaurants, (item) => [verdictOf(item)]),
      evidence: countFacet(restaurants, (item) => (item.deal ? [item.deal.evidence] : [])),
      nextMenus: countFacet(restaurants, (item) => [item.nextMenu?.season ?? ""]),
      michelin: countFacet(restaurants, (item) => [michelinStatus(item.michelin) ?? ""]),
      usualPrices: countFacet(restaurants, (item) => [usualPrice(item)]),
      changes: countFacet(restaurants, (item) => {
        const status = changes.get(item.slug)?.status ?? "unknown";
        return status === "unknown" ? [] : [status];
      }),
      healthScoreRange: scores.length
        ? { min: Math.min(...scores), max: Math.max(...scores) }
        : null,
    };
  }, [changes, restaurants]);

  const located = useMemo(
    () =>
      userLocation
        ? restaurants.map((restaurant) => {
            const distance = restaurantDistance(restaurant, userLocation);
            return distance === null ? restaurant : { ...restaurant, distanceMiles: distance };
          })
        : restaurants,
    [restaurants, userLocation],
  );

  const results = useMemo(() => {
    const searching = Boolean(deferredQuery.trim());
    const scores = new Map<string, number>();
    const matches = located.filter((item) => {
      if (searching) {
        const score = searchScore(item, deferredQuery, menuTexts.get(item.slug));
        if (!score) return false;
        scores.set(item.slug, score);
      }
      const health = item.healthInspection;
      const values: Record<ListKey, string[]> = {
        boroughs: [item.borough],
        neighborhoods: [item.neighborhood],
        cuisines: item.cuisines,
        lunchPrices: mealPrices(item, "lunch").map(String),
        dinnerPrices: mealPrices(item, "dinner").map(String),
        mealPeriods: filters.mealPeriods.filter((period) => mealPeriodMatches(item, period)),
        changes: [changes.get(item.slug)?.status ?? "unknown"],
        deals: [verdictOf(item)],
        evidence: item.deal ? [item.deal.evidence] : [],
        nextMenus: [item.nextMenu?.season ?? ""],
        michelin: [michelinStatus(item.michelin) ?? ""],
        usualPrices: [usualPrice(item)],
        weeks: item.weeksParticipating,
        collections: item.collections,
        accessibility: item.accessibility,
        dietaryNeeds: item.dietaryNeeds,
        amenities: item.amenities,
        healthGrades: health ? [health.grade] : [],
      };
      if (LIST_FILTERS.some(([key]) => filters[key].length && !filters[key].some((value) => values[key].includes(value))))
        return false;
      if (filters.healthScoreMin !== null || filters.healthScoreMax !== null) {
        const score = health?.score;
        if (typeof score !== "number") return false;
        if (score < (filters.healthScoreMin ?? -1) || score > (filters.healthScoreMax ?? 9999)) return false;
      }
      if (filters.hasMenu && !item.menu) return false;
      if (filters.hasReservation && !item.booking) return false;
      if (filters.savedOnly && !saved.has(item.slug)) return false;
      return filters.maxDistance === null || (item.distanceMiles ?? 9999) <= filters.maxDistance;
    });
    return sortRestaurants(matches, sort, searching ? scores : null);
  }, [changes, deferredQuery, filters, located, menuTexts, saved, sort]);

  const bySlug = useMemo(() => new Map(located.map((item) => [item.slug, item])), [located]);
  const selected = selectedSlug ? (bySlug.get(selectedSlug) ?? null) : null;
  const detail = detailSlug ? (bySlug.get(detailSlug) ?? null) : null;
  const savedRestaurants = useMemo(
    () => located.filter((item) => saved.has(item.slug)),
    [located, saved],
  );
  const activeCount = activeFilterCount(filters);
  const resultsKey = JSON.stringify([filters, deferredQuery, sort]);
  const visibleCount = visibleState.key === resultsKey ? visibleState.count : PAGE;

  // A new search or filter starts at the top of its results.
  useEffect(() => {
    resultsRegion.current?.scrollTo({ top: 0 });
  }, [resultsKey]);

  useEffect(() => {
    const sentinel = loadMoreSentinel.current;
    if (!sentinel || visibleCount >= results.length) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) setVisibleState({ key: resultsKey, count: visibleCount + PAGE });
      },
      { root: resultsRegion.current, rootMargin: "600px 0px" },
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [results.length, resultsKey, view, visibleCount]);

  const toggleSaved = useCallback((slug: string) => {
    setSaved((current) => {
      const next = new Set(current);
      if (!next.delete(slug)) next.add(slug);
      try {
        window.localStorage.setItem(SAVED_KEY, JSON.stringify([...next]));
      } catch {
        // Saving remains available in memory if storage is disabled.
      }
      return next;
    });
  }, []);

  const openDetail = useCallback((slug: string) => {
    // One history entry per visit, so Back closes the drawer.
    if (!openedHere.current) {
      window.history.pushState(window.history.state, "", window.location.href);
      openedHere.current = true;
    }
    setComparing(false);
    setSelectedSlug(slug);
    setDetailSlug(slug);
  }, []);

  const closeDetail = useCallback(() => {
    if (openedHere.current) window.history.back();
    else setDetailSlug(null);
  }, []);

  const requestLocation = useCallback(() => {
    if (!navigator.geolocation) {
      setToast("This browser does not share its location.");
      return;
    }
    setLocationPending(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setUserLocation({ lat: position.coords.latitude, lon: position.coords.longitude });
        setLocationPending(false);
        setSort("distance");
        setToast(
          isNearNewYork({ lat: position.coords.latitude, lon: position.coords.longitude })
            ? "Sorted by distance from you."
            : "You seem to be outside the New York area, so the map stays on the city.",
        );
      },
      (error) => {
        setLocationPending(false);
        setSort((current) => (current === "distance" ? "best-match" : current));
        setToast(
          error.code === error.PERMISSION_DENIED
            ? "Location is blocked for this site in your browser."
            : "Your location could not be found.",
        );
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 300000 },
    );
  }, []);

  const share = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setToast("Link copied.");
    } catch {
      setToast("Copy the address from your browser to share this.");
    }
  }, []);

  const toggleList = (key: ListKey, value: string) =>
    setFilters((current) => ({
      ...current,
      [key]: current[key].includes(value)
        ? current[key].filter((entry) => entry !== value)
        : [...current[key], value],
    }));

  const chips: Array<{ id: string; label: string; remove: () => void }> = [
    ...LIST_FILTERS.flatMap(([key]) =>
      filters[key].map((value) => ({
        id: `${key}-${value}`,
        label: filterLabel(key, value),
        remove: () => toggleList(key, value),
      })),
    ),
    ...(
      [
        ["hasMenu", "Has a menu"],
        ["hasReservation", "Books online"],
        ["savedOnly", "Saved"],
      ] as const
    )
      .filter(([key]) => filters[key])
      .map(([key, text]) => ({
        id: key,
        label: text,
        remove: () => setFilters((current) => ({ ...current, [key]: false })),
      })),
  ];
  if (filters.maxDistance !== null) {
    chips.push({
      id: "distance",
      label: `Within ${filters.maxDistance} mi`,
      remove: () => setFilters((current) => ({ ...current, maxDistance: null })),
    });
  }
  if (filters.healthScoreMin !== null || filters.healthScoreMax !== null) {
    const low = filters.healthScoreMin;
    const high = filters.healthScoreMax;
    chips.push({
      id: "score",
      label: low === null ? `${high} points or fewer` : high === null ? `${low} points or more` : `${low}–${high} points`,
      remove: () =>
        setFilters((current) => ({ ...current, healthScoreMin: null, healthScoreMax: null })),
    });
  }

  if (loadError) {
    return (
      <main className="load-state">
        <h1>The restaurant list could not be loaded.</h1>
        <p>{loadError}</p>
        <button type="button" className="button button-primary" onClick={() => window.location.reload()}>
          Try again
        </button>
      </main>
    );
  }
  if (!dataset) {
    return (
      <main className="load-state">
        <LoaderCircle className="spin" size={26} />
        <p>Loading restaurants…</p>
      </main>
    );
  }

  const notice = seasonNotice(dataset);
  const resetAll = () => {
    setFilters(EMPTY_FILTERS);
    setQuery("");
  };
  const locationIcon = locationPending ? (
    <LoaderCircle size={17} className="spin" />
  ) : userLocation ? (
    <LocateFixed size={17} />
  ) : (
    <Crosshair size={17} />
  );

  return (
    <main className="app">
      <header className="app-header">
        <h1 className="brand">
          <UtensilsCrossed size={20} aria-hidden="true" />
          <span>Restaurant Week <small>{label}</small></span>
        </h1>
        <label className="search">
          <Search size={18} aria-hidden="true" />
          <input
            ref={searchInput}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Restaurant, dish, cuisine or area"
            aria-label="Search restaurants, dishes, cuisines and areas"
          />
          {query ? (
            <button type="button" onClick={() => setQuery("")} aria-label="Clear search">
              <X size={17} />
            </button>
          ) : null}
        </label>
        <div className="header-actions">
          <button type="button" className="button near-me" onClick={requestLocation} aria-pressed={Boolean(userLocation)}>
            {locationIcon} <span>Near me</span>
          </button>
          <button
            type="button"
            className="button"
            aria-pressed={filters.savedOnly}
            onClick={() => setFilters((current) => ({ ...current, savedOnly: !current.savedOnly }))}
          >
            <Heart size={17} fill={filters.savedOnly ? "currentColor" : "none"} />
            <span>Saved</span> {saved.size ? <b>{saved.size}</b> : null}
          </button>
        </div>
      </header>

      {notice ? (
        <p className="notice">
          {notice.main} <span className="notice-more">{notice.more} </span>
          <a href={NEXT_SEASON.url} target="_blank" rel="noreferrer">Official page</a>
        </p>
      ) : null}

      <nav className="toolbar" aria-label="Filters and view">
        <button
          type="button"
          className="button"
          aria-expanded={filtersOpen}
          onClick={() => setFiltersOpen((open) => !open)}
        >
          <SlidersHorizontal size={16} /> Filters {activeCount ? <b>{activeCount}</b> : null}
        </button>
        <div className="quick-filters">
          {QUICK_FILTERS.filter(
            ([key, value]) =>
              key !== "changes" || facets.changes.some((option) => option.value === value),
          ).map(([key, value, text]) => (
            <button
              type="button"
              key={`${key}-${value}`}
              className="chip"
              aria-pressed={filters[key].includes(value)}
              onClick={() => toggleList(key, value)}
            >
              {text}
            </button>
          ))}
        </div>
        <div className="view-toggle" role="group" aria-label="View">
          {VIEWS.map(([id, text, Icon]) => (
            <button
              type="button"
              key={id}
              className={`view-${id}-button`}
              aria-pressed={view === id}
              aria-label={text}
              title={text}
              onClick={() => setView(id)}
            >
              <Icon size={17} />
            </button>
          ))}
        </div>
      </nav>

      <div className={`app-body view-${view} ${filtersOpen ? "filters-open" : ""}`}>
        {filtersOpen ? (
          <>
            <div className="filter-backdrop" onClick={() => setFiltersOpen(false)} />
            <FilterPanel
              filters={filters}
              facets={facets}
              activeCount={activeCount}
              resultCount={results.length}
              comparedWith={previousLabel}
              hasLocation={Boolean(userLocation)}
              onChange={setFilters}
              onReset={() => setFilters(EMPTY_FILTERS)}
              onClose={() => setFiltersOpen(false)}
              onRequestLocation={requestLocation}
            />
          </>
        ) : null}

        <section ref={resultsRegion} className="results" aria-label="Restaurants">
          <div className="results-head">
            <p aria-live="polite">
              <strong>{results.length.toLocaleString()}</strong> restaurant{results.length === 1 ? "" : "s"}
            </p>
            <button
              type="button"
              className="icon-button about-link"
              onClick={() => setAboutOpen(true)}
              aria-label="How deals are rated"
              title="How deals are rated"
            >
              <CircleHelp size={18} />
            </button>
            {filters.savedOnly && savedRestaurants.length > 1 ? (
              <button type="button" className="button" onClick={() => setComparing(true)}>
                Compare
              </button>
            ) : null}
            <label className="sort">
              <span>Sort by</span>
              <select
                value={sort}
                onChange={(event) => {
                  const next = event.target.value as SortMode;
                  if (next === "distance" && !userLocation) requestLocation();
                  setSort(next);
                }}
              >
                {SORTS.map(([value, text]) => (
                  <option key={value} value={value}>
                    {value === "best-match" && query ? "Best match" : text}
                  </option>
                ))}
              </select>
              <ChevronDown size={15} aria-hidden="true" />
            </label>
          </div>

          {chips.length ? (
            <div className="active-filters">
              {chips.map((chip) => (
                <button type="button" key={chip.id} className="chip" onClick={chip.remove} aria-label={`Remove filter: ${chip.label}`}>
                  {chip.label} <X size={13} />
                </button>
              ))}
              <button type="button" className="text-link" onClick={() => setFilters(EMPTY_FILTERS)}>
                Clear all
              </button>
            </div>
          ) : null}

          {results.length ? (
            <>
              <div className="card-grid">
                {results.slice(0, visibleCount).map((restaurant) => (
                  <RestaurantCard
                    key={restaurant.slug}
                    restaurant={restaurant}
                    change={changes.get(restaurant.slug) as SeasonChange}
                    dishMatch={menuMatch(restaurant, deferredQuery, menuTexts.get(restaurant.slug))}
                    saved={saved.has(restaurant.slug)}
                    selected={selectedSlug === restaurant.slug}
                    onOpen={() => openDetail(restaurant.slug)}
                    onHover={setHoveredSlug}
                    onToggleSaved={() => toggleSaved(restaurant.slug)}
                  />
                ))}
              </div>
              {visibleCount < results.length ? (
                <div ref={loadMoreSentinel} className="load-more">
                  <LoaderCircle size={17} className="spin" aria-hidden="true" /> Loading more
                </div>
              ) : (
                <footer className="data-note">
                  Restaurant list from NYC Tourism, saved {formatDay(dataset.generatedAt, true)}.
                  {dataset.healthInspectionsUpdatedAt
                    ? ` Health grades from NYC Health, checked ${formatDay(dataset.healthInspectionsUpdatedAt, true)}.`
                    : ""}{" "}
                  Confirm prices and menus with the restaurant before you go.
                </footer>
              )}
            </>
          ) : (
            <div className="empty">
              <h2>{filters.savedOnly && !saved.size ? "Nothing saved yet" : "No restaurants match"}</h2>
              <p>
                {filters.savedOnly && !saved.size
                  ? "Tap the heart on a restaurant to keep it here and compare your picks."
                  : query && !menus && !menusFailed
                    ? "Menus are still loading, so dish searches may be incomplete."
                    : "Remove a filter or try fewer words."}
              </p>
              <button type="button" className="button button-primary" onClick={resetAll}>
                Show all restaurants
              </button>
            </div>
          )}
        </section>

        <div className="map-region">
          <MapView
            restaurants={results}
            selected={selected}
            hoveredSlug={hoveredSlug}
            userLocation={userLocation}
            maxDistance={filters.maxDistance}
            saved={saved}
            onSelect={setSelectedSlug}
            onOpenDetails={(restaurant) => openDetail(restaurant.slug)}
            onRequestLocation={requestLocation}
            onToggleSaved={toggleSaved}
            layoutKey={`${view}-${filtersOpen}`}
          />
        </div>
      </div>

      <button type="button" className="button mobile-view-button" onClick={() => setView(view === "map" ? "list" : "map")}>
        {view === "map" ? <List size={17} /> : <MapIcon size={17} />}
        {view === "map" ? "List" : "Map"}
      </button>

      {aboutOpen ? <AboutDeals onClose={() => setAboutOpen(false)} /> : null}
      {comparing ? (
        <CompareDialog
          restaurants={savedRestaurants}
          menus={menus}
          changes={changes}
          eventEnd={dataset.event.official_program_end}
          onClose={() => setComparing(false)}
          onOpen={openDetail}
          onRemove={toggleSaved}
        />
      ) : null}
      {detail ? (
        <DetailDrawer
          key={detail.slug}
          restaurant={detail}
          change={changes.get(detail.slug) as SeasonChange}
          history={history}
          seasonId={currentId}
          seasonLabel={label}
          eventEnd={dataset.event.official_program_end}
          menu={menus?.[detail.slug]}
          menusLoading={!menus && !menusFailed}
          menusFailed={menusFailed}
          healthCheckedAt={dataset.healthInspectionsUpdatedAt}
          saved={saved.has(detail.slug)}
          onClose={closeDetail}
          onShare={share}
          onToggleSaved={() => toggleSaved(detail.slug)}
        />
      ) : null}

      <div className="toast" role="status">{toast ? <span>{toast}</span> : null}</div>
    </main>
  );
}
