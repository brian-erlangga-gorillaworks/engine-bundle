"""Determine the dispatch route and charge once per parcel."""
from math import ceil


def quote(order, rules):
    site = rules[order.site]
    express = order.priority == 'rush'
    carrier = site['express'] if express else site['ground']
    parcels = ceil(order.quantity / site['capacity'])
    cost = parcels * site['price'] + (site['rush'] if express else 0)
    return carrier, cost
