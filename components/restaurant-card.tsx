"use client";

import { Heart } from "lucide-react";
import type { Restaurant } from "@/lib/types";
import { displayHealthGrade, formatDistance, healthGradeClass, imageFor, mealPrices } from "@/lib/explorer";
import { ReserveLink } from "./booking-view";
import { DealNote } from "./deal-view";
import { MichelinBadge } from "./michelin-view";
import { MEAL_LABELS, type SeasonChange } from "@/lib/history";

type RestaurantCardProps = {
  restaurant: Restaurant;
  change: SeasonChange;
  dishMatch: string | null;
  saved: boolean;
  selected: boolean;
  onOpen: () => void;
  onHover: (slug: string | null) => void;
  onToggleSaved: () => void;
};

export function ChangeNote({ change }: { change: SeasonChange }) {
  if (change.status === "new") {
    return <span className="change change-new">New since {change.comparedWith}</span>;
  }
  if (!change.moves.length) return null;
  return (
    <>
      {change.moves.slice(0, 2).map(({ meal, from, to }) => (
        <span key={meal} className={`change ${to < from ? "change-down" : "change-up"}`}>
          {MEAL_LABELS[meal]} was ${from} in {change.comparedWith}
        </span>
      ))}
    </>
  );
}

export default function RestaurantCard({
  restaurant,
  change,
  dishMatch,
  saved,
  selected,
  onOpen,
  onHover,
  onToggleSaved,
}: RestaurantCardProps) {
  const image = imageFor(restaurant);
  const health = restaurant.healthInspection;
  const offers = (["lunch", "dinner"] as const)
    .map((meal) => ({ meal, prices: mealPrices(restaurant, meal) }))
    .filter((offer) => offer.prices.length);

  return (
    <article
      className={`card ${selected ? "is-selected" : ""}`}
      onMouseEnter={() => onHover(restaurant.slug)}
      onMouseLeave={() => onHover(null)}
    >
      <div className="card-image">
        {image ? (
          // Image URLs come from the public NYC Tourism CDN.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={`${image}?w=640&fm=webp&q=70`} alt="" loading="lazy" decoding="async" />
        ) : (
          <span aria-hidden="true">{restaurant.name.slice(0, 1)}</span>
        )}
      </div>
      <div className="card-body">
        <h2>
          <button type="button" className="card-open" onClick={onOpen}>
            {restaurant.name}
          </button>
        </h2>
        <p className="card-meta">
          {[restaurant.cuisines[0], restaurant.neighborhood].filter(Boolean).join(" · ")}
          {restaurant.distanceMiles !== undefined
            ? ` · ${formatDistance(restaurant.distanceMiles)}`
            : ""}
        </p>
        <p className="card-offers">
          {offers.map(({ meal, prices }) => (
            <span key={meal}>
              {MEAL_LABELS[meal]} <strong>{prices.map((price) => `$${price}`).join(" / ")}</strong>
            </span>
          ))}
        </p>
        {restaurant.deal ? <p className="card-deal"><DealNote deal={restaurant.deal} /></p> : null}
        {dishMatch ? <p className="card-dish">On the menu: {dishMatch}</p> : null}
        <p className="card-notes">
          {restaurant.closed ? <span className="closed">Closed for good</span> : null}
          {health ? (
            <span className={`grade ${healthGradeClass(health.grade)}`}>
              {displayHealthGrade(health.grade)}
            </span>
          ) : null}
          {restaurant.nextMenu ? (
            <span className="season-tag season-current">{restaurant.nextMenu.season} menu</span>
          ) : null}
          <MichelinBadge michelin={restaurant.michelin} />
          {restaurant.menu ? null : <span className="muted">No menu posted</span>}
          <ChangeNote change={change} />
          {restaurant.booking ? <ReserveLink booking={restaurant.booking} name={restaurant.name} /> : null}
        </p>
      </div>
      <button
        type="button"
        className={`save-button ${saved ? "is-saved" : ""}`}
        onClick={onToggleSaved}
        aria-pressed={saved}
        aria-label={`Save ${restaurant.name}`}
      >
        <Heart size={18} fill={saved ? "currentColor" : "none"} />
      </button>
    </article>
  );
}
