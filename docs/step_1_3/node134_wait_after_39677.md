# Direct Wait recovery after Job 39677

Job 39682 consumed this recovery. For its read-only evidence replay, accounting disposition and d-shell pilot checklist, see the [execution boundary final review](node134_final_review.md).

The node134 diagnostic measured 34 expected and 34 observed fixed environment keys. Its only difference was `SHELL`, expected `/bin/bash` and observed `/bin/csh`. This is evidence about Job 39677. Job 39676’s known observation remains its pre-payload `BOUNDARY_ENV_CHANGED` rejection.

## Prepare on the HPC master and stop at plan

Start in the AI-Chem checkout and the working master Python environment used for 39677. Retain the working runtime library paths. The helper restores `$HOME/apps/python39/bin/python3.9`, `$HOME/apps/phase1_pyext` on PYTHONPATH, and the existing static glibc library directory. It restores the previous 39676 collection path from the diagnostic record and prompts for the offline submission config if needed. Its recovery-plan action only prepares local artifacts, performs read-only scheduler reconciliation, and prints the proposed command.

```bash
bash tools/boundary/plan_direct_env.sh recovery-plan
```

Review the plan and stop. Expect a fresh token, `-b y -shell n`, `all.q@node134`, `mpi_32 32`, at most five minutes, the static `ai-chem-handoff` under `handoff-node134-direct-wait-after-39677/build/`, and five arguments binding entry, policy, token and manifest. The export list must omit SHELL. Keep the printed plan SHA256 for separate operator review. Repeating this command before dispatch verifies the prepared release and refreshes terminal evidence.

## What the plan verifies

- The original v3 token authenticates its historical Job 39669 transition. The recovery replays the bootstrap archive, verifies the 185 reviewed external pins and checks the complete diagnostic source tree against the loader-v2 release plus the two pinned reporting changes. The successor uses that existing verified source tree. The recovery leg is registered on the Controller master.
- The helper replays the fenced diagnostic command and verifies its ID, the archived accounting and absence queries, and both copies of the node measurement. It requires fence SHA256 `dabc64e289febac150f78d627b4550bd9253e9a170c01e7a9ad61976d2d312c8`, measurement SHA256 `8a3bce03f759177366757f4eaf54c3c80741d132ec886ecc2cf383b21aec13ff`, and the exact result in `collection-q7dkde0g/result.json`.
- The existing v3 bundle stays at its verified cwd. This requires zero fixed path translations. The recovery policy changes only `SHELL` in the fixed dictionary and moves logging to the new recovery root. The shell executable pin, payload bytes, manifest, library pins and exact environment check carry forward. The native WAIT-mode entry explicitly invokes the pinned Bash with `/bin/bash ./run.sh`.
- The new root contains its own token, policy, static entry, build receipt, and `transition.json` binding the evidence to this identity. A separate permanent Controller fence permits at most one dispatch. The plan and any later authorized submission freshly reconcile jobs 39612, 39639, 39657, 39663, 39669, 39676 and 39677 under the Controller lock. Submission additionally requires exact plan confirmation, current RQS/Dialect proofs, non-AR admission and the 320-slot budget.
- A later recovery collection uses the independent waitpid receipt, matches its child PID to the Bash observer, and compares exit 73 with scheduler accounting. A missing receipt, changed allocation or exit disagreement rejects acceptance. Scientific execution remains PENDING.
