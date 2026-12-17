"""Apply a discounted transfer and an optional daily ceiling."""


def fare(path, rules):
    total = 0
    for i, leg in enumerate(path):
        discount = 0
        if i and leg.start - path[i - 1].end <= rules['window']:
            discount = rules['rebate']
        total += max(0, leg.fare - discount)
    return min(total, rules['ceiling'])
