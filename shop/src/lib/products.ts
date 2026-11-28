export type Product = {
  id: string;
  name: string;
  blurb: string;
  price: number; // whole KES. Kept tiny so sandbox / real test payments cost almost nothing.
  emoji: string;
  tint: string; // solid kanga-cloth color behind the product
};

export const PRODUCTS: Product[] = [
  { id: "chai", name: "Kenyan Chai", blurb: "Strong black tea, 250 g", price: 1, emoji: "🍵", tint: "#1f7a78" },
  { id: "coffee", name: "AA Coffee Beans", blurb: "Nyeri single origin, 250 g", price: 2, emoji: "☕", tint: "#6b3a7a" },
  { id: "mandazi", name: "Mandazi Box", blurb: "Six fresh, lightly spiced", price: 1, emoji: "🥯", tint: "#f4b23e" },
  { id: "kikoy", name: "Kikoy Wrap", blurb: "Hand-woven cotton", price: 5, emoji: "🧣", tint: "#3346b8" },
  { id: "kiondo", name: "Kiondo Basket", blurb: "Sisal, woven in Machakos", price: 10, emoji: "🧺", tint: "#b8323f" },
  { id: "honey", name: "Wild Honey", blurb: "Baringo forest honey, 500 g", price: 3, emoji: "🍯", tint: "#4f8a2b" },
  { id: "sandals", name: "Maasai Sandals", blurb: "Beaded leather, sizes 36–45", price: 8, emoji: "🩴", tint: "#5aa6d6" },
  { id: "mango", name: "Dried Mango", blurb: "Sun-dried, no sugar added", price: 1, emoji: "🥭", tint: "#e8742a" },
];

export function getProduct(id: string): Product | undefined {
  return PRODUCTS.find((p) => p.id === id);
}

export function formatKes(amount: number): string {
  return `KES ${amount.toLocaleString("en-KE")}`;
}
