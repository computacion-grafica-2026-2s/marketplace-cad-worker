"""Helpers to walk the labelled assembly tree."""

from __future__ import annotations

from collections.abc import Iterator

from build123d import Shape


def leaves(node: Shape) -> Iterator[Shape]:
    """Yield every leaf (a node without children) below `node`."""
    children = list(node.children)
    if not children:
        yield node
        return
    for child in children:
        yield from leaves(child)


def walk(node: Shape, depth: int = 0) -> Iterator[tuple[int, Shape]]:
    """Yield (depth, node) for every node below the root; root children have depth 1."""
    for child in node.children:
        yield depth + 1, child
        yield from walk(child, depth + 1)
