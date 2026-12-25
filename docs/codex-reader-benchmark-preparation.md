# Codex reader benchmark: preparation blocked

The intended comparison is one trial on each of the 15 tasks in
`tools/savings/results-claude-hard-2026-12-22.json`, for each of Sol alone and
Sol with a Luna reader. The primary agent implements the fix; the reader
investigates and runs tests. Judge each patch with the corresponding SWE-bench
verifier and retain all 30 judgments, including failures. Do not route through
OMR. Raw prompts, rollouts, patches and credentials must remain private.

## Do not launch yet

There is **no benchmark launch or resume command** for these arms. The existing
`tools/savings/codex_delegation.py` is a single direct pilot, not a resumable
Harbor runner. Its `--work` argument trusts the caller to provide isolation and
it does not run the SWE-bench verifier. It must not be used as the benchmark
launcher. `swebench.py drive` and `tbench.py run` start OMR and therefore do
not satisfy the direct-provider requirement. The Claude runner's Docker shell
wrapper is specific to Claude Code; it does not confine Codex's own tools.

A safe direct Codex execution route is still needed: the model-generated tools
must run in the task environment without exposing the subscription credentials
to the task or agent. Mounting a readable Codex auth file into a task container
would not establish that boundary. The existing OMR bridge keeps credentials
on the host, but is explicitly excluded from this experiment. Do not replace
this missing route with a host workspace or an unverified credential mount.

The weekly Codex quota was reported exhausted, with reset on 26 December at
21:52 UTC. Recheck availability after reset before any provider call; the
existing `quota.py` makes a real model request and was not run in preparation.
A reset is not proof of capacity, authentication, or safe isolation.

## Evidence still needed before the full run

- A working direct Codex/Harbor integration with the credential boundary above,
  tested without a provider call first; a private run directory, the Harbor
  SWE-bench Verified dataset and Docker access are also required.
- Confirm with an actual permitted pilot that Codex loads the reader definition,
  the child uses Luna, and the rollout schema supports cost and delegation
  attribution. The existing parser uses configured `turn_context` models, not
  an observed upstream response model. Its session count is not a request count.
- Detect and report protocol deviations, including a missing reader and any
  attributable child source changes. The pilot currently rejects a missing
  reader, and its instruction not to edit does not enforce read-only behavior;
  shell commands and tests can have side effects.
- Implement resumable per-task/per-arm checkpointing that distinguishes a
  completed negative verifier judgment from infrastructure failure. Preserve
  incomplete runs privately rather than silently discarding their cost.
- Capture duration and per-model token totals. Price non-cached input, cached
  input and output using `tools/savings/codex-prices.json` as API-equivalent
  estimates, not subscription charges. Record reader session/delegation counts
  separately from requests, and label unavailable evidence as unknown.

The existing parser and task-selection unit tests can be run offline with:

```sh
python3 -B -m unittest -v test_savings_codex_delegation
```

These tests do not establish the live rollout format, credential isolation,
reader behavior, resume behavior or verifier integration.
