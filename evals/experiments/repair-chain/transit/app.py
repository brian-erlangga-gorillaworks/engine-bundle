"""Route a batch of requests and save an itinerary for each traveler."""
import json
from pathlib import Path
import sys

from itinerary import save
from search import find
from tariff import fare
from timetable import departures, minutes


def run(root, request):
    result = []
    for i, query in enumerate(request['trips']):
        services = departures(request['schedule'], query['day'])
        path = find(services, query['origin'], query['destination'], minutes(query['start']),
                    query['accessible'], query['buffer'], query['changes'])
        cents = fare(path, request['rules'])
        save(path, query['day'], cents, root / f'trip-{i}.json')
        result.append([len(path), cents])
    return result


if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1]), json.load(sys.stdin))))
