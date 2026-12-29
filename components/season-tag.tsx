"use client";

import type { Restaurant } from "@/lib/types";
import { NEXT_SEASON, formatDay, isCurrentSeason } from "@/lib/season";

/** A menu names its own season, or at least shows when its file was put online. */
export function MenuSeasonTag({
  menu,
  listSeason,
  listEnd,
}: {
  menu: Restaurant["menu"];
  listSeason: string;
  listEnd: string;
}) {
  if (!menu?.season && menu?.uploaded && menu.uploaded > `${listEnd.slice(0, 4)}-11-15`) {
    return <span className="season-tag">Posted {formatDay(menu.uploaded, true)}, season not stated</span>;
  }
  return <SeasonTag season={menu?.season ?? listSeason} />;
}

/** Marks season-specific information as current, or as left over from an earlier one. */
export default function SeasonTag({ season }: { season: string }) {
  const current = isCurrentSeason(season);
  return (
    <span
      className={`season-tag ${current ? "season-current" : ""}`}
      title={current ? `Current for ${NEXT_SEASON.label}` : `From ${season}; it may have changed since`}
    >
      {current ? `Current, ${season}` : `From ${season}`}
    </span>
  );
}
