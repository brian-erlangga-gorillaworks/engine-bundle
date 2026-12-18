"""Emit a replaceable carrier manifest only after allocation has committed."""
import csv


def save(db, output):
    records = db.execute("SELECT ref, site, sku, qty, carrier, cents FROM dispatch ORDER BY ref")
    partial = output.with_suffix('.tmp')
    with partial.open('w', newline='', encoding='utf8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['order', 'origin', 'item', 'units', 'service', 'charge'])
        for ref, site, sku, qty, carrier, cents in records:
            writer.writerow([ref, site, sku, qty, carrier, cents])
    partial.replace(output)
