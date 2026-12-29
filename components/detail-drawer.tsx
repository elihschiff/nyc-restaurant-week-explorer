"use client";

import { useState } from "react";
import { ExternalLink, Globe, Heart, Link2, MapPin, Phone, X } from "lucide-react";
import type { Restaurant } from "@/lib/types";
import {
  displayCollection,
  formatDistance,
  imageFor,
  longitudeOf,
  priceLevel,
  usualPrice,
  weekSummary,
} from "@/lib/explorer";
import { MEAL_KEYS, MEAL_LABELS, type HistoryData, type SeasonChange } from "@/lib/history";
import { menuPlainText, supplements, type MenuDoc } from "@/lib/menu";
import { ChangeNote } from "./restaurant-card";
import BookingView from "./booking-view";
import MichelinView from "./michelin-view";
import BillView from "./bill-view";
import DealView from "./deal-view";
import Dialog from "./dialog";
import SeasonTag, { MenuSeasonTag } from "./season-tag";
import InfoTip from "./info-tip";
import HealthView from "./health-view";
import MenuView from "./menu-view";
import SeasonView from "./season-view";

type Tab = "overview" | "menu" | "seasons" | "health";

export default function DetailDrawer({
  restaurant,
  change,
  history,
  seasonId,
  seasonLabel,
  eventEnd,
  menu,
  menusFailed,
  menusLoading,
  healthCheckedAt,
  saved,
  onClose,
  onShare,
  onToggleSaved,
}: {
  restaurant: Restaurant;
  change: SeasonChange;
  history: HistoryData | null;
  seasonId: string;
  seasonLabel: string;
  eventEnd: string;
  menu: MenuDoc | undefined;
  menusFailed: boolean;
  menusLoading: boolean;
  healthCheckedAt: string | undefined;
  saved: boolean;
  onClose: () => void;
  onShare: () => void;
  onToggleSaved: () => void;
}) {
  const [tab, setTab] = useState<Tab>("overview");
  const image = imageFor(restaurant);
  const extras = supplements(menu);
  const place = restaurant.address?.raw ?? restaurant.name;
  const lon = longitudeOf(restaurant);
  const mapsQuery = restaurant.address?.raw
    ? `${restaurant.name}, ${restaurant.address.raw}`
    : `${restaurant.coordinates?.lat},${lon}`;
  const directions = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(mapsQuery)}`;
  const tabs: Array<[Tab, string]> = [
    ["overview", "Overview"],
    ...(restaurant.menu ? [["menu", "Menu"] as [Tab, string]] : []),
    ...(history?.seasons.length ? [["seasons", "Past seasons"] as [Tab, string]] : []),
    ["health", "Health"],
  ];
  const facts: Array<[string, string[]]> = [
    ["Featured in", restaurant.collections.map(displayCollection)],
    ["Dietary needs", restaurant.dietaryNeeds],
    ["Accessibility", restaurant.accessibility],
    ["Amenities", restaurant.amenities],
  ];

  return (
    <Dialog label={restaurant.name} className="drawer" onClose={onClose}>
      <header className="drawer-head">
        {image ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={`${image}?w=1100&fm=webp&q=75`} alt={restaurant.images[0]?.alt ?? ""} />
        ) : null}
        <div className="drawer-tools">
          <button type="button" onClick={onShare} aria-label="Copy a link to this restaurant">
            <Link2 size={18} />
          </button>
          <button
            type="button"
            className={saved ? "is-saved" : ""}
            onClick={onToggleSaved}
            aria-pressed={saved}
            aria-label={`Save ${restaurant.name}`}
          >
            <Heart size={18} fill={saved ? "currentColor" : "none"} />
          </button>
          <button type="button" onClick={onClose} aria-label="Close">
            <X size={20} />
          </button>
        </div>
      </header>

      <div className="drawer-title">
        <h2>{restaurant.name}</h2>
        <p>
          {restaurant.cuisines.join(", ")} · {restaurant.neighborhood}, {restaurant.borough}
          {restaurant.distanceMiles !== undefined ? ` · ${formatDistance(restaurant.distanceMiles)}` : ""}
        </p>
        {restaurant.closed ? (
          <p>
            <span className="closed">Closed for good</span> Last day: {restaurant.closed.lastDay}.{" "}
            <a href={restaurant.closed.source} target="_blank" rel="noreferrer">Source</a>
          </p>
        ) : null}
        {restaurant.booking ? <BookingView booking={restaurant.booking} /> : null}
        <div className="drawer-actions">
          {restaurant.website ? (
            <a className="button" href={restaurant.website} target="_blank" rel="noreferrer">
              <Globe size={17} /> Website
            </a>
          ) : null}
          <a className="button" href={directions} target="_blank" rel="noreferrer">
            <MapPin size={17} /> Directions
          </a>
        </div>
      </div>

      <div className="tabs" role="tablist" aria-label="Restaurant details">
        {tabs.map(([id, label]) => (
          <button
            type="button"
            role="tab"
            key={id}
            id={`tab-${id}`}
            aria-selected={tab === id}
            aria-controls="drawer-panel"
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      <div id="drawer-panel" className="drawer-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "menu" ? (
          <>
          <MenuSeasonTag menu={restaurant.menu} listSeason={seasonLabel} listEnd={eventEnd} />
          <MenuView
            doc={menu}
            pdfUrl={restaurant.menu?.url ?? null}
            loading={menusLoading}
            failed={menusFailed}
          />
          </>
        ) : null}
        {tab === "seasons" && history ? (
          <SeasonView
            restaurant={restaurant}
            history={history}
            currentId={seasonId}
            currentLabel={seasonLabel}
            currentMenu={menuPlainText(menu)}
          />
        ) : null}
        {tab === "health" ? (
          <HealthView restaurant={restaurant} checkedAt={healthCheckedAt} />
        ) : null}
        {tab === "overview" ? (
          <>
            {restaurant.deal ? <DealView slug={restaurant.slug} deal={restaurant.deal} /> : null}
            {restaurant.michelin ? <MichelinView michelin={restaurant.michelin} /> : null}
            {restaurant.nextMenu ? (
              <section>
                <h3>
                  {restaurant.nextMenu.season} menu
                  <InfoTip label="Where this comes from">
                    <p>
                      {restaurant.nextMenu.onFile
                        ? "The restaurant’s own menu file on NYC Tourism’s site names this season. The prices further down still come from the older list."
                        : "Posted on the restaurant’s own website before the official list came out. AI wrote this short summary, so check the page before booking."}
                    </p>
                  </InfoTip>
                </h3>
                {restaurant.nextMenu.offer ? <p>{restaurant.nextMenu.offer}</p> : null}
                {restaurant.nextMenu.onFile ? (
                  <button type="button" className="text-link" onClick={() => setTab("menu")}>
                    Read it in the Menu tab
                  </button>
                ) : (
                  <a className="text-link" href={restaurant.nextMenu.url ?? ""} target="_blank" rel="noreferrer">
                    See the restaurant’s page
                  </a>
                )}
              </section>
            ) : null}
            <section>
              <h3>
                Prices
                <InfoTip label="Where these prices come from">
                  <p>
                    The restaurant’s listing on the{" "}
                    <a href={restaurant.officialDetailUrl} target="_blank" rel="noreferrer">
                      official NYC Tourism site
                    </a>
                    , copied without changes.
                  </p>
                </InfoTip>
                <SeasonTag season={seasonLabel} />
              </h3>
              <dl className="offers">
                {MEAL_KEYS.filter((meal) => restaurant.mealPrices[meal]?.length).map((meal) => (
                  <div key={meal}>
                    <dt>{MEAL_LABELS[meal]}</dt>
                    <dd>{restaurant.mealPrices[meal].map((price) => `$${price}`).join(" / ")}</dd>
                  </div>
                ))}
              </dl>
              <p className="card-notes"><ChangeNote change={change} /></p>
              {extras.length ? (
                <p>
                  <strong>Costs extra: </strong>
                  {extras.map((item) => `${item.name} (+$${item.supplement})`).join(", ")}
                </p>
              ) : null}
              {usualPrice(restaurant) ? (
                <div className="muted">
                  Everyday price level: {priceLevel(usualPrice(restaurant))}
                  <InfoTip label="Where this level comes from">
                    <p>
                      NYC Tourism’s own rating for the restaurant all year, not for Restaurant Week.
                      1 is the cheapest and 5 the most expensive. It does not publish dollar ranges.
                    </p>
                  </InfoTip>
                </div>
              ) : null}
            </section>
            <BillView restaurant={restaurant} extras={extras} />
            {restaurant.description || restaurant.summary ? (
              <section>
                <h3>About</h3>
                <p>{restaurant.description || restaurant.summary}</p>
              </section>
            ) : null}
            <section>
              <h3>When <SeasonTag season={seasonLabel} /></h3>
              <p>{weekSummary(restaurant.weeksParticipating, eventEnd)}</p>
            </section>
            {facts.filter(([, values]) => values.length).map(([title, values]) => (
              <section key={title}>
                <h3>{title}</h3>
                <p>{values.join(", ")}</p>
              </section>
            ))}
            <section className="contact">
              <h3>Contact</h3>
              <a href={directions} target="_blank" rel="noreferrer"><MapPin size={16} /> {place}</a>
              {restaurant.phone ? (
                <a href={`tel:${restaurant.phone}`}><Phone size={16} /> {restaurant.phone}</a>
              ) : null}
              <a href={restaurant.officialDetailUrl} target="_blank" rel="noreferrer">
                <ExternalLink size={16} /> NYC Tourism listing
              </a>
            </section>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
