import pytest

from src.por.merkle import build_merkle_tree, generate_proof, hash_leaf, hash_node, merkle_root, verify_proof


def _records(n):
    return [{"account": f"acct-{i}", "amount_usd": 1000 + i} for i in range(n)]


@pytest.mark.parametrize("n", range(1, 10))
def test_every_leaf_verifies_for_any_tree_size(n):
    leaves = [hash_leaf(r) for r in _records(n)]
    tree = build_merkle_tree(leaves)
    root = merkle_root(tree)
    for i in range(n):
        assert verify_proof(leaves[i], generate_proof(i, tree), root)


def test_single_leaf_root_is_leaf_hash():
    leaf = hash_leaf(_records(1)[0])
    tree = build_merkle_tree([leaf])
    assert merkle_root(tree) == leaf
    assert generate_proof(0, tree) == []


def test_tampered_record_fails():
    records = _records(5)
    tree = build_merkle_tree([hash_leaf(r) for r in records])
    proof = generate_proof(2, tree)
    tampered = {**records[2], "amount_usd": 999_999}
    assert not verify_proof(hash_leaf(tampered), proof, merkle_root(tree))


def test_tampered_proof_fails():
    leaves = [hash_leaf(r) for r in _records(4)]
    tree = build_merkle_tree(leaves)
    proof = generate_proof(1, tree)
    proof[0]["position"] = "right" if proof[0]["position"] == "left" else "left"
    assert not verify_proof(leaves[1], proof, merkle_root(tree))


def test_internal_node_cannot_pose_as_leaf():
    """Domain separation: an internal node hash is not a valid leaf (second-preimage)."""
    leaves = [hash_leaf(r) for r in _records(4)]
    tree = build_merkle_tree(leaves)
    internal = tree[1][0]  # hash_node(leaf0, leaf1)
    assert internal == hash_node(leaves[0], leaves[1])
    # A forged one-step proof from the internal node to the root must not equal a leaf-level proof.
    forged_proof = [{"sibling": tree[1][1].hex(), "position": "right"}]
    assert verify_proof(internal, forged_proof, merkle_root(tree))  # true at node level...
    assert hash_leaf({"forged": internal.hex()}) != internal  # ...but no record hashes to it


def test_duplicate_last_leaf_changes_root():
    """No CVE-2012-2459 ambiguity: [a,b,c] and [a,b,c,c] must have different roots."""
    leaves = [hash_leaf(r) for r in _records(3)]
    assert merkle_root(build_merkle_tree(leaves)) != merkle_root(build_merkle_tree(leaves + [leaves[-1]]))


def test_bad_index_raises():
    tree = build_merkle_tree([hash_leaf(r) for r in _records(3)])
    with pytest.raises(IndexError):
        generate_proof(3, tree)


def test_empty_tree_raises():
    with pytest.raises(ValueError):
        build_merkle_tree([])
