from src.por.merkle import build_merkle_tree, generate_proof, hash_leaf, merkle_root, verify_proof
from src.por.reserves_simulator import generate_sample_reserves, to_dicts


def test_merkle_proof_roundtrip():
    records = to_dicts(generate_sample_reserves(4))
    leaves = [hash_leaf(r) for r in records]
    tree = build_merkle_tree(leaves)
    root = merkle_root(tree)

    idx = 2
    proof = generate_proof(idx, tree)
    assert verify_proof(leaves[idx], proof, root)
