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

Anchoring is scheduled hourly at :20 by a workflow in this repository, which reads
the companion repository's published store anonymously and commits the new epoch
here using only this repository's token. GitHub runs scheduled workflows on a
best-effort basis, so a run can arrive late or be dropped; the log trails the
store between runs rather than tracking it minute by minute, and the skip guard
means a run with nothing new to anchor writes no epoch.

## Timestamps: the part the operator cannot forge

Every anchor carries a `.tsr` file, an RFC 3161 timestamp token from Sectigo's
public time stamp authority, whose certificate chain reaches a root in every
operating system's trust store. The token binds that exact anchor file to a time.

This exists because the anchor log and the store are held by the same account. An
operator who rewrites the store, recomputes the chain and re-anchors both
repositories produces a pair that reports all six propositions ESTABLISHED. That
was measured. What they cannot do is produce a timestamp that predates the
rewrite, because the authority signed it and they do not control the authority.

Verify one, with no trust in this repository beyond the token itself:

    python3 timestamp.py verify anchors/paperbot/epoch-7.json

That extracts the signer chain from the token, checks it against the system CA
bundle, and confirms the imprint matches the file. Change one byte of the anchor
and it fails.

An honest limit, stated because it is easy to overclaim: epochs 1 to 8 were
backfilled on 14 December 2026, so their tokens prove those anchors existed by
that date, not that they existed on the date each one records. Every epoch from 9
onward is stamped within the same workflow run that creates it, so for those the
token is contemporaneous with the anchor.

Verification lives in the companion repository, `custos-paperbot`, in
`verify_external.py`.
