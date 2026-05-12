"""
Merkle metadata generation for reserve records.
"""

from __future__ import annotations

from typing import Dict, List

from src.por.merkle import build_merkle_tree, generate_proof, hash_leaf, merkle_root, verify_proof


def generate_merkle_metadata(records: List[Dict], prove_index: int = 0) -> Dict:
    leaves = [hash_leaf(r) for r in records]
    tree = build_merkle_tree(leaves)
    root_hex = merkle_root(tree).hex()
    idx = max(0, min(prove_index, len(records) - 1))
    proof = generate_proof(idx, tree)
    verified = verify_proof(leaves[idx], proof, bytes.fromhex(root_hex))
    return {
        "merkle_root": f"0x{root_hex}",
        "proof_for_index": idx,
        "proof": proof,
        "verified": bool(verified),
        "record_count": len(records),
    }

