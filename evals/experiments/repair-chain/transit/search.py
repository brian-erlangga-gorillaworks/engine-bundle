"""Earliest arrival with a transfer buffer and a limit on changes."""
from collections import defaultdict


def find(legs, origin, destination, start, accessible, buffer, max_changes):
    outgoing = defaultdict(list)
    for leg in legs:
        if accessible and not leg.step_free:
            continue
        outgoing[leg.origin].append(leg)

    def walk(stop, ready, visited, path):
        if stop == destination:
            yield path
            return
        if len(path) > max_changes:
            return
        for leg in outgoing[stop]:
            if leg.start < ready or leg.destination in visited:
                continue
            yield from walk(leg.destination, leg.end + buffer, visited | {leg.destination}, path + [leg])

    choices = walk(origin, start, {origin}, [])
    return min(choices, key=lambda path: (path[-1].end, len(path), sum(leg.fare for leg in path)),
               default=[])
