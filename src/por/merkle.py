"""
Merkle tree utilities for proof-of-reserves demo.

Notes:
- Leaves are hashed using SHA-256 over a canonical JSON representation.
- Tree is built bottom-up; if a level has an odd number of nodes, the last node is duplicated (common Merkle padding).
- Proof format: list of dicts [{"sibling": hex, "position": "left"|"right"}]
"""

from __future__ import annotations

import hashlib
import json
from typing import Dict, List, Tuple

JsonLike = Dict[str, object]
Hash = bytes


def _canonical_json(data: JsonLike) -> str:
    """Return a stable JSON string (sorted keys, no spaces)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def hash_leaf(data: JsonLike) -> Hash:
    """Hash a reserve record into a leaf hash."""
    payload = _canonical_json(data).encode("utf-8")
    return hashlib.sha256(payload).digest()


def build_merkle_tree(leaves: List[Hash]) -> List[List[Hash]]:
    """Build Merkle tree levels (bottom-up list of levels)."""
    if not leaves:
        raise ValueError("No leaves provided")
    tree: List[List[Hash]] = [leaves]
    current = leaves
    while len(current) > 1:
        next_level: List[Hash] = []
        for i in range(0, len(current), 2):
            left = current[i]
            right = current[i + 1] if i + 1 < len(current) else current[i]
            next_level.append(hashlib.sha256(left + right).digest())
        tree.append(next_level)
        current = next_level
    return tree


def merkle_root(tree: List[List[Hash]]) -> Hash:
    """Get root hash from a tree (output of build_merkle_tree)."""
    return tree[-1][0]


def generate_proof(index: int, tree: List[List[Hash]]) -> List[Dict[str, str]]:
    """
    Generate a Merkle proof for the leaf at `index`.
    Proof is a list of sibling hashes with positions.
    """
    proof: List[Dict[str, str]] = []
    for level in tree[:-1]:  # exclude root level
        level_len = len(level)
        is_last = index == level_len - 1 and level_len % 2 == 1
        sibling_index = index - 1 if index % 2 == 1 else index + 1
        if sibling_index >= level_len:
            sibling_index = index  # duplicate if no sibling
        sibling = level[sibling_index]
        position = "left" if sibling_index < index else "right"
        proof.append({"sibling": sibling.hex(), "position": position})
        index //= 2
    return proof


def verify_proof(leaf: Hash, proof: List[Dict[str, str]], root: Hash) -> bool:
    """Verify a Merkle proof."""
    computed = leaf
    for step in proof:
        sibling = bytes.fromhex(step["sibling"])
        if step["position"] == "left":
            computed = hashlib.sha256(sibling + computed).digest()
        else:
            computed = hashlib.sha256(computed + sibling).digest()
    return computed == root


__all__ = [
    "hash_leaf",
    "build_merkle_tree",
    "merkle_root",
    "generate_proof",
    "verify_proof",
]
