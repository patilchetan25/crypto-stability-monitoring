"""
Merkle tree utilities for proof-of-reserves.

Follows RFC 6962 (Certificate Transparency) hashing:
- leaf hash  = SHA-256(0x00 || canonical_json(record))
- node hash  = SHA-256(0x01 || left || right)
- an odd node at the end of a level is promoted unchanged (never duplicated)

Domain separation stops an internal node from being passed off as a leaf
(second-preimage attack), and promotion avoids the duplicate-last-node
ambiguity (CVE-2012-2459) where different leaf sets share a root.

Proof format: [{"sibling": hex, "position": "left"|"right"}, ...] from leaf to root.
"""

from __future__ import annotations

import hashlib
import json

JsonLike = dict[str, object]
Hash = bytes

LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"


def _canonical_json(data: JsonLike) -> str:
    """Return a stable JSON string (sorted keys, no spaces)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def hash_leaf(data: JsonLike) -> Hash:
    """Hash a reserve record into a leaf hash."""
    return hashlib.sha256(LEAF_PREFIX + _canonical_json(data).encode("utf-8")).digest()


def hash_node(left: Hash, right: Hash) -> Hash:
    return hashlib.sha256(NODE_PREFIX + left + right).digest()


def build_merkle_tree(leaves: list[Hash]) -> list[list[Hash]]:
    """Build Merkle tree levels (bottom-up list of levels)."""
    if not leaves:
        raise ValueError("No leaves provided")
    tree: list[list[Hash]] = [list(leaves)]
    current = tree[0]
    while len(current) > 1:
        next_level = [hash_node(current[i], current[i + 1]) for i in range(0, len(current) - 1, 2)]
        if len(current) % 2 == 1:
            next_level.append(current[-1])  # promote the odd node
        tree.append(next_level)
        current = next_level
    return tree


def merkle_root(tree: list[list[Hash]]) -> Hash:
    """Get root hash from a tree (output of build_merkle_tree)."""
    return tree[-1][0]


def generate_proof(index: int, tree: list[list[Hash]]) -> list[dict[str, str]]:
    """Generate an inclusion proof for the leaf at `index`."""
    if not 0 <= index < len(tree[0]):
        raise IndexError(f"leaf index {index} out of range")
    proof: list[dict[str, str]] = []
    for level in tree[:-1]:  # exclude root level
        sibling_index = index ^ 1
        if sibling_index < len(level):  # no sibling means the node was promoted
            position = "left" if sibling_index < index else "right"
            proof.append({"sibling": level[sibling_index].hex(), "position": position})
        index //= 2
    return proof


def verify_proof(leaf: Hash, proof: list[dict[str, str]], root: Hash) -> bool:
    """Verify an inclusion proof."""
    computed = leaf
    for step in proof:
        sibling = bytes.fromhex(step["sibling"])
        if step["position"] == "left":
            computed = hash_node(sibling, computed)
        elif step["position"] == "right":
            computed = hash_node(computed, sibling)
        else:
            return False
    return computed == root


def root_hex(records: list[JsonLike]) -> str:
    return "0x" + merkle_root(build_merkle_tree([hash_leaf(r) for r in records])).hex()


def proof_for(records: list[JsonLike], index: int) -> list[dict[str, str]]:
    return generate_proof(index, build_merkle_tree([hash_leaf(r) for r in records]))


__all__ = [
    "hash_leaf",
    "hash_node",
    "build_merkle_tree",
    "merkle_root",
    "generate_proof",
    "verify_proof",
    "root_hex",
    "proof_for",
]
