# VAT Invoice Generator for Marketplace Orders

A single-page tool that turns a marketplace order into a VAT invoice PDF.

## The problem

AliExpress, Temu, and similar marketplaces issue an IOSS payment receipt when you buy
from outside the EU. That receipt proves VAT was collected, but it is not a VAT invoice.
It is missing the supplier's legal name, tax number, and itemised line detail.

If you resell the goods, or you book the purchase as a business expense, your accountant
needs a document with those fields. EU VAT invoice rules require a unique invoice number,
issue date, supply date, both parties' identities and VAT numbers, per-line quantity,
unit price, rate and amount, and the totals.

This tool formats that document.

## What it does

- Form on the left, live invoice preview on the right
- Paste an order details block and it splits into line items with quantity and price
- Calculates net / VAT / gross per line and in total
- Print to PDF using the browser's own print dialog
- Saves a draft in localStorage so a refresh does not lose your work

## What it does not do

- It does not verify that the numbers you enter are correct
- It does not check the supplier's VAT number against any registry
- It is not tax advice

Check the output against your local invoice rules before you file it.

## Running it

No build step, no server, no dependencies.

```
open index.html
```

For a local server:

```
python -m http.server 8099
```

## The Python version

`invoice.py` does the same thing from a JSON config, for batch or scripted use.

```
python invoice.py --config sample.json --out invoice.pdf
```

It needs `reportlab`. On Windows it embeds Microsoft YaHei so Chinese supplier names
render correctly — pass `subfontIndex=0` for the TTC files or the font silently fails.

## Privacy

Everything runs in the browser. No analytics, no server, no upload, no account.
The draft is stored only in your own browser's localStorage.

## Affiliate

If you write about marketplace bookkeeping and want to recommend this tool, I pay 30% of each sale. Apply through [the affiliate form](https://longjiao5.gumroad.com/affiliates) and I approve it by hand.

## License

MIT
