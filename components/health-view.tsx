"use client";

import { ExternalLink } from "lucide-react";
import type { Restaurant, Violation } from "@/lib/types";
import { useData } from "@/lib/data";
import { displayHealthGrade, healthGradeClass, scoreDisagrees } from "@/lib/explorer";
import { formatDay } from "@/lib/season";
import InfoTip from "./info-tip";

type Inspection = {
  date: string;
  type?: string | null;
  result?: string | null;
  score: number | null;
  grade: string | null;
  critical: number;
  violations: number;
  codes: string[];
};
type HealthHistory = {
  restaurants: Record<string, { camis: string; inspections: Inspection[] }>;
  codes: Record<string, string | { description: string }>;
  source?: { name: string; url: string };
};

// These visits check other rules, so they say nothing about how clean the kitchen is.
const NOT_FOOD_SAFETY = /^(Smoke-Free Air Act|Trans Fat|Calorie Posting|Sodium Warning|Administrative Miscellaneous)/;

export default function HealthView({
  restaurant,
  checkedAt,
}: {
  restaurant: Restaurant;
  checkedAt: string | undefined;
}) {
  const health = restaurant.healthInspection;
  const { data: archive } = useData<HealthHistory>("health-history");
  const { data: violations } = useData<Record<string, Violation[]>>("violations");
  if (!health) {
    return (
      <p className="muted">
        No NYC Health record could be matched to this restaurant with confidence, so none is shown.
      </p>
    );
  }
  const latest = violations?.[restaurant.slug] ?? [];
  const stored = archive?.restaurants[restaurant.slug]?.inspections ?? [];
  const inspections: Inspection[] = stored.length
    ? stored
    : health.inspectionHistory
        .filter((item) => item.date)
        .map((item) => ({
          date: item.date as string,
          result: item.result,
          score: item.score,
          grade: null,
          critical: item.criticalViolationCount,
          violations: item.violationCount,
          codes: [],
        }));

  return (
    <div className="health">
      <section>
        <div className="health-now">
          <span className={`grade grade-large ${healthGradeClass(health.grade)}`}>
            {displayHealthGrade(health.grade)}
          </span>
          <p>
            {health.inspectionDate ? (
              <>
                Last inspected {formatDay(health.inspectionDate, true)}
                {health.score !== null ? (
                  <>
                    {" "}with <strong>{health.score} violation points</strong>. Lower is better: 0–13
                    is an A, 14–27 a B, 28 or more a C.
                  </>
                ) : "."}
              </>
            ) : (
              "The city has no completed inspection on file for this permit yet."
            )}
          </p>
        </div>
        {scoreDisagrees(health.grade, health.score) ? (
          <p className="callout">
            The posted {health.grade} is from another visit. The latest score is in the{" "}
            {scoreDisagrees(health.grade, health.score)} range, but not every visit changes the
            posted grade.
          </p>
        ) : null}
        {latest.length ? (
          <details>
            <summary>
              {latest.length} violation{latest.length === 1 ? "" : "s"} at the latest inspection
              {health.criticalViolationCount ? `, ${health.criticalViolationCount} critical` : ""}
            </summary>
            <ul className="violations">
              {latest.map((violation, index) => (
                <li key={index}>
                  {violation.critical ? <b>Critical. </b> : null}
                  {violation.description}
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </section>

      {inspections.length ? (
        <section>
          <h3>
            Inspection history
            <InfoTip label="Where this comes from">
              <p>
                From the city’s{" "}
                <a
                  href={archive?.source?.url ?? "https://data.cityofnewyork.us/d/43nn-pn8j"}
                  target="_blank"
                  rel="noreferrer"
                >
                  inspection records
                </a>
                , plus older copies saved by the Internet Archive.
              </p>
              <p>
                Records are solid from mid-2012. There were almost no inspections from March 2020 to
                July 2021, because the city paused them.
              </p>
            </InfoTip>
          </h3>
          <ol className="inspections">
            {inspections.map((item, index) => (
              <li key={`${item.date}-${index}`}>
                <div>
                  <b>{formatDay(item.date, true)}</b>
                  <small>
                    {[
                      item.type,
                      item.result,
                      `${item.violations} violation${item.violations === 1 ? "" : "s"}`,
                      item.critical ? `${item.critical} critical` : null,
                    ].filter(Boolean).join(" · ")}
                  </small>
                  {NOT_FOOD_SAFETY.test(item.type ?? "") ? (
                    <small>Not a food-safety inspection</small>
                  ) : null}
                  {item.codes.length && archive ? (
                    <details>
                      <summary>What was found</summary>
                      <ul className="violations">
                        {item.codes.map((code) => {
                          const entry = archive.codes[code];
                          const text = typeof entry === "string" ? entry : entry?.description;
                          return <li key={code}>{text ?? `City code ${code.split("#")[0]}`}</li>;
                        })}
                      </ul>
                    </details>
                  ) : null}
                </div>
                <span>
                  {item.score === null ? "No score" : `${item.score} pts`}
                  {item.grade && /^[ABC]$/.test(item.grade) ? (
                    <em className={`grade ${healthGradeClass(item.grade)}`}>{item.grade}</em>
                  ) : null}
                </span>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      <p className="muted">
        Permit listed as {health.matchedName}, {health.matchedAddress}.
        {health.matchNote ? ` Matched by hand: ${health.matchNote}.` : null}
        {checkedAt ? ` Checked ${formatDay(checkedAt, true)}.` : ""}
      </p>
      <a className="text-link" href={health.officialUrl} target="_blank" rel="noreferrer">
        Official NYC Health record <ExternalLink size={14} />
      </a>
    </div>
  );
}
