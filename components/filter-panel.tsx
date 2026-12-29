"use client";

import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import {
  Check,
  ChevronDown,
  Crosshair,
  RotateCcw,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import type { FilterState } from "@/lib/types";
import {
  BOROUGH_ORDER,
  COLLECTION_LABELS,
  HEALTH_GRADE_ORDER,
  displayHealthGrade,
  displayWeek,
  priceLevel,
} from "@/lib/explorer";
import InfoTip from "./info-tip";
import { EVIDENCE_LABELS, VERDICT_HELP, VERDICT_LABELS } from "@/lib/deals";
import { CHANGE_LABELS } from "@/lib/history";
import { MICHELIN_LABELS, MICHELIN_ORDER } from "@/lib/michelin";
import { MichelinSource } from "./michelin-view";

export type FacetOption = { value: string; count: number };

export type ExplorerFacets = {
  boroughs: FacetOption[];
  neighborhoods: FacetOption[];
  cuisines: FacetOption[];
  weeks: FacetOption[];
  collections: FacetOption[];
  accessibility: FacetOption[];
  dietaryNeeds: FacetOption[];
  amenities: FacetOption[];
  healthGrades: FacetOption[];
  usualPrices: FacetOption[];
  changes: FacetOption[];
  deals: FacetOption[];
  evidence: FacetOption[];
  michelin: FacetOption[];
  nextMenus: FacetOption[];
  healthScoreRange: { min: number; max: number } | null;
};

type ArrayFilterKey =
  | "boroughs"
  | "neighborhoods"
  | "cuisines"
  | "lunchPrices"
  | "dinnerPrices"
  | "mealPeriods"
  | "weeks"
  | "collections"
  | "accessibility"
  | "dietaryNeeds"
  | "amenities"
  | "healthGrades"
  | "usualPrices"
  | "changes"
  | "deals"
  | "evidence"
  | "michelin"
  | "nextMenus";

type FilterPanelProps = {
  filters: FilterState;
  facets: ExplorerFacets;
  activeCount: number;
  resultCount: number;
  comparedWith: string | null;
  hasLocation: boolean;
  onChange: (filters: FilterState) => void;
  onReset: () => void;
  onClose: () => void;
  onRequestLocation: () => void;
};

function FacetSection({
  title,
  options,
  selected,
  onToggle,
  searchable = false,
  defaultOpen = true,
  labelTransform,
  keepOrder = false,
  help,
}: {
  title: string;
  options: FacetOption[];
  selected: string[];
  onToggle: (value: string) => void;
  searchable?: boolean;
  defaultOpen?: boolean;
  labelTransform?: (value: string) => string;
  keepOrder?: boolean;
  help?: ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [sectionOpen, setSectionOpen] = useState(defaultOpen || selected.length > 0);
  const filtered = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase();
    const values = normalized
      ? options.filter((option) => option.value.toLocaleLowerCase().includes(normalized))
      : options;
    if (keepOrder) return values;
    return [...values].sort((a, b) => {
      const selectedDelta = Number(selected.includes(b.value)) - Number(selected.includes(a.value));
      return selectedDelta || b.count - a.count || a.value.localeCompare(b.value);
    });
  }, [keepOrder, options, query, selected]);
  if (!options.length) return null;
  const visible = expanded || query ? filtered : filtered.slice(0, 8);

  return (
    <details
      className="filter-section"
      open={sectionOpen}
      onToggle={(event) => setSectionOpen(event.currentTarget.open)}
    >
      <summary>
        <span>{title}</span>
        {selected.length ? <span className="filter-section-count">{selected.length}</span> : null}
        <ChevronDown size={15} aria-hidden="true" />
      </summary>
      <div className="filter-section-body">
        {help ? (
          <InfoTip label={title} text="What do these mean?">
            {help}
          </InfoTip>
        ) : null}
        {searchable && options.length > 8 ? (
          <label className="facet-search">
            <Search size={14} />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={`Find ${title.toLocaleLowerCase()}`}
            />
          </label>
        ) : null}
        <div className="facet-options">
          {visible.map((option) => {
            const checked = selected.includes(option.value);
            return (
              <label key={option.value} className="facet-option">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onToggle(option.value)}
                />
                <span className="facet-checkbox">{checked ? <Check size={11} /> : null}</span>
                <span className="facet-label">
                  {labelTransform ? labelTransform(option.value) : option.value}
                </span>
                <span className="facet-count">{option.count}</span>
              </label>
            );
          })}
        </div>
        {!query && filtered.length > 8 ? (
          <button
            type="button"
            className="facet-show-more"
            onClick={() => setExpanded((value) => !value)}
          >
            {expanded ? "Show less" : `Show all ${filtered.length}`}
          </button>
        ) : null}
      </div>
    </details>
  );
}

export default function FilterPanel({
  filters,
  facets,
  activeCount,
  resultCount,
  comparedWith,
  hasLocation,
  onChange,
  onReset,
  onClose,
  onRequestLocation,
}: FilterPanelProps) {
  const toggleArray = (key: ArrayFilterKey, value: string) => {
    const current = filters[key];
    onChange({
      ...filters,
      [key]: current.includes(value)
        ? current.filter((entry) => entry !== value)
        : [...current, value],
    });
  };

  const boroughs = [...facets.boroughs].sort(
    (a, b) => BOROUGH_ORDER.indexOf(a.value) - BOROUGH_ORDER.indexOf(b.value),
  );
  const healthGrades = [...facets.healthGrades].sort(
    (a, b) => {
      const indexA = HEALTH_GRADE_ORDER.indexOf(a.value);
      const indexB = HEALTH_GRADE_ORDER.indexOf(b.value);
      return (indexA < 0 ? 99 : indexA) - (indexB < 0 ? 99 : indexB);
    },
  );
  const scoreBounds = facets.healthScoreRange;
  const scoreLow = filters.healthScoreMin ?? scoreBounds?.min ?? 0;
  const scoreHigh = filters.healthScoreMax ?? scoreBounds?.max ?? 0;
  const scoreSpan = scoreBounds ? Math.max(scoreBounds.max - scoreBounds.min, 1) : 1;
  const scoreRangeStyle = scoreBounds
    ? ({
        "--score-range-low": `${((scoreLow - scoreBounds.min) / scoreSpan) * 100}%`,
        "--score-range-high": `${((scoreHigh - scoreBounds.min) / scoreSpan) * 100}%`,
      } as CSSProperties)
    : undefined;
  const scoreFilterActive =
    filters.healthScoreMin !== null || filters.healthScoreMax !== null;

  const updateScoreRange = (low: number, high: number) => {
    if (!scoreBounds) return;
    const nextLow = Math.min(Math.max(low, scoreBounds.min), high);
    const nextHigh = Math.max(Math.min(high, scoreBounds.max), nextLow);
    onChange({
      ...filters,
      healthScoreMin: nextLow === scoreBounds.min ? null : nextLow,
      healthScoreMax: nextHigh === scoreBounds.max ? null : nextHigh,
    });
  };

  return (
    <aside className="filter-panel" aria-label="Restaurant filters">
      <div className="filter-panel-header">
        <div>
          <h2>
            <SlidersHorizontal size={18} /> Filters
            {activeCount ? <span>{activeCount}</span> : null}
          </h2>
        </div>
        <button type="button" onClick={onClose} className="filter-close" aria-label="Close filters">
          <X size={19} />
        </button>
      </div>

      <div className="filter-panel-scroll">
        <FacetSection
          title="Is it a good deal?"
          options={Object.keys(VERDICT_LABELS).flatMap(
            (verdict) => facets.deals.find((option) => option.value === verdict) ?? [],
          )}
          selected={filters.deals}
          onToggle={(value) => toggleArray("deals", value)}
          labelTransform={(value) => VERDICT_LABELS[value] ?? value}
          keepOrder
          help={
            <dl>
              {VERDICT_HELP.map(([verdict, text]) => (
                <div key={verdict}>
                  <dt>{VERDICT_LABELS[verdict]}</dt>
                  <dd>{text}</dd>
                </div>
              ))}
            </dl>
          }
        />
        <section className="filter-quick-section">
          <div className="filter-mini-title">Lunch price</div>
          <div className="choice-chip-grid choice-chip-grid-three">
            {["30", "45", "60"].map((price) => (
              <button
                type="button"
                key={price}
                aria-pressed={filters.lunchPrices.includes(price)}
                onClick={() => toggleArray("lunchPrices", price)}
              >
                ${price}
              </button>
            ))}
          </div>

          <div className="filter-mini-title">Dinner price</div>
          <div className="choice-chip-grid choice-chip-grid-three">
            {["30", "45", "60"].map((price) => (
              <button
                type="button"
                key={price}
                aria-pressed={filters.dinnerPrices.includes(price)}
                onClick={() => toggleArray("dinnerPrices", price)}
              >
                ${price}
              </button>
            ))}
          </div>

          <div className="filter-mini-title">When</div>
          <div className="choice-chip-grid choice-chip-grid-two">
            {[
              ["weekday-lunch", "Weekday lunch"],
              ["weekday-dinner", "Weekday dinner"],
              ["sunday-lunch", "Sunday brunch"],
              ["sunday-dinner", "Sunday dinner"],
            ].map(([value, label]) => (
              <button
                type="button"
                key={value}
                aria-pressed={filters.mealPeriods.includes(value)}
                onClick={() => toggleArray("mealPeriods", value)}
              >
                {label}
              </button>
            ))}
          </div>
        </section>

        <FacetSection
          title="Borough"
          options={boroughs}
          selected={filters.boroughs}
          onToggle={(value) => toggleArray("boroughs", value)}
        />
        {facets.changes.length ? (
          <FacetSection
            title="Price change"
            help={
              <p>
                Compared with the latest earlier season on file for that restaurant
                {comparedWith ? `, ${comparedWith} where possible` : ""}. Restaurants with no earlier
                price on file are left out.
              </p>
            }
            options={facets.changes}
            selected={filters.changes}
            onToggle={(value) => toggleArray("changes", value)}
            labelTransform={(value) => CHANGE_LABELS[value] ?? value}
          />
        ) : null}
        <FacetSection
          title="How the deal was checked"
          options={["menu", "tracker", "claims"].flatMap(
            (kind) => facets.evidence.find((option) => option.value === kind) ?? [],
          )}
          selected={filters.evidence}
          onToggle={(value) => toggleArray("evidence", value)}
          labelTransform={(value) => EVIDENCE_LABELS[value] ?? value}
          help={
            <>
              <p>How much AI had to go on, from strongest to weakest.</p>
              <dl>
                <dt>{EVIDENCE_LABELS.menu}</dt>
                <dd>AI read the restaurant’s own Restaurant Week menu from a recent season.</dd>
                <dt>{EVIDENCE_LABELS.tracker}</dt>
                <dd>
                  The saving comes from{" "}
                  <a href="https://www.prix.nyc/" target="_blank" rel="noreferrer">prix.nyc</a>, a
                  site that compares regular prices. AI did not check the menu closely.
                </dd>
                <dt>{EVIDENCE_LABELS.claims}</dt>
                <dd>Guides or diners wrote about it, but AI could not read a menu to confirm it.</dd>
              </dl>
            </>
          }
          keepOrder
        />
        <FacetSection
          title="Usual price level"
          options={[...facets.usualPrices].sort((a, b) => b.value.length - a.value.length)}
          selected={filters.usualPrices}
          onToggle={(value) => toggleArray("usualPrices", value)}
          labelTransform={priceLevel}
          help={
            <p>
              What the restaurant normally costs, as rated by NYC Tourism: 1 is the cheapest and 5
              the most expensive. It is not the Restaurant Week price.
            </p>
          }
          keepOrder
        />
        {facets.nextMenus.length ? (
          <FacetSection
            title="New menus"
            options={facets.nextMenus}
            selected={filters.nextMenus}
            onToggle={(value) => toggleArray("nextMenus", value)}
            labelTransform={(value) => `${value} menu is out`}
            help={
              <p>
                The restaurant has already posted its menu for the coming season. Other restaurants may still post theirs.
              </p>
            }
          />
        ) : null}
        <FacetSection
          title="Michelin Guide"
          options={MICHELIN_ORDER.flatMap(
            (level) => facets.michelin.find((option) => option.value === level) ?? [],
          )}
          selected={filters.michelin}
          onToggle={(value) => toggleArray("michelin", value)}
          labelTransform={(value) => MICHELIN_LABELS[value] ?? value}
          help={
            <>
              <MichelinSource />
              <p>
                The “no award” group is incomplete: only 55 of Michelin’s 197 such restaurants in and
                around the city are on file, so a missing restaurant may still be in the guide.
              </p>
            </>
          }
          keepOrder
        />
        <FacetSection
          title="Neighborhood"
          options={facets.neighborhoods}
          selected={filters.neighborhoods}
          onToggle={(value) => toggleArray("neighborhoods", value)}
          searchable
        />
        <FacetSection
          title="Cuisine"
          options={facets.cuisines}
          selected={filters.cuisines}
          onToggle={(value) => toggleArray("cuisines", value)}
          searchable
        />
        <FacetSection
          title="NYC health grade"
          options={healthGrades}
          selected={filters.healthGrades}
          onToggle={(value) => toggleArray("healthGrades", value)}
          labelTransform={displayHealthGrade}
        />

        {scoreBounds ? (
          <details className="filter-section" open>
            <summary>
              <span>Inspection score</span>
              {scoreFilterActive ? (
                <span className="filter-section-count">
                  {scoreLow}–{scoreHigh}
                </span>
              ) : null}
              <ChevronDown size={15} />
            </summary>
            <div className="filter-section-body score-range-filter">
              <div className="score-range-heading">
                <p>Lower scores mean fewer violations.</p>
                {scoreFilterActive ? (
                  <button
                    type="button"
                    onClick={() =>
                      onChange({
                        ...filters,
                        healthScoreMin: null,
                        healthScoreMax: null,
                      })
                    }
                  >
                    Clear
                  </button>
                ) : null}
              </div>
              <div className="score-range-values">
                <label>
                  <span>Low</span>
                  <input
                    type="number"
                    min={scoreBounds.min}
                    max={scoreHigh}
                    step="1"
                    value={scoreLow}
                    aria-label="Lowest inspection score value"
                    onChange={(event) =>
                      updateScoreRange(
                        event.target.value ? Number(event.target.value) : scoreBounds.min,
                        scoreHigh,
                      )
                    }
                  />
                </label>
                <label>
                  <span>High</span>
                  <input
                    type="number"
                    min={scoreLow}
                    max={scoreBounds.max}
                    step="1"
                    value={scoreHigh}
                    aria-label="Highest inspection score value"
                    onChange={(event) =>
                      updateScoreRange(
                        scoreLow,
                        event.target.value ? Number(event.target.value) : scoreBounds.max,
                      )
                    }
                  />
                </label>
              </div>
              <div className="score-range-slider" style={scoreRangeStyle}>
                <div className="score-range-track" />
                <input
                  type="range"
                  min={scoreBounds.min}
                  max={scoreBounds.max}
                  step="1"
                  value={scoreLow}
                  aria-label="Lowest inspection score"
                  onChange={(event) =>
                    updateScoreRange(Math.min(Number(event.target.value), scoreHigh), scoreHigh)
                  }
                />
                <input
                  type="range"
                  min={scoreBounds.min}
                  max={scoreBounds.max}
                  step="1"
                  value={scoreHigh}
                  aria-label="Highest inspection score"
                  onChange={(event) =>
                    updateScoreRange(scoreLow, Math.max(Number(event.target.value), scoreLow))
                  }
                />
              </div>
              <div className="score-range-limits" aria-hidden="true">
                <span>{scoreBounds.min}</span>
                <span>{scoreBounds.max}</span>
              </div>
            </div>
          </details>
        ) : null}

        <details className="filter-section" open>
          <summary>
            <span>Distance</span>
            {filters.maxDistance ? (
              <span className="filter-section-count">{filters.maxDistance} mi</span>
            ) : null}
            <ChevronDown size={15} />
          </summary>
          <div className="filter-section-body distance-filter">
            {hasLocation ? (
              <>
                <label htmlFor="distance-select">Show restaurants within</label>
                <select
                  id="distance-select"
                  value={filters.maxDistance ?? ""}
                  onChange={(event) =>
                    onChange({
                      ...filters,
                      maxDistance: event.target.value ? Number(event.target.value) : null,
                    })
                  }
                >
                  <option value="">Any distance</option>
                  <option value="0.5">0.5 mile</option>
                  <option value="1">1 mile</option>
                  <option value="2">2 miles</option>
                  <option value="3">3 miles</option>
                  <option value="5">5 miles</option>
                  <option value="10">10 miles</option>
                </select>
              </>
            ) : (
              <button type="button" className="location-filter-button" onClick={onRequestLocation}>
                <Crosshair size={15} /> Use my location
              </button>
            )}
          </div>
        </details>

        <FacetSection
          title="Week"
          options={[...facets.weeks].sort((a, b) => a.value.localeCompare(b.value))}
          keepOrder
          selected={filters.weeks}
          onToggle={(value) => toggleArray("weeks", value)}
          labelTransform={displayWeek}
          defaultOpen={false}
        />
        <FacetSection
          title="Curated collection"
          options={facets.collections}
          selected={filters.collections}
          onToggle={(value) => toggleArray("collections", value)}
          labelTransform={(value) => COLLECTION_LABELS[value] ?? value}
          defaultOpen={false}
        />
        <FacetSection
          title="Dietary needs"
          options={facets.dietaryNeeds}
          selected={filters.dietaryNeeds}
          onToggle={(value) => toggleArray("dietaryNeeds", value)}
          defaultOpen={false}
        />
        <FacetSection
          title="Accessibility"
          options={facets.accessibility}
          selected={filters.accessibility}
          onToggle={(value) => toggleArray("accessibility", value)}
          defaultOpen={false}
        />
        <FacetSection
          title="Amenities"
          options={facets.amenities}
          selected={filters.amenities}
          onToggle={(value) => toggleArray("amenities", value)}
          searchable
          defaultOpen={false}
        />

        <section className="filter-toggle-section">
          <label className="switch-row">
            <span>
              <strong>Published menu</strong>
              <small>Only restaurants that posted a menu</small>
            </span>
            <input
              type="checkbox"
              checked={filters.hasMenu}
              onChange={(event) => onChange({ ...filters, hasMenu: event.target.checked })}
            />
            <span className="switch-control" />
          </label>
          <label className="switch-row">
            <span>
              <strong>Online reservation</strong>
              <small>OpenTable, Resy and other direct links</small>
            </span>
            <input
              type="checkbox"
              checked={filters.hasReservation}
              onChange={(event) =>
                onChange({ ...filters, hasReservation: event.target.checked })
              }
            />
            <span className="switch-control" />
          </label>
          <label className="switch-row">
            <span>
              <strong>Saved places</strong>
              <small>Your picks on this device</small>
            </span>
            <input
              type="checkbox"
              checked={filters.savedOnly}
              onChange={(event) => onChange({ ...filters, savedOnly: event.target.checked })}
            />
            <span className="switch-control" />
          </label>
        </section>
      </div>

      <div className="filter-panel-footer">
        <button type="button" className="filter-reset" onClick={onReset} disabled={!activeCount}>
          <RotateCcw size={15} /> Reset
        </button>
        <button type="button" className="filter-done" onClick={onClose}>
          Show {resultCount.toLocaleString()} result{resultCount === 1 ? "" : "s"}
        </button>
      </div>
    </aside>
  );
}
