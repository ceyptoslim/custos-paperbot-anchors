# paper bot anchors

Append-only anchor log for the paper bot's CUSTOS audit chain.

One file per anchored epoch at `anchors/<tenant>/epoch-N.json`. Each record
carries `chain_length`, `head_hash`, `prev_anchor_hash` and its own
`anchor_hash`, so the anchors form a chain of their own.

Two kinds of record live here. Epochs 1 through 999 are **head anchors**: the
length and head hash of the audit chain at a moment in time. Epochs from 1000 up
are **policy commits**: the digest of the policy set that the audit records cite.
The ranges are separate because the writing library numbers the two kinds
independently while giving both the same filename pattern.

This repository holds chain heads and policy digests only. It does not hold the
audit records, so a reader can check that the store they hold is the store that
was anchored, and cannot read the decisions from here.

Verification lives in the companion repository, `custos-paperbot`, in
`verify_external.py`.
