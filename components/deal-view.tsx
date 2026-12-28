"use client";

import { useData } from "@/lib/data";
import {
  EVIDENCE_LABELS,
  VERDICT_LABELS,
  savingText,
  type DealOpinion,
  type DealReview,
  type DealSummary,
} from "@/lib/deals";
import SeasonTag from "./season-tag";
import InfoTip from "./info-tip";

export function DealNote({ deal, short = false }: { deal: DealSummary; short?: boolean }) {
  const saving = savingText(deal);
  return (
    <span className={`deal deal-${deal.verdict}`}>
      <strong>{VERDICT_LABELS[deal.verdict]}</strong>
      {saving && !short ? <span>{saving}</span> : null}
      {deal.older ? <span>{deal.season} review</span> : null}
    </span>
  );
}

function Opinions({ title, items }: { title: string; items: DealOpinion[] }) {
  if (!items.length) return null;
  return (
    <>
      <h4>{title}</h4>
      <ul>
        {items.map((item) => (
          <li key={item.url + item.who}>
            <a href={item.url} target="_blank" rel="noreferrer">{item.who}</a>: {item.note}
          </li>
        ))}
      </ul>
    </>
  );
}

function PriceSource({ deal, review }: { deal: DealSummary; review: DealReview }) {
  const prix = review.links.find((link) => /prix/i.test(link.label));
  const own = review.links.find((link) => /own prices/i.test(link.label));
  const out = (url: string, text: string) => (
    <a href={url} target="_blank" rel="noreferrer">{text}</a>
  );
  return (
    <InfoTip label="Where this price comes from">
      {deal.savingBasis === "best" ? (
        <>
          <p>
            {prix ? out(prix.url, "prix.nyc") : "prix.nyc"}, an independent site, collected this
            restaurant’s regular prices in July 2026 and matched them to its Restaurant Week dishes.
            AI has not rechecked each price.
          </p>
          <p>
            {review.trackerSaving === deal.saving
              ? "The saving is also theirs: the priciest dish in each course, minus the Restaurant Week price. It is rounded, so it can look $1 off."
              : `prix.nyc says $${review.trackerSaving ?? "?"}. AI changed it to $${deal.saving} after reading the menu, for the reason given in the review.`}
          </p>
        </>
      ) : null}
      {deal.savingBasis === "own" ? (
        <p>
          The regular price is the restaurant’s own{own ? <>, from {out(own.url, "its website")}</> : ""}.
          AI subtracted the Restaurant Week price to get the saving.
        </p>
      ) : null}
      {deal.savingBasis === "third" ? (
        <p>
          A published guide or diner reported the regular price; AI did not confirm it with the
          restaurant. AI subtracted the Restaurant Week price to get the saving. The sources are linked in
          the review.
        </p>
      ) : null}
      {deal.savingBasis === "none" ? <p>AI found no regular price to compare, so no saving is shown.</p> : null}
      <p>Drinks, tax and tip are left out. Prices may have changed since.</p>
    </InfoTip>
  );
}

function VerdictSource({ deal, review }: { deal: DealSummary; review: DealReview }) {
  return (
    <InfoTip label="Who decided this">
      <p>
        {review.byRule
          ? "This verdict was set by a rule, from the saving alone: $8 or less is Skip, and $28 or more with no other support is Mixed. AI did not weigh up this restaurant individually."
          : "AI judged this from the sources linked in the review. Nobody ate the meal to check."}
      </p>
      <p>
        {deal.evidence === "menu"
          ? "AI read its Restaurant Week menu from a past season."
          : deal.evidence === "tracker"
            ? "AI has not checked its Restaurant Week menu closely."
            : "AI could not read a Restaurant Week menu, so it rests on what others say."}
      </p>
    </InfoTip>
  );
}

export default function DealView({ slug, deal }: { slug: string; deal: DealSummary }) {
  const { data, failed } = useData<Record<string, DealReview>>("deals");
  const review = data?.[slug];
  const saving = savingText(deal);
  return (
    <section className={`deal-review deal-${deal.verdict}`}>
      <h3>{VERDICT_LABELS[deal.verdict]}: {deal.meal}{review ? <VerdictSource deal={deal} review={review} /> : null}</h3>
      <SeasonTag season={deal.season} />
      {deal.priceGone ? (
        <p className="callout">The current list has different prices, so this review may not apply.</p>
      ) : null}
      {review ? (
        <>
          <p>{review.why}</p>
          {review.catch ? <p><strong>Watch for: </strong>{review.catch}</p> : null}
          <div>
            <strong>Regular price: </strong>{review.regular}
            {saving ? `, so it ${saving}` : ""}. <PriceSource deal={deal} review={review} />
          </div>
          <Opinions title="Recommended by" items={review.recommends} />
          <Opinions title="Less keen" items={review.disagrees} />
          <p className="deal-links">
            {review.links.map((link) => (
              <a key={link.url} href={link.url} target="_blank" rel="noreferrer">{link.label}</a>
            ))}
          </p>
          <p className="muted">
            {EVIDENCE_LABELS[deal.evidence]}.{" "}
            {review.winter2027.status === "not yet" ? null : (
              <>
                Winter 2027: {review.winter2027.note}{" "}
                <a href={review.winter2027.url} target="_blank" rel="noreferrer">Source</a>
              </>
            )}
          </p>
        </>
      ) : (
        <p className="muted">{failed ? "The review could not be loaded." : "Loading the review…"}</p>
      )}
    </section>
  );
}
