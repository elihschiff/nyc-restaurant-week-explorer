"use client";

import { ExternalLink } from "lucide-react";
import type { MenuDoc } from "@/lib/menu";
import { menuLines } from "@/lib/history";

export default function MenuView({
  doc,
  pdfUrl,
  loading,
  failed,
}: {
  doc: MenuDoc | undefined;
  pdfUrl: string | null;
  loading: boolean;
  failed: boolean;
}) {
  const pdfLink = pdfUrl ? (
    <a className="button" href={pdfUrl} target="_blank" rel="noreferrer">
      Open the original PDF <ExternalLink size={15} />
    </a>
  ) : null;

  if (!doc) {
    return (
      <div className="menu">
        <p className="muted">
          {loading ? "Loading the menu…" : failed ? "The menu text could not be loaded." : "This menu has no readable text."}
        </p>
        {pdfLink}
      </div>
    );
  }

  if (!doc.menus) {
    return (
      <div className="menu">
        <p className="callout">
          {pdfUrl
            ? "This PDF’s layout could not be read reliably, so courses may be out of order below. Use the original for prices and choices."
            : "The original menu is no longer online. This is a saved copy of its text, and courses may be out of order."}
        </p>
        {pdfLink}
        <ul className="menu-plain">
          {menuLines(doc.text ?? "").map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className="menu">
      {doc.menus.map((menu, menuIndex) => (
        <article key={menuIndex} className="menu-card">
          <header>
            <h3>{menu.title}</h3>
            {menu.price ? <strong>${menu.price}</strong> : null}
          </header>
          {menu.priceNote ? <p className="muted">{menu.priceNote}</p> : null}
          {menu.sections.map((section, sectionIndex) => (
            <section key={sectionIndex}>
              <h4>
                {section.title}
                {section.instruction ? <small>{section.instruction}</small> : null}
              </h4>
              <ul>
                {section.items.map((item, itemIndex) => (
                  <li key={itemIndex}>
                    <div>
                      <b>{item.name}</b>
                      {item.tags?.length ? <small> {item.tags.join(", ")}</small> : null}
                      {item.description ? <p>{item.description}</p> : null}
                    </div>
                    {item.supplement ? <span className="extra">+${item.supplement}</span> : null}
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {menu.notes?.length ? <p className="menu-notes">{menu.notes.join(" · ")}</p> : null}
        </article>
      ))}
      <p className="muted">Read automatically, so it may contain mistakes.{pdfUrl ? " The original PDF has the final word." : null}</p>
      {pdfLink}
    </div>
  );
}
