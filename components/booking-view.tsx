import { CalendarCheck } from "lucide-react";
import InfoTip from "./info-tip";
import type { BookingLink } from "@/lib/booking";
import { formatDay } from "@/lib/season";

/** A short "Reserve" link for cards and the map. */
export function ReserveLink({ booking, name }: { booking: BookingLink; name: string }) {
  return (
    <a
      className="text-link reserve-link"
      href={booking.url}
      target="_blank"
      rel="noreferrer"
      aria-label={`Reserve ${name} on ${booking.service}`}
    >
      Reserve
    </a>
  );
}

export default function BookingView({ booking }: { booking: BookingLink }) {
  return (
    <div className="booking">
      <a className="button button-primary" href={booking.url} target="_blank" rel="noreferrer">
        <CalendarCheck size={17} /> Reserve on {booking.service}
      </a>
      <div className="muted">
        Check that the booking is for Restaurant Week.
        <InfoTip label="Where this link comes from">
          <p>
            {booking.foundOn ? (
              <>
                Found on{" "}
                <a href={booking.foundOn} target="_blank" rel="noreferrer">the restaurant’s website</a>
                {booking.confirmed ? `, last checked ${formatDay(booking.confirmed, true)}` : ""}.
                It opens the normal booking page, not a special Restaurant Week one.
              </>
            ) : (
              "NYC Tourism says this restaurant takes online bookings, but its booking page could not be confirmed. This opens the restaurant’s own website instead."
            )}
          </p>
        </InfoTip>
      </div>
    </div>
  );
}
