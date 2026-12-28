"use client";

import { X } from "lucide-react";
import { VERDICT_HELP, VERDICT_LABELS } from "@/lib/deals";
import Dialog from "./dialog";

export default function AboutDeals({ onClose }: { onClose: () => void }) {
  return (
    <Dialog label="How deals are rated" className="compare about" onClose={onClose}>
      <header>
        <h2>How deals are rated</h2>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
          <X size={20} />
        </button>
      </header>
      <ul>
        {VERDICT_HELP.map(([verdict, text]) => (
          <li key={verdict}>
            <span className={`deal deal-${verdict}`}><strong>{VERDICT_LABELS[verdict]}</strong></span>: {text}
          </li>
        ))}
      </ul>
      <p>AI made these judgments from published guides, menus and price checks. Nobody ate the meals to check.</p>
      <h3>Savings</h3>
      <p>
        “Saves about” compares the offer with a regular price from the restaurant or a secondhand
        source. “Saves up to” is a best case from{" "}
        <a href="https://www.prix.nyc/" target="_blank" rel="noreferrer">prix.nyc</a>: it assumes you
        order the priciest dishes, so most people save less. Drinks, tax and tip are left out.
      </p>
      <h3>Limits</h3>
      <p>
        Most evidence comes from Summer 2026 and earlier. Menus change every season, so check the
        current one before you book.
      </p>
    </Dialog>
  );
}
