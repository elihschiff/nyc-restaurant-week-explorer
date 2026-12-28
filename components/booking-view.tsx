"use client";

import { CalendarCheck } from "lucide-react";
import InfoTip from "./info-tip";
import { bookingUrl, savePlan, useBookingPlan, type BookingLink } from "@/lib/booking";
import { NEXT_SEASON } from "@/lib/season";

const TIMES = Array.from({ length: 23 }, (_, index) => {
  const minutes = 11 * 60 + index * 30;
  const hour = Math.floor(minutes / 60);
  const minute = String(minutes % 60).padStart(2, "0");
  return {
    value: `${String(hour).padStart(2, "0")}:${minute}`,
    label: `${hour % 12 || 12}:${minute} ${hour < 12 ? "AM" : "PM"}`,
  };
});

/** A short "Reserve" link for cards; it follows the plan picked in any restaurant. */
export function ReserveLink({ booking, name }: { booking: BookingLink; name: string }) {
  const plan = useBookingPlan();
  return (
    <a
      className="text-link reserve-link"
      href={bookingUrl(booking, plan)}
      target="_blank"
      rel="noreferrer"
      aria-label={`Reserve ${name} on ${booking.service}`}
    >
      Reserve
    </a>
  );
}

export default function BookingView({ booking }: { booking: BookingLink }) {
  const plan = useBookingPlan();
  const carries = booking.service === "OpenTable" || booking.service === "Resy";
  return (
    <div className="booking">
      {carries ? (
        <div className="bill-inputs">
          <label className="field">
            Date
            <input
              type="date"
              value={plan.date}
              min={new Date().toISOString().slice(0, 10)}
              onFocus={(event) => {
                // Open the calendar on Restaurant Week rather than today.
                if (!event.target.value && event.target.min < NEXT_SEASON.start) {
                  savePlan({ date: NEXT_SEASON.start });
                }
              }}
              onChange={(event) => savePlan({ date: event.target.value })}
            />
          </label>
          {booking.service === "OpenTable" ? (
            <label className="field">
              Time
              <select value={plan.time} onChange={(event) => savePlan({ time: event.target.value })}>
                {TIMES.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
          ) : null}
          <label className="field">
            People
            <select value={plan.people} onChange={(event) => savePlan({ people: Number(event.target.value) })}>
              {[1, 2, 3, 4, 5, 6, 7, 8].map((count) => <option key={count}>{count}</option>)}
            </select>
          </label>
        </div>
      ) : null}
      <a className="button button-primary" href={bookingUrl(booking, plan)} target="_blank" rel="noreferrer">
        <CalendarCheck size={17} /> Reserve on {booking.service}
      </a>
      <div className="muted">
        Check that the booking is for Restaurant Week.
        <InfoTip label="Where this link comes from">
          <p>
            {booking.foundOn ? (
              <>
                Found on{" "}
                <a href={booking.foundOn} target="_blank" rel="noreferrer">the restaurant’s website</a>.
              </>
            ) : (
              "NYC Tourism lists this restaurant’s OpenTable page."
            )}{" "}
            It opens the restaurant’s normal booking page, not a special Restaurant Week one.
          </p>
        </InfoTip>
      </div>
    </div>
  );
}
