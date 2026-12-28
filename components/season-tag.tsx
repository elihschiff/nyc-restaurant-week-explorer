"use client";

import { NEXT_SEASON, isCurrentSeason } from "@/lib/season";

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
