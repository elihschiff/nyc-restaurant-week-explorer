"use client";

import { useState } from "react";
import InfoTip from "./info-tip";
import { TIPS, billFor } from "@/lib/bill";
import { MEAL_KEYS, MEAL_LABELS } from "@/lib/history";
import type { MenuItem } from "@/lib/menu";
import type { Restaurant } from "@/lib/types";

const money = (value: number) =>
  value.toLocaleString("en-US", { style: "currency", currency: "USD" });

export default function BillView({
  restaurant,
  extras,
}: {
  restaurant: Restaurant;
  extras: MenuItem[];
}) {
  const offers = MEAL_KEYS.flatMap((meal) =>
    (restaurant.mealPrices[meal] ?? []).map((price) => ({
      price,
      label: `${MEAL_LABELS[meal]}, $${price}`,
    })),
  );
  // Start on the meal the review recommends.
  const [offer, setOffer] = useState(() => {
    const meal = restaurant.deal?.meal.toLowerCase() ?? "";
    return Math.max(
      0,
      offers.findIndex(({ price, label }) =>
        meal.includes(`$${price} ${label.split(",")[0].toLowerCase()}`),
      ),
    );
  });
  const [people, setPeople] = useState(2);
  const [tip, setTip] = useState(0.2);
  const [chosen, setChosen] = useState<number[]>([]);
  if (!offers.length) return null;
  const added = chosen.reduce((sum, index) => sum + (extras[index]?.supplement ?? 0), 0);
  const bill = billFor(offers[offer].price, added, people, tip);

  return (
    <section>
      <h3>What you’ll really pay
        <InfoTip label="How this is worked out">
          <p>
            This site adds up the menu price plus any extras, New York City’s 8.875% sales tax, and a tip
            on the pre-tax amount.
          </p>
        </InfoTip>
      </h3>
      <div className="bill-inputs">
        <label className="field">
          Meal
          <select value={offer} onChange={(event) => setOffer(Number(event.target.value))}>
            {offers.map(({ label }, index) => <option key={label} value={index}>{label}</option>)}
          </select>
        </label>
        <label className="field">
          People
          <select value={people} onChange={(event) => setPeople(Number(event.target.value))}>
            {[1, 2, 3, 4, 5, 6, 7, 8].map((count) => <option key={count}>{count}</option>)}
          </select>
        </label>
        <label className="field">
          Tip
          <select value={tip} onChange={(event) => setTip(Number(event.target.value))}>
            {TIPS.map((rate) => <option key={rate} value={rate}>{Math.round(rate * 100)}%</option>)}
          </select>
        </label>
      </div>
      {extras.length ? (
        <details>
          <summary>Add dishes that cost extra{chosen.length ? ` (${chosen.length} added)` : ""}</summary>
          {extras.map((item, index) => (
            <label key={`${item.name}-${index}`} className="bill-extra">
              <input
                type="checkbox"
                checked={chosen.includes(index)}
                onChange={() =>
                  setChosen((current) =>
                    current.includes(index)
                      ? current.filter((entry) => entry !== index)
                      : [...current, index],
                  )
                }
              />
              <span>{item.name}</span> +${item.supplement} each
            </label>
          ))}
        </details>
      ) : null}
      <p className="bill-total" aria-live="polite">
        <strong>{money(bill.total)}</strong>
        {people > 1 ? ` (${money(bill.total / people)} each)` : ""}
      </p>
      <p className="muted">
        {money(bill.food)} food, {money(bill.tax)} tax, {money(bill.tip)} tip. Drinks are not included.
      </p>
    </section>
  );
}
