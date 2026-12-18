"""Expand operating-day exceptions before searching the network."""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Leg:
    route: str
    origin: str
    destination: str
    start: int
    end: int
    fare: int
    step_free: bool


def minutes(value):
    hours, mins = map(int, value.split(':'))
    if mins not in range(60) or hours < 0:
        raise ValueError('Invalid service clock')
    return hours * 60 + mins


def departures(feed, day):
    weekday = date.fromisoformat(day).weekday()
    for row in feed:
        if day in row['skip']:
            continue
        if weekday not in row['weekdays'] and day not in row['extra']:
            continue
        start, end = minutes(row['depart']), minutes(row['arrive'])
        if end < start:
            end += 1440
        yield Leg(row['route'], row['from'], row['to'], start, end, row['fare'], row['accessible'])
