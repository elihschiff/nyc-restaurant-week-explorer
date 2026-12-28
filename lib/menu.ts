export type MenuItem = {
  name: string;
  description?: string | null;
  supplement?: number | null;
  tags?: string[];
};
export type MenuSection = { title: string; instruction?: string | null; items: MenuItem[] };
export type MenuCard = {
  title: string;
  meal?: string | null;
  price?: number | null;
  priceNote?: string | null;
  sections: MenuSection[];
  notes?: string[];
};
/** `menus` is present only when the PDF's structure could be trusted. */
export type MenuDoc = { menus?: MenuCard[]; text?: string };

/** One dish per line, for search and season-to-season comparison. */
export function menuPlainText(doc: MenuDoc | undefined): string {
  if (!doc) return "";
  if (!doc.menus) return doc.text ?? "";
  return doc.menus
    .flatMap((menu) => menu.sections)
    .flatMap((section) => section.items)
    .map((item) => [item.name, item.description].filter(Boolean).join(", "))
    .join("\n");
}

/** Dishes that cost extra, so the headline price is not the whole story. */
export function supplements(doc: MenuDoc | undefined): MenuItem[] {
  const seen = new Set<string>();
  return (doc?.menus ?? [])
    .flatMap((menu) => menu.sections)
    .flatMap((section) => section.items)
    .filter((item) => {
      if (!item.supplement || seen.has(item.name)) return false;
      seen.add(item.name);
      return true;
    });
}
