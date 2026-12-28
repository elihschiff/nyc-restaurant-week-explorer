"use client";

import { X } from "lucide-react";
import type { Restaurant } from "@/lib/types";
import { displayHealthGrade, healthGradeClass, priceLevel, usualPrice, weekSummary } from "@/lib/explorer";
import { MEAL_KEYS, MEAL_LABELS, type SeasonChange } from "@/lib/history";
import { supplements, type MenuDoc } from "@/lib/menu";
import { ChangeNote } from "./restaurant-card";
import { ReserveLink } from "./booking-view";
import { DealNote } from "./deal-view";
import Dialog from "./dialog";

export default function CompareDialog({
  restaurants,
  menus,
  changes,
  eventEnd,
  onClose,
  onOpen,
  onRemove,
}: {
  restaurants: Restaurant[];
  menus: Record<string, MenuDoc> | null;
  changes: Map<string, SeasonChange>;
  eventEnd: string;
  onClose: () => void;
  onOpen: (slug: string) => void;
  onRemove: (slug: string) => void;
}) {
  return (
    <Dialog label="Compare saved restaurants" className="compare" onClose={onClose}>
      <header>
        <h2>Compare saved restaurants</h2>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
          <X size={20} />
        </button>
      </header>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Restaurant</th>
              <th scope="col">Deal</th>
              {MEAL_KEYS.map((meal) => <th scope="col" key={meal}>{MEAL_LABELS[meal]}</th>)}
              <th scope="col">Since last season</th>
              <th scope="col">Costs extra</th>
              <th scope="col">Usual price</th>
              <th scope="col">Health</th>
              <th scope="col">When</th>
              <th scope="col"><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {restaurants.map((restaurant) => {
              const change = changes.get(restaurant.slug);
              const extras = supplements(menus?.[restaurant.slug]);
              return (
                <tr key={restaurant.slug}>
                  <th scope="row">
                    <button type="button" className="text-link" onClick={() => onOpen(restaurant.slug)}>
                      {restaurant.name}
                    </button>
                    <small>{restaurant.neighborhood}</small>
                  </th>
                  <td>{restaurant.deal ? <DealNote deal={restaurant.deal} /> : "Not reviewed"}</td>
                  {MEAL_KEYS.map((meal) => (
                    <td key={meal}>
                      {restaurant.mealPrices[meal]?.map((price) => `$${price}`).join(" / ") ?? "–"}
                    </td>
                  ))}
                  <td>
                    {change?.status === "same" ? "Same prices" : change && change.status !== "unknown" ? <ChangeNote change={change} /> : "–"}
                  </td>
                  <td>{extras.length ? `${extras.length} dish${extras.length === 1 ? "" : "es"}` : "–"}</td>
                  <td>{priceLevel(usualPrice(restaurant)) || "–"}</td>
                  <td>
                    {restaurant.healthInspection ? (
                      <span className={`grade ${healthGradeClass(restaurant.healthInspection.grade)}`}>
                        {displayHealthGrade(restaurant.healthInspection.grade)}
                      </span>
                    ) : "–"}
                  </td>
                  <td>
                    {weekSummary(restaurant.weeksParticipating, eventEnd) || "–"}
                  </td>
                  <td>
                    {restaurant.booking ? <ReserveLink booking={restaurant.booking} name={restaurant.name} /> : null}
                    <button type="button" className="text-link" onClick={() => onRemove(restaurant.slug)}>
                      Remove
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Dialog>
  );
}
