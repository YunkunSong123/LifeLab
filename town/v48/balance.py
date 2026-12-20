"""Online allocation. Counts belong to one world and never depend on any answer."""

import random


def minimum_assignment(cost):
    """Hungarian algorithm. Return the row assigned to each column of a square matrix."""
    size = len(cost)
    # Row and column zero are sentinels for the augmenting path.
    owner = [0] * (size + 1)
    row_price = [0] * (size + 1)
    column_price = [0] * (size + 1)
    for start in range(1, size + 1):
        owner[0] = start
        best = [float("inf")] * (size + 1)
        parent = [0] * (size + 1)
        visited = set()
        column = 0
        while owner[column]:
            visited.add(column)
            row = owner[column]
            step = float("inf")
            for other in range(1, size + 1):
                if other in visited:
                    continue
                gap = cost[row - 1][other - 1] - row_price[row] - column_price[other]
                if gap < best[other]:
                    best[other] = gap
                    parent[other] = column
                if best[other] < step:
                    step, next_column = best[other], other
            for other in range(size + 1):
                if other in visited:
                    row_price[owner[other]] += step
                    column_price[other] -= step
                else:
                    best[other] -= step
            column = next_column
        while column:
            previous = parent[column]
            owner[column] = owner[previous]
            column = previous
    return [row - 1 for row in owner[1:]]


def allocate(counts, key, model, kind, items):
    """Minimize the increase in summed squared position counts, randomizing ties."""
    items = sorted(items)
    size = len(items)
    if not size or size != len(set(items)):
        raise ValueError("待排列的菜单为空或含重复选项")
    group = counts.setdefault(model, {}).setdefault(kind, {}).setdefault(str(size), {})
    rng = random.Random(f"position48/{key}/{model}/{kind}")
    # Incrementing a cell with count c costs 2*c+1. All tie-breaks together
    # cost less than one exposure, even when the menu grows.
    scale = 65536 * size
    costs = []
    for item in items:
        row = group.setdefault(item, [0] * size)
        costs.append([n * scale + rng.getrandbits(16) for n in row])
    order = [items[index] for index in minimum_assignment(costs)]
    for rank, item in enumerate(order):
        group[item][rank] += 1
    return order
