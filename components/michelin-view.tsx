import InfoTip from "./info-tip";
import { MICHELIN_LABELS, michelinHistory, michelinStatus, type Michelin } from "@/lib/michelin";

export function MichelinSource() {
  return (
    <p>
      Stars and Bib Gourmands come from Wikipedia’s{" "}
      <a
        href="https://en.wikipedia.org/wiki/List_of_Michelin-starred_restaurants_in_New_York_City"
        target="_blank"
        rel="noreferrer"
      >
        year-by-year lists
      </a>
      . A Bib Gourmand means good food at a moderate price. Awards describe the restaurant, not its
      Restaurant Week menu.
    </p>
  );
}

/** Only current distinctions are shown on cards. */
export function MichelinBadge({ michelin }: { michelin?: Michelin }) {
  if (!michelin?.current) return null;
  return <span className="michelin">{MICHELIN_LABELS[michelin.current]}</span>;
}

export default function MichelinView({ michelin }: { michelin: Michelin }) {
  const status = michelinStatus(michelin) as string;
  return (
    <section>
      <h3>
        Michelin Guide
        <InfoTip label="Where this comes from">
          <MichelinSource />
        </InfoTip>
      </h3>
      <p>
        {michelin.current
          ? `${MICHELIN_LABELS[status]} in the ${michelin.guideYear} guide.`
          : `No award in the ${michelin.guideYear} guide.`}
      </p>
      <ul>
        {michelinHistory(michelin).map((line) => <li key={line}>{line}</li>)}
      </ul>
    </section>
  );
}
