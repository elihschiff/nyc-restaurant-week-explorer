"use client";

import { useState } from "react";
import { ExternalLink } from "lucide-react";
import type { Restaurant } from "@/lib/types";
import { useData } from "@/lib/data";
import { MEAL_KEYS, MEAL_LABELS, compareMenus, type HistoryData, type MenuLine } from "@/lib/history";

function Lines({ title, lines, changed }: { title: string; lines: MenuLine[]; changed: string }) {
  return (
    <div>
      <h4>{title}</h4>
      <ul className="menu-diff">
        {lines.map((line, index) => (
          <li key={index} className={line.shared ? "" : "is-changed"}>
            {line.text}
            {line.shared ? null : <span className="sr-only"> ({changed})</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function SeasonView({
  restaurant,
  history,
  currentId,
  currentLabel,
  currentMenu,
}: {
  restaurant: Restaurant;
  history: HistoryData;
  currentId: string;
  currentLabel: string;
  currentMenu: string;
}) {
  const records = history.restaurants[restaurant.slug]?.seasons ?? {};
  const past = history.seasons.filter((season) => season.id !== currentId).toReversed();
  // A menu already out for the coming season can be compared with the listed season's too.
  const menuLabel = restaurant.nextMenu?.onFile ? restaurant.nextMenu.season : currentLabel;
  const withMenus = history.seasons
    .toReversed()
    .filter((season) => (season.id !== currentId || menuLabel !== currentLabel) && records[season.id]?.hasMenuText);
  const [menuSeason, setMenuSeason] = useState(withMenus[0]?.id ?? "");
  const { data: menus, failed } = useData<Record<string, Record<string, string>>>(
    "history-menus",
    withMenus.length > 0,
  );
  const oldMenu = menus?.[restaurant.slug]?.[menuSeason];
  const comparison = oldMenu && currentMenu ? compareMenus(oldMenu, currentMenu) : null;
  const price = (values: number[] | undefined) =>
    values?.length ? values.map((value) => `$${value}`).join(" / ") : "–";

  return (
    <div className="seasons">
      <section>
        <h3>Prices by season</h3>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Season</th>
                {MEAL_KEYS.map((meal) => (
                  <th scope="col" key={meal}>{MEAL_LABELS[meal]}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr className="is-current">
                <th scope="row">{currentLabel}</th>
                {MEAL_KEYS.map((meal) => (
                  <td key={meal}>{price(restaurant.mealPrices[meal])}</td>
                ))}
              </tr>
              {past.map((season) => {
                const record = records[season.id];
                return (
                  <tr key={season.id}>
                    <th scope="row">
                      {record?.sourceUrl ? (
                        <a href={record.sourceUrl} target="_blank" rel="noreferrer">{season.label}</a>
                      ) : (
                        season.label
                      )}
                    </th>
                    {record?.mealPrices ? (
                      MEAL_KEYS.map((meal) => <td key={meal}>{price(record.mealPrices?.[meal])}</td>)
                    ) : (
                      <td colSpan={MEAL_KEYS.length} className="muted">
                        {!record && season.listing === "complete" ? "Not on the list" : "No price on file"}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="muted">
          Older seasons come from archived copies of NYC Tourism&apos;s site, which are incomplete.
          “No price on file” does not mean the restaurant sat out.
        </p>
      </section>

      {withMenus.length ? (
        <section>
          <h3>Menu then and now</h3>
          <label className="field">
            Compare with
            <select value={menuSeason} onChange={(event) => setMenuSeason(event.target.value)}>
              {withMenus.map((season) => (
                <option key={season.id} value={season.id}>{season.label}</option>
              ))}
            </select>
          </label>
          {records[menuSeason]?.menuUrl ? (
            <a className="text-link" href={records[menuSeason].menuUrl ?? ""} target="_blank" rel="noreferrer">
              Archived PDF <ExternalLink size={14} />
            </a>
          ) : null}
          {comparison ? (
            <>
              <p>
                About {Math.round(comparison.carriedOver * 100)}% of the {menuLabel} menu lines
                also appear in the older one. Highlighted lines have no close match.
              </p>
              <div className="menu-columns">
                <Lines
                  title={withMenus.find((season) => season.id === menuSeason)?.label ?? ""}
                  lines={comparison.before}
                  changed="no longer listed"
                />
                <Lines title={menuLabel} lines={comparison.after} changed="new" />
              </div>
            </>
          ) : (
            <p className="muted">
              {failed
                ? "Older menus could not be loaded."
                : !currentMenu
                  ? `There is no ${menuLabel} menu to compare with.`
                  : "Loading older menus…"}
            </p>
          )}
        </section>
      ) : null}
    </div>
  );
}
