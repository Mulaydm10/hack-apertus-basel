> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Experiments

Every spike gets the next `EXP-####` and one row in `experiment_log.md`. Schema (fixed):

`ID | date time CET | who | question (Q-####) | setup (model+version, commit) | result (number) | verdict | log dir`

Append only. A result that changes a decision is cited in an ADR. Raw output goes to
`logs/<EXP-####>_<YYYY-MM-DD>_<slug>/`. Record failures too. No number without a run behind it.
