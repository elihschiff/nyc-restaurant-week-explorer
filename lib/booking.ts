import { useSyncExternalStore } from "react";

/** foundOn: the page of the restaurant's own site that carried the link. */
export type BookingLink = { service: string; url: string; foundOn?: string };
export type BookingPlan = { date: string; time: string; people: number };

export const EMPTY_PLAN: BookingPlan = { date: "", time: "19:00", people: 2 };

/** The booking page, opened on the planned day where the service supports it. */
export function bookingUrl(booking: BookingLink, plan: BookingPlan): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(plan.date)) return booking.url;
  const url = new URL(booking.url);
  if (booking.service === "OpenTable") {
    url.searchParams.set("dateTime", `${plan.date}T${plan.time}`);
    url.searchParams.set("covers", String(plan.people));
  } else if (booking.service === "Resy") {
    url.searchParams.set("date", plan.date);
    url.searchParams.set("seats", String(plan.people));
  }
  return url.toString();
}

// One plan for the whole site, so it is picked once and used by every link.
const KEY = "nyc-rw-booking-plan";
const listeners = new Set<() => void>();
let current: BookingPlan | null = null;

function readPlan(): BookingPlan {
  if (current) return current;
  try {
    current = { ...EMPTY_PLAN, ...JSON.parse(window.localStorage.getItem(KEY) ?? "{}") };
  } catch {
    current = EMPTY_PLAN;
  }
  // A plan for a day that has passed is no use.
  if (current && current.date && current.date < new Date().toISOString().slice(0, 10)) {
    current = { ...current, date: "" };
  }
  return current ?? EMPTY_PLAN;
}

export function savePlan(change: Partial<BookingPlan>) {
  current = { ...readPlan(), ...change };
  try {
    window.localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    // The plan still applies until the page is closed.
  }
  listeners.forEach((listener) => listener());
}

export function useBookingPlan(): BookingPlan {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    readPlan,
    () => EMPTY_PLAN,
  );
}
