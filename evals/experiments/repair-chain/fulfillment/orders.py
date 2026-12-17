"""Normalize a warehouse CSV, preserving external identity."""
import csv
from dataclasses import dataclass
from io import StringIO


@dataclass(frozen=True)
class Order:
    ref: str
    site: str
    sku: str
    quantity: int
    priority: str


def parse(text):
    reader = csv.DictReader(StringIO(text.lstrip('\ufeff')))
    if reader.fieldnames != ['order', 'site', 'sku', 'quantity', 'priority']:
        raise ValueError('Unexpected order columns')
    for row in reader:
        ref = row['order'].strip()
        count = int(row['quantity'])
        if not ref or count < 1:
            raise ValueError('Invalid order')
        yield Order(ref, row['site'].strip(), row['sku'].strip(), count, row['priority'].strip())
