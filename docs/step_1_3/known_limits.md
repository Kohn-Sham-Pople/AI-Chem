# Outstanding external gates and supported boundaries

**Final status.** See the [reviewed acceptance matrix](acceptance_matrix.md) for the completed target checks and bounded v9 pilot. Earlier test counts and open field gates below describe historical milestones.

- The user reports 635 tests on target, four lightweight pilots, verified d input,
  parser/accounting PASS, matching LD_LIBRARY_PATH and master-node ldd, and a PATH
  difference. The remaining local checks are in [final HPC acceptance](final_hpc_acceptance.md).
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
- RQS v3 covers 320 non-AR running slots for the owner. External AR is outside
  native quota enforcement. A full owner snapshot and requested-upper-slot
  accounting reduce risk for Controller submissions but cannot serialize external
  writers. Observed AR or ambiguous usage blocks. The supported RQS reader accepts
  an unpartitioned per-user rule in one enabled set, including a literal queue
  proven to be the sole cluster queue by an independently pinned qconf -sql capture.
  Changes to queues or rules require a fresh review. Unrecognized earlier filters
  require review of the actual format. The independent outstanding pilot cap is one.
- Obsolete proof formats block new dispatch. Preserve immutable profile revisions,
  prior proof files and durable state. Fenced recovery can use the original dialect
  record; unfenced pending intents require review if their evidence is obsolete.
- This Step adds no scheduling/backfill, monitoring loop, stage generation/advance,
  retry recipe, cancellation, VASP/MPI execution, SSH/HTTP client or notifications.
- RQS/defaults/precedence evidence is trusted local operator attestation, not a
  cryptographic defense against its editor. Site changes require revocation/new
  reviewed profiles. Hashes are integrity links and do not supply missing approval.

- Invoke strict dry-run with Python -B or PYTHONDONTWRITEBYTECODE=1 as documented.
  Interpreter startup/import cache writes before application code are outside the
  planner's control; the verified invocation suppresses bytecode caches too.
