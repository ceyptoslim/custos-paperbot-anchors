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
store between runs rather than tracking it minute by minute. What that schedule
actually delivered, measured across the first 62 epochs on 27 December 2026, is
3.97 runs a day over 15.6 days, a median interval of 5.25 hours and a longest
gap of 18.5 hours. A run with nothing new to anchor still writes an epoch, and
the section below explains why.

### Every run leaves a mark, including the quiet ones

An epoch used to be written only when the store had moved, on the reasoning that a
second epoch with the same length and head says nothing new. That holds while
nobody is reading the series. Once someone outside is verifying it, a missing
epoch has to mean something, and the quiet return made it mean two things at once:
either the store did not move, or this process never ran. Only one of those is
innocent.

So a run with nothing to anchor still writes an epoch repeating the length and
head. That is a heartbeat, and it says this process observed this store at this
time. Repeated lengths are how you recognise one: consecutive epochs carrying the
same chain_length and the same head_hash are heartbeats, and a change in the length
is a run where the store moved.

The propositions tolerate this. P3 requires only that epochs increase, which they
do. P2 and P4 compare each anchor against the record at that length rather than
requiring the length to grow, so a repeated length verifies exactly as a new one
does. Verified on 14 December 2026 with five epochs sharing one length: all six
propositions ESTABLISHED.

### The gate block: when a flat length is not a quiet store

A heartbeat says this process observed this store at this time. It does not say
the store was able to grow. Those came apart between 14 and 16 December 2026: the
store stood at length 34 for 28 hours while every proposal was refused as
`action_gate_record_unwritable`, because the content store directory was missing
and the gate could not record a decision. The gate failed closed and wrote
nothing, the build stayed green, and the heartbeats recorded the flat length
faithfully without saying why.

A refusal the gate could not record never reaches the chain, so reading the store
cannot show it. It exists only in the store owner's own state, which is why each
new epoch now carries a `gate` block read from that state:

```json
"gate": {
  "refusals": 0,
  "last_rule": null,
  "last_at": null,
  "counted_since": "2026-12-16T15:05:00Z"
}
```

Read it beside `chain_length`:

| chain_length | refusals | what it means |
|---|---|---|
| unchanged | unchanged | the store is quiet and the gate is not refusing |
| unchanged | rising | the gate is refusing, so the store cannot grow |
| rising | any | the store moved, and the refusals are context |

`refusals` is a monotonic count of gate refusals, not a count within the epoch, so
the difference between two epochs is what happened between them.
`counted_since` is when the counter began, because a count with no start is not a
count. The five refusals that preceded the counter are in the store's own
`state.json` log and in the commits that fixed the cause; they are not in this
number, and this block does not pretend they are.

The block is inside the anchor hash. Editing `refusals` in an existing epoch
breaks P3, and the RFC 3161 token covers the whole file as well, so the
correction is visible in two independent places. Epochs written before the block
existed carry no `gate` key and hash exactly as they always did, which is why
they still verify.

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

An honest limit, stated because it is easy to overclaim: epochs 1 to 8 and the
policy-commit epoch 1000 were backfilled on 14 December 2026, in one commit at
05:59:48Z, with token times between 05:59:12Z and 05:59:36Z. For those nine the
token proves the file existed by that date, not on the date each one records.
Every head epoch from 9 onward is stamped within the same workflow run that
creates it, one to three seconds after the anchor time, so for those the token is
contemporaneous with the anchor.

Verification lives in the companion repository, `custos-paperbot`, in
`verify_external.py`.
