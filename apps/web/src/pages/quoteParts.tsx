import { money, type Line } from "../api/quotes";

interface Viewable {
  title: string;
  scope_summary: string;
  deliverables: string[];
  assumptions: string[];
  exclusions: string[];
  line_items: Line[];
  currency: string;
  subtotal: string;
  tax: string;
  total: string;
  valid_until: string;
}

function ListBlock({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h4 className="text-sm font-semibold">{title}</h4>
      <ul className="ml-5 list-disc text-sm">
        {items.map((item, i) => (
          <li key={`${String(i)}-${item}`}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

/** Scope, fee lines and totals of a quote, as stored by the server (the server prices it). */
export function QuoteView({ quote }: { quote: Viewable }) {
  const untaxed = quote.line_items.filter((l) => !l.tax_rate_id).length;
  return (
    <div className="space-y-3">
      {quote.scope_summary ? (
        <p className="whitespace-pre-line text-sm">{quote.scope_summary}</p>
      ) : null}
      <div className="grid gap-3 md:grid-cols-3">
        <ListBlock title="Deliverables" items={quote.deliverables} />
        <ListBlock title="Assumptions" items={quote.assumptions} />
        <ListBlock title="Exclusions" items={quote.exclusions} />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Fee lines of {quote.title}</caption>
          <thead className="text-slate-500">
            <tr>
              <th scope="col" className="py-2 pr-4 font-medium">
                Item
              </th>
              <th scope="col" className="py-2 pr-4 text-right font-medium">
                Quantity
              </th>
              <th scope="col" className="py-2 pr-4 text-right font-medium">
                Unit price
              </th>
              <th scope="col" className="py-2 pr-4 text-right font-medium">
                Amount
              </th>
              <th scope="col" className="py-2 pr-4 font-medium">
                Tax
              </th>
              <th scope="col" className="py-2 text-right font-medium">
                Tax amount
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {quote.line_items.map((l, i) => (
              <tr key={`${String(i)}-${l.description}`}>
                <td className="py-2 pr-4">{l.description}</td>
                <td className="py-2 pr-4 text-right">
                  {l.quantity} {l.unit}
                </td>
                <td className="py-2 pr-4 text-right">{money(l.unit_price, quote.currency)}</td>
                <td className="py-2 pr-4 text-right">{money(l.amount, quote.currency)}</td>
                <td className="py-2 pr-4">
                  {l.tax_code ? `${l.tax_name ?? l.tax_code} ${l.tax_rate_percent ?? ""}%` : "None"}
                </td>
                <td className="py-2 text-right">{money(l.tax_amount, quote.currency)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="font-medium">
            <tr>
              <td colSpan={5} className="py-1 pr-4 text-right">
                Subtotal
              </td>
              <td className="py-1 text-right">{money(quote.subtotal, quote.currency)}</td>
            </tr>
            <tr>
              <td colSpan={5} className="py-1 pr-4 text-right">
                Tax
              </td>
              <td className="py-1 text-right">{money(quote.tax, quote.currency)}</td>
            </tr>
            <tr className="text-base">
              <td colSpan={5} className="py-1 pr-4 text-right">
                Total
              </td>
              <td className="py-1 text-right" aria-label={`Total of ${quote.title}`}>
                {money(quote.total, quote.currency)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      {untaxed > 0 ? (
        <p className="text-xs text-slate-600">
          {untaxed} line{untaxed === 1 ? " has" : "s have"} no tax applied.
        </p>
      ) : null}
      <p className="text-xs text-slate-600">Valid until {quote.valid_until}.</p>
    </div>
  );
}
