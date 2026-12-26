"""What a match decision does once it is applied: merged charts, not pairs.

Every other number in this repo is per pair, which is how matchers are
usually scored. A master patient index does not stop at pairs. If A matches B
and B matches C, A, B and C become one chart, whether or not A and C would
ever have been matched on their own. That is transitive closure, and it moves
both errors:

  over-merge grows   one wrong link can pull a whole second person, with
                     every one of their records, into someone else's chart
  under-merge shrinks a chain can join two records of the same person that
                     were never compared, including pairs blocking discarded

So this module merges every pair at or above the threshold (union-find), then
counts errors in the merged charts:

  over_merge             record pairs in one chart that belong to different
                         people
  under_merge            record pairs of one person left in different charts
                         (blocking losses included, since they are never
                         linked directly)
  mixed_charts           charts that hold more than one person
  people_in_mixed_charts how many distinct people share a chart with someone else,
                         which is the count of people who could be handed
                         another person's record
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import groupby

from .generate import Record


def _pairs(n: int) -> int:
    return n * (n - 1) // 2


def merge(record_ids: list[str], scored: list[tuple[str, str, float]],
          threshold: float) -> list[list[str]]:
    """Charts after merging every scored pair at or above the threshold."""
    parent = {r: r for r in record_ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b, s in scored:
        if s >= threshold:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
    charts: dict[str, list[str]] = defaultdict(list)
    for r in record_ids:
        charts[find(r)].append(r)
    return sorted((sorted(c) for c in charts.values()), key=lambda c: c[0])


def chart_errors(records: list[Record], scored: list[tuple[str, str, float]],
                 threshold: float) -> dict:
    person = {r.record_id: r.person_id for r in records}
    true_pairs = sum(_pairs(n) for n in Counter(person.values()).values())
    charts = merge(list(person), scored, threshold)

    linked = same = 0
    mixed = records_mixed = 0
    people_mixed: set[str] = set()
    for chart in charts:
        per_person = Counter(person[r] for r in chart)
        linked += _pairs(len(chart))
        same += sum(_pairs(n) for n in per_person.values())
        if len(per_person) > 1:
            mixed += 1
            people_mixed.update(per_person)
            records_mixed += len(chart)
    return {
        "threshold": round(threshold, 3),
        "over_merge": linked - same,
        "under_merge": true_pairs - same,
        "mixed_charts": mixed,
        "people_in_mixed_charts": len(people_mixed),
        "records_in_mixed_charts": records_mixed,
        "largest_chart": max((len(c) for c in charts), default=0),
    }


def chart_sweep(records: list[Record], scored: list[tuple[str, str, float]],
                thresholds) -> list[dict]:
    """chart_errors at every threshold in one pass.

    Lowering the threshold only ever adds links, so pairs are merged from the
    highest score down and the counts are updated as charts join, instead of
    re-merging from scratch at each threshold. Same numbers as calling
    chart_errors per threshold (tested), several times faster.
    """
    person = {r.record_id: r.person_id for r in records}
    true_pairs = sum(_pairs(n) for n in Counter(person.values()).values())
    parent = {r: r for r in person}
    members: dict[str, Counter] = {r: Counter({person[r]: 1}) for r in person}
    size = {r: 1 for r in person}
    linked = same = mixed = records_mixed = 0
    # Each person may appear in several mixed charts while their records
    # remain split. Track the count of mixed charts per person so that the
    # reported number of affected people is a distinct-person count.
    mixed_memberships: Counter[str] = Counter()
    largest = 1 if person else 0

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def is_mixed(root: str) -> bool:
        return len(members[root]) > 1

    links = sorted(scored, key=lambda p: -p[2])
    out = {}
    i = 0
    for t in sorted(thresholds, reverse=True):
        while i < len(links) and links[i][2] >= t:
            ra, rb = find(links[i][0]), find(links[i][1])
            i += 1
            if ra == rb:
                continue
            if size[ra] < size[rb]:
                ra, rb = rb, ra
            for root in (ra, rb):
                if is_mixed(root):
                    mixed -= 1
                    for pid in members[root]:
                        mixed_memberships[pid] -= 1
                        if mixed_memberships[pid] == 0:
                            del mixed_memberships[pid]
                    records_mixed -= size[root]
            ca, cb = members[ra], members[rb]
            linked += size[ra] * size[rb]
            same += sum(n * ca.get(p, 0) for p, n in cb.items())
            ca.update(cb)
            del members[rb]
            parent[rb] = ra
            size[ra] += size.pop(rb)
            largest = max(largest, size[ra])
            if is_mixed(ra):
                mixed += 1
                mixed_memberships.update(ca.keys())
                records_mixed += size[ra]
        out[t] = {
            "threshold": round(t, 3),
            "over_merge": linked - same,
            "under_merge": true_pairs - same,
            "mixed_charts": mixed,
            "people_in_mixed_charts": len(mixed_memberships),
            "records_in_mixed_charts": records_mixed,
            "largest_chart": largest,
        }
    return [out[t] for t in thresholds]



def guarded_merge(records: list[Record], scored: list[tuple[str, str, float]],
                  threshold: float, field: str = "identifier",
                  ) -> tuple[list[list[str]], list[tuple[str, str]]]:
    """Charts after merging with one guard: never join two charts that each
    hold a value in `field` when no value is shared between them.

    This is the guard the Limits section names: a production master patient
    index usually refuses to merge two charts that already disagree on an
    identifier, and sends the pair to review instead. Links are applied from
    the highest score down, so a chart's identifiers are fixed by its
    strongest links before weaker ones are tried. Equal-score connected
    components with conflicting known identifiers are held in full rather than
    arbitrarily choosing which chart gets an ambiguous record. A blank value never blocks
    anything, so with no identifier on file the guard does nothing at all.

    Returns the charts and the links the guard refused: links at or above the
    threshold that would have joined two different charts.
    """
    value = {r.record_id: getattr(r, field) for r in records}
    parent = {r: r for r in value}
    ids: dict[str, set[str]] = {r: ({v} if v else set()) for r, v in value.items()}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    refused: list[tuple[str, str]] = []
    ordered = sorted(((min(a, b), max(a, b), s) for a, b, s in scored),
                     key=lambda p: (-p[2], p[0], p[1]))
    for score, links in groupby(ordered, key=lambda p: p[2]):
        if score < threshold:
            break
        # Equal scores are simultaneous evidence. A missing-ID chart may be
        # linked equally strongly to two charts with conflicting identifiers;
        # do not choose arbitrarily based on input order or record ID.
        edges = [(a, b, find(a), find(b)) for a, b, _ in links
                 if find(a) != find(b)]
        adjacency = defaultdict(set)
        for _, _, ra, rb in edges:
            adjacency[ra].add(rb)
            adjacency[rb].add(ra)
        blocked = set()
        seen = set()
        for root in sorted(adjacency):
            if root in seen:
                continue
            component = set()
            pending = [root]
            while pending:
                current = pending.pop()
                if current in component:
                    continue
                component.add(current)
                pending.extend(adjacency[current] - component)
            seen.update(component)
            if len(set().union(*(ids[r] for r in component))) > 1:
                blocked.update(component)
        for a, b, ra, rb in edges:
            if ra in blocked:
                refused.append((a, b))
                continue
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
                ids[rb] |= ids.pop(ra)
    charts: dict[str, list[str]] = defaultdict(list)
    for r in value:
        charts[find(r)].append(r)
    return sorted((sorted(c) for c in charts.values()), key=lambda c: c[0]), refused


def errors_in_charts(records: list[Record], charts: list[list[str]]) -> dict:
    """The chart_errors counts for an already-merged set of charts."""
    person = {r.record_id: r.person_id for r in records}
    true_pairs = sum(_pairs(n) for n in Counter(person.values()).values())
    linked = same = mixed = records_mixed = 0
    people_mixed: set[str] = set()
    for chart in charts:
        per_person = Counter(person[r] for r in chart)
        linked += _pairs(len(chart))
        same += sum(_pairs(n) for n in per_person.values())
        if len(per_person) > 1:
            mixed += 1
            people_mixed.update(per_person)
            records_mixed += len(chart)
    return {
        "over_merge": linked - same,
        "under_merge": true_pairs - same,
        "mixed_charts": mixed,
        "people_in_mixed_charts": len(people_mixed),
        "records_in_mixed_charts": records_mixed,
        "largest_chart": max((len(c) for c in charts), default=0),
    }


def guarded_chart_errors(records: list[Record],
                         scored: list[tuple[str, str, float]],
                         threshold: float, field: str = "identifier") -> dict:
    """chart_errors with the identifier guard applied, plus how many links the
    guard refused and how many of those were truly one person (the guard's own
    cost: a typo in one copy of the identifier blocks a correct merge)."""
    charts, refused = guarded_merge(records, scored, threshold, field)
    person = {r.record_id: r.person_id for r in records}
    return {
        "threshold": round(threshold, 3),
        **errors_in_charts(records, charts),
        "links_refused": len(refused),
        "links_refused_same_person": sum(person[a] == person[b] for a, b in refused),
    }
