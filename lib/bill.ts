/** New York City sales tax on restaurant meals. */
export const SALES_TAX = 0.08875;
export const TIPS = [0.18, 0.2, 0.22];

export type Bill = { food: number; tax: number; tip: number; total: number };

/** Tip is figured before tax. Extras are what one person adds. */
export function billFor(price: number, extras: number, people: number, tipRate: number): Bill {
  const cents = (value: number) => Math.round(value * 100) / 100;
  const food = (price + extras) * people;
  const tax = cents(food * SALES_TAX);
  const tip = cents(food * tipRate);
  return { food, tax, tip, total: cents(food + tax + tip) };
}
