"""Parse telemetry batches with explicit unit and offset information."""
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io


def measurements(text):
    for item in csv.DictReader(io.StringIO(text.lstrip('\ufeff'))):
        time = datetime.fromisoformat(item['when'])
        if time.tzinfo is None:
            raise ValueError('An offset is required')
        value = Decimal(item['level'])
        if item['unit'] == 'm':
            value *= 100
        elif item['unit'] != 'cm':
            raise ValueError('Unknown unit')
        yield (item['station'], time.astimezone(timezone.utc).isoformat(), value)
