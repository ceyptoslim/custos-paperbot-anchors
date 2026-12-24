"""Anchor the paper bot's audit chain head into this repository.

Self-contained on purpose. The code that anchors lives with the anchors, not
with the repository being audited, so a store that was rewritten cannot bring
its own anchoring logic along with it. This script reads a checkout of
ceyptoslim/custos-paperbot and never writes to it.

Two anchor kinds share this repository. Epochs 1-999 are head anchors, the
chain length and head hash at a moment in time. Epochs from 1000 up are policy
commits, the digest of the policy set the audit records cite. The ranges are
separate because the writing library numbers the two kinds independently while
giving both the same filename.

Usage:
    python3 anchor_runner.py --store-repo ../store --anchor-repo .
"""

import argparse
import hashlib
import json
import os
import sys

TENANT_ID = "paperbot"
POLICY_EPOCH_BASE = 1000


def gate_block(store_repo):
    """The store owner's own refusal count, read from the state it publishes.

    A refusal the gate could not record never reaches the chain, so the store can
    stand at one length while the gate refuses every proposal. That is what
    happened from 14 to 16 December: length 34 for 28 hours, five proposals
    refused as action_gate_record_unwritable, and the heartbeats recorded the flat
    length faithfully without saying why. A repeated length meant two things and
    the third, a writer that cannot write, had no representation.

    This block gives it one. A flat length with a rising count reads as a closed
    gate; a flat length with an unchanged count reads as a quiet store. The block
    is inside the anchor hash, so it cannot be adjusted afterwards without
    breaking P3.

    Returns None when the file or the key is absent, which leaves the anchor
    without a block rather than inventing one.
    """
    path = os.path.join(store_repo, "state.json")
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except Exception:
        return None
    gr = state.get("gate_refusals")
    if not isinstance(gr, dict):
        return None
    block = {
        "refusals": int(gr.get("count", 0)),
        "last_rule": gr.get("last_rule"),
        "last_at": gr.get("last_at"),
        "counted_since": gr.get("since"),
    }
    # The counter definition's digest travels with the anchor, so a reader can
    # anchor the definition and not only the counts taken under it. An absent
    # file means an absent field rather than a guessed digest.
    definition = os.path.join(store_repo, "metrics", "counter-definition-v3.json")
    try:
        with open(definition, "rb") as fh:
            block["counter_definition_sha256"] = hashlib.sha256(fh.read()).hexdigest()
    except Exception:
        pass
    # A digest of the published tuple, and when it was generated. A stale counter
    # and a current one otherwise look identical to a holder, who has to notice the
    # drift themselves. With these two fields staleness is visible in the anchor.
    counter = os.path.join(store_repo, "metrics", "counter.json")
    try:
        with open(counter, "rb") as fh:
            raw = fh.read()
        block["counter_digest"] = hashlib.sha256(raw).hexdigest()
        block["counter_generated_at"] = json.loads(raw).get("generated_at_utc")
    except Exception:
        pass
    return block


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store-repo", required=True,
                    help="path to a checkout of custos-paperbot")
    ap.add_argument("--anchor-repo", default=".",
                    help="path to this anchor repository")
    a = ap.parse_args()

    audit_db = os.path.join(a.store_repo, "audit.db")
    policy_db = os.path.join(a.store_repo, "policy.db")
    if not os.path.isfile(audit_db):
        print(f"  no store at {audit_db}")
        return 2

    # Persistence is resolved from the environment when a tenant is built.
    os.environ["AUDIT_DB_PATH"] = audit_db
    os.environ["POLICY_DB_PATH"] = policy_db

    from custos.custody import AnchorManager, GitAnchorSink
    from custos.tenant import TenantConfig, TenantManager

    tm = TenantManager()
    tm.register(TENANT_ID, TenantConfig(tenant_id=TENANT_ID))
    chain = tm.get_strict(TENANT_ID).audit_chain

    before = chain.head()[0]

    sink = GitAnchorSink(a.anchor_repo)
    existing = sink.load_anchors()
    heads = [x for x in existing if x.get("kind") != "policy_commit"]
    pols = [x for x in existing if x.get("kind") == "policy_commit"]

    head_mgr = AnchorManager([sink], lambda: {TENANT_ID: chain},
                             anchor_n=1, anchor_t=1.0,
                             metadata_provider=lambda _t: gate_block(a.store_repo))
    if heads:
        last = max(heads, key=lambda d: int(d["epoch"]))
        st = head_mgr._tenant_state(TENANT_ID)
        st["epoch"] = int(last["epoch"])
        st["length"] = int(last["chain_length"])
        st["anchor_hash"] = last["anchor_hash"]
        st["last_anchor_utc"] = last.get("anchored_at_utc")

    policy_mgr = AnchorManager([sink], lambda: {TENANT_ID: chain},
                               anchor_n=1, anchor_t=1.0)
    st = policy_mgr._policy_state.setdefault(
        f"policy::{TENANT_ID}",
        {"epoch": POLICY_EPOCH_BASE - 1, "anchor_hash": "0" * 64},
    )
    if pols:
        last = max(pols, key=lambda d: int(d["epoch"]))
        st["epoch"] = int(last["epoch"])
        st["anchor_hash"] = last["anchor_hash"]
    else:
        st["epoch"] = POLICY_EPOCH_BASE - 1

    length, head_hash = chain.head()
    heartbeat = False
    if heads:
        last = max(heads, key=lambda d: int(d["epoch"]))
        if (int(last["chain_length"]) == int(length)
                and last["head_hash"] == head_hash):
            heartbeat = True

    # Anchor on every run, including runs where the store did not move.
    #
    # The earlier behaviour was to return quietly here, on the reasoning that a
    # second epoch with the same length and head says nothing new. That reasoning
    # holds only while nothing depends on knowing the runner was alive. Once an
    # outside holder is verifying the series, a missing epoch has to mean
    # something, and with the quiet return it means two things at once: either
    # the store did not move, or this process never ran. Those are not the same
    # claim and only one of them is innocent.
    #
    # So a run with nothing to anchor still writes an epoch that repeats the
    # length and head. It is a heartbeat: it says this process observed this
    # store at this time. The epoch number still advances, so P3 stays intact,
    # and P2 and P4 both tolerate a repeated length because they compare each
    # anchor against the record at that length rather than requiring growth.
    head_mgr.anchor_due(force=True)

    after = chain.head()[0]
    if after != before:
        # Never anchor a store this script changed: the length would not match
        # the store a reader can fetch, and the mismatch would read as tampering.
        print(f"  store length moved {before} -> {after}; refusing to anchor")
        return 3

    anchors = sink.load_anchors()
    new_heads = [x for x in anchors if x.get("kind") != "policy_commit"]
    last = max(new_heads, key=lambda d: int(d["epoch"])) if new_heads else None
    print(f"  store length {after}   anchors {len(existing)} -> {len(anchors)}")
    if last:
        kind = "heartbeat" if heartbeat else "head"
        print(f"  epoch {last['epoch']}  {kind}  length {last['chain_length']}  "
              f"head {last['head_hash'][:16]}  prev {last['prev_anchor_hash'][:16]}")
        g = last.get("gate")
        if g:
            print(f"  gate refusals {g.get('refusals')}  last {g.get('last_rule')}"
                  f" at {g.get('last_at')}  counted since {g.get('counted_since')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
