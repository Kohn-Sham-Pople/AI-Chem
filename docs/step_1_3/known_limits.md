# Outstanding external gates and supported boundaries

- S13-15 actual SGE option/default/-V/node equivalence, S13-16 exact target/local
  scheduler-only pilot/RQS and S13-17 actual verified d/f submission are NOT_RUN.
  These are cloud acceptance statuses. The user reports two completed OGE 6.2u7
  scheduler pilots and the original 402 tests passing on the target. This parser
  work still needs read-only local revalidation, including RQS v2 evidence and
  Controller policy migration; it authorizes no further pilot or Cron activation.
  See oge_6_2u7_parser_acceptance.md and rqs_admission_migration.md.
- Fixture dialect sge_xml_v1 now covers strict OGE 6.2u7 C/English dates only with
  an explicit approved profile timezone. Missing IANA data, DST gaps/folds, unknown
  namespaces/states, unconfirmed pending/held coverage,
  unhandled serial/PE details or arrays block before dispatch. Do not certify a
  local distribution from an internet manual or a passing mock. A reviewed adapter
  extension may be needed after private local capability inventory.
- Real f/d run.sh/Input/POTCAR, actual SGE paths/versions/SGE_ROOT/CELL/qmaster,
  owner, hard quota, defaults/JSV, local environment comparison and local storage
  were not accessed by cloud Codex. No real private profile/proof is embedded.
- The fixed -clear/-q all.q command may change preserve_source execution behavior.
  Missing source/script/command/env-bound proof or explicit change approval is a
  live blocker. Unknown site directives do not get silently overridden.
- Source/preparation files are unchanged. verify_bundle is reused and requires a
  supported Step1-2 schema. Extra runtime files block a *new* use; existing submitted
  identity lookup does not claim current runtime outputs are scientifically valid.
- State/receipt storage must be complete, durable, master-local and operated by
  cooperating single-lock writers. Same-account malicious edits, total loss of DB
  plus independent ledger/registration history, NFS and active-active are outside
  the correctness guarantee. Restore is an operational pause/review contract.
- Receipt/SGE identity evidence is not a scientific validator. qacct exit status,
  a disappeared job or elapsed grace never produces scientific success or retry.
- Native RQS v2 evidence covers an enabled per-user cluster-wide hard cap of 320
  running slots, with pending_included=false. It does not limit queued requests.
  Coverage, first-match rules, exemptions and AR bypasses need private local
  review; unknown coverage blocks. Controller conservative_all_active_v1 counts
  pending/held/error jobs and unseen reservations independently. It cannot
  atomically coordinate unrelated manual submitters; only the applicable native
  hard cap protects scheduler running allocations. Pilot outstanding cap stays one.
- Legacy RQS v1 evidence cannot authorize new dispatch. Re-attestation and a new
  explicit profile revision are required; no automatic approval/DB migration is
  performed. Old fenced intents retain identity recovery and never resubmit.
  Legacy unfenced pending intents remain blocked for explicit operational review;
  a revised profile cannot allocate a duplicate run of the same bundle/science.
- This Step adds no scheduling/backfill, monitoring loop, stage generation/advance,
  retry recipe, cancellation, VASP/MPI execution, SSH/HTTP client or notifications.
- RQS/defaults/precedence evidence is trusted local operator attestation, not a
  cryptographic defense against its editor. Site changes require revocation/new
  reviewed profiles. Hashes are integrity links and do not supply missing approval.

- Invoke strict dry-run with Python -B or PYTHONDONTWRITEBYTECODE=1 as documented.
  Interpreter startup/import cache writes before application code are outside the
  planner's control; the verified invocation suppresses bytecode caches too.
