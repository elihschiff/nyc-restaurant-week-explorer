import nextSeason from "../season.json" with { type: "json" };
import type { RestaurantDataset } from "./types";

/** The next edition of Restaurant Week, from season.json. The rest comes from the dataset's own `event`. */
export const NEXT_SEASON = nextSeason;

export function seasonLabel(dataset: RestaurantDataset): string {
  return dataset.event.name.replace(/^NYC Restaurant Week\s*/i, "");
}

export function seasonId(label: string): string {
  return label.toLowerCase().replace(/\s+/g, "-");
}

export function formatDay(value: string, withYear = false): string {
  return new Date(`${value.slice(0, 10)}T12:00:00`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    ...(withYear ? { year: "numeric" } : {}),
  });
}

function listOpens(): string {
  const [day, time] = NEXT_SEASON.listLive.split("T");
  const hour = Number(time.slice(0, 2));
  return `${formatDay(day)} at ${hour % 12 || 12} ${hour < 12 ? "AM" : "PM"} ET`;
}

/** Text above the results, or null when the loaded season is current. `more` is dropped on phones. */
export function seasonNotice(
  dataset: RestaurantDataset,
  now = new Date(),
): { main: string; more: string } | null {
  const loaded = seasonLabel(dataset);
  if (loaded === NEXT_SEASON.label) {
    return now > new Date(`${NEXT_SEASON.end}T23:59:59-05:00`)
      ? {
          main: `Restaurant Week ${loaded} has ended.`,
          more: "Prices and menus here are kept for reference and may have changed.",
        }
      : null;
  }
  const ended = now > new Date(`${dataset.event.official_program_end}T23:59:59-04:00`);
  if (!ended) return null;
  const dates = `${formatDay(NEXT_SEASON.start)} – ${formatDay(NEXT_SEASON.end)}`;
  if (now < new Date(NEXT_SEASON.listLive)) {
    return {
      main: `${NEXT_SEASON.label} runs ${dates}. The list and reservations open ${listOpens()}.`,
      more: `Until then, this is the ${loaded} list, so prices and menus here will change.`,
    };
  }
  return {
    main: `${NEXT_SEASON.label} (${dates}) is out on NYC Tourism. This page still shows ${loaded}.`,
    more: "",
  };
}

/** Whether something tied to one season still describes the current or coming one. */
export function isCurrentSeason(label: string, now = new Date()): boolean {
  return label === NEXT_SEASON.label && now <= new Date(`${NEXT_SEASON.end}T23:59:59-05:00`);
}
