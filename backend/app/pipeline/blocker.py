"""Initial pipeline scaffold for O(1) Inverted Hash Indexing and Disjoint Set Union (DSU).

Full matching logic and canonical normalization integration are completed in Milestone 3.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


class DisjointSetUnion:
    """Disjoint Set Union (Union-Find) with path compression and union by rank."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}
        self.rank: dict[str, int] = {}

    def add(self, item: str) -> None:
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0

    def find(self, item: str) -> str:
        self.add(item)
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, a: str, b: str) -> str:
        root_a = self.find(a)
        root_b = self.find(b)
        if root_a == root_b:
            return root_a
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
        return root_a

    def groups(self) -> dict[str, list[str]]:
        buckets: dict[str, list[str]] = defaultdict(list)
        for item in self.parent:
            buckets[self.find(item)].append(item)
        return dict(buckets)


@dataclass
class InvertedContactIndex:
    """O(1) hash buckets keyed by normalized identifiers for zero-O(N^2) blocking."""

    by_email: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_phone: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_domain: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_company_stem: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_shared_inbox: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_normalized_name: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
