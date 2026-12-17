"""Atomically replace the downstream alerts file."""
import csv


def publish(rows, path):
    pending = path.with_suffix('.pending')
    with pending.open('w', encoding='utf8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['station', 'day', 'samples', 'mean_cm', 'alert'])
        for station, day, size, mean, alert in rows:
            writer.writerow([station, day, size, mean, int(alert)])
    pending.replace(path)
