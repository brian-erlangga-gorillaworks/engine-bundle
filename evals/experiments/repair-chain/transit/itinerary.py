"""Local service times can extend beyond midnight."""
from datetime import datetime, timedelta
import json


def save(path, day, cents, destination):
    midnight = datetime.fromisoformat(day)

    def stamp(minutes):
        return (midnight + timedelta(minutes=minutes)).isoformat(timespec='minutes')

    legs = [dict(route=leg.route, origin=leg.origin, destination=leg.destination,
                 depart=stamp(leg.start), arrive=stamp(leg.end)) for leg in path]
    data = dict(day=day, cents=cents, legs=legs)
    staged = destination.with_suffix('.pending')
    staged.write_text(json.dumps(data), encoding='utf8')
    staged.replace(destination)
