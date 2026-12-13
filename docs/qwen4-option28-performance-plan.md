# Option 28 performance plan for the 16 GiB M5

**Updated December 12, 2026.** The launcher now renews sleep protection
while serving on AC. Pi has adaptive budgets, combined summaries for
eligible split turns and a smaller replay after compaction. The serving
engine and memory settings are unchanged.
The latest [replay and native investigation](../dev/benchmarks/qwen4-option28-performance-20261212.md)
cover the 16K trial and pending live validation.

## Decisions from the December 11-12 trials

| Step | Decision | Evidence |
| --- | --- | --- |
| 1. Pi compaction | Keep the retry limit and checkpoint validation | All 20 short-history checks passed. Median time to the next answer fell 7.7%, below the 25% target. With 20K retained, the single pair took 46.13 s without the hook and 47.00 s with it. |
| 2. N-gram cache | Retain 160M | Both smaller allocations reached 81,905 resident tokens. The 144M finalist read 7.3% more spill data on repeated branches. |
| 3. Expert prefetch | Leave the serving build unchanged | Adaptive reads improved median list TPS by 1.1% but reduced median Python TPS by 16.3%. The experimental worktree remains separate. |
| 4. Routine reasoning | Enable only via `[routine]` | All 20 answers were correct. Median time fell 63.7% on extraction and 82.9% on formatting. Normal turns stay on low. |
| 5. Text-only | Keep the existing opt-in | With vision off in both runs, raising expert memory from 3,930M to 4,646M improved median Python TPS by 18.5% across three tasks. |
| 6. Persistent cache | Retain 8G | The 12G arm recovered more branch prefixes, but median post-restart latency fell only 2.4% against a 10% target. |

[Profile and commands](qwen4-option28.md) ·
[Detailed report](../dev/benchmarks/qwen4-option28-performance-20261211.md) ·
[Request data](../dev/benchmarks/qwen4-option28-performance-20261211.csv)

## Remaining validation

- [x] Verify the previous hook's operation in the live session. All eight
  checkpoints had `fromHook=true`. Each had a low-thinking continuation
  and none of the 11 summary requests reached the output cap.
- [x] Replay 30 historical cutoffs with the shorter prompt and 16K window
  separately. Keep the 20K window for the shorter prompt trial.
- [x] Compare combined summaries on 33 saved checkpoints. The SDK issued
  34 scripted requests against 46 for the previous implementation. A
  loopback test preserved the prompt prefix and all retained tool pairs.
- [ ] After a fresh Pi start or idle reload, check the new prompts against
  the original 20K control. Verify the objective, constraints, exact paths,
  errors and next action in at least ten paired checkpoints. Track resume
  latency, the first long turn and 30 ordinary turns. Test `[bounded]`
  separately on matched tool tasks, including an error and recovery.
- [ ] Validate the experimental per-block timers with the Metal expert-store
  tests, then compare `observe` and `off` under matched conditions. Check
  the cost of collecting telemetry before evaluating any change to eviction.
- [ ] Before claiming a sustained coding gain, run the multi-file tool
  trace through 73K, including topic changes and tool-error recovery.
- [ ] Before reconsidering the memory defaults, run five alternating
  cold and replay pairs at each planned length under matched conditions.
  Measure blocked read time before trying demand scheduling or eviction.

## Baseline and evidence

The launcher and documentation are in `~/splash/splash` at `b0d940dc`.
The server uses the separate `~/splash/qwen4-option27` worktree at
`2ce75847`. Edit and build engine candidates from that source line. Preserve
the Qwen4 hyper-connection fix described in the
[Option 28 operational notes](qwen4-option28.md#operational-notes).

| Item | Observed configuration or result |
| --- | --- |
| Host | Apple M5, 16 GiB unified memory, 8 GPU cores |
| Served model | `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF:IQ2_S`, launcher revision `44ffdcf7`, Q8_0 n-gram shard, BF16 vision projector |
| Draft | `incoai/Qwen4-35B-A3B-DFlash2`, launcher revision `c5a91526`, automatic verification |
| Runtime | Build ID beginning `src-33fe77001297`, INT8 KV, auto weights, BF16 activations, one request, 2,048-token prefill chunks |
| Memory | 10.5 GiB cap, 3,930 MiB expert allocation, 4,026 of 10,240 expert slots, 160 MiB PLE row cache |
| Context | 73,713 resident tokens, up to 125,137 total with spill, 8 GiB persistent cache |
| Pi | `splash-local/qwen4-35b-a3b-gsq-iq2-s-splash`, low thinking, 114,688 context, 8,192 output, 40,960 reserve, 20,000 recent tokens |
| Native lifetime rates near request 835 | 572.1 prompt tokens/s (PP), 39.9 decode TPS, 74.1% draft acceptance, 96.0% prompt-token reuse |
| Resource conditions | Warning memory pressure, fair thermals at sampling, about 2.3 GiB swap in use, one resource timeout in the reviewed window |

The local source log is
`~/.local/state/llama-server/qwen4-35b-a3b-gsq-iq2-s-splash-20261210-115822.log`.
Freeze analysis at **request 835**, completed on December 11 at 18:47:25
Toronto time. There were 834 completed calls and one timeout. Native lifetime
rates came from the nearby `/status` snapshot. Per-call timing below comes from
the completed log records. Real traffic mixes prompt lengths, output lengths
and thermal states. The short-suite peak of 67.3 TPS is a separate workload.

| Observation | Evidence | Consequence |
| --- | --- | --- |
| Normal Pi traffic | 775 calls matched Pi input, output and cached tokens individually | Use these turns as the ordinary coding workload |
| Saved checkpoints | 22 entries, all `fromHook=false`, matching 31 summary calls including split turns | Verify hook selection and account for both parts of split turns |
| Probable failed summaries | 28 other calls without tools ended at exactly 8,192 tokens, with no corresponding checkpoint | Capture finish reasons in the reproduction before attributing every call to truncation |
| Cost of those 28 calls | 229,376 output tokens, 24.5% of generated tokens, about 98.4 minutes of processing | This is estimated exposure. Replacement summaries still cost time |
| Long waits | All 38 calls with time to first token (TTFT) above 30 s were in the 59 calls without tools or the 21 observed first turns after a checkpoint | Measure the entire interruption through the next useful response |
| Cache rebuild | Median post-checkpoint TTFT 50.11 s versus 1.17 s on the other 754 coding calls | A high overall cache hit rate can conceal expensive context rebuilds |

Reproduce the time estimate by summing each capped call's TTFT in seconds
plus its output count divided by its logged TPS. Exclude gaps between requests.
The last 288 request IDs in this window, 548 through 835, had no such capped
calls. Include both failure-heavy and healthy examples in the comparison.

## 1. Fix Pi compaction first

**Where to work.** The global extension
`~/.pi/agent/extensions/option21-compaction.ts` now accepts Options 21,
27 and 28. Confirm the Option 28 model ID and API in `~/.pi/agent/models.json`
and the per-model settings in `~/.pi/agent/settings.json`. Keep the existing
provider and API guards. No project-local Pi configuration is needed.

1. **Reproduce before changing the hook.** Use a disposable copy of a local
   session or a sanitized equivalent. Test a normal checkpoint, a turn split
   between history and recent actions, and the repeated-cap pattern from
   requests 224 through 256. Keep the real session untouched. Log request
   length, output, reasoning tokens, finish reason, checkpoint ID, and
   whether the hook supplied the checkpoint.
2. **Extend the existing handler.** Match the exact Option 28 ID and share the
   Qwen4-specific policy with Option 27. Keep Option 21 behavior intact.
   Apply thinking off, `reasoning_effort=none`, and
   `chat_template_kwargs.enable_thinking=false` only inside the summary
   stream. Verify the effective server log. Leave ordinary turns at low.
3. **Constrain content before reducing the ceiling.** Reuse the concise
   checkpoint instructions. Retain the objective, binding constraints, exact
   paths, verified results, unresolved errors, and next action. Omit repeated
   tool transcripts. Target at most 1,200 words with a 4,096-token ceiling
   per summary call, respecting any smaller supplied limit. Check both
   history and turn-prefix calls. The ceiling alone can increase truncation.
4. **Bound retries.** Reject partial, empty, length-stopped, or aborted
   output. On length failure allow at most one shorter, explicitly revised
   attempt. Suppress automatic retries of the same failed input until the
   summarized range or instructions change. Key this by session and the
   content being summarized, excluding new turns outside that range. Keep
   the original history, surface the failure, and allow a deliberate manual
   retry. Never silently discard context or send an oversized next turn.
5. **Measure the next turn.** Keep the 20,000-token recent window fixed for
   the first comparison. Record tokens kept, summary size, rebuilt prompt
   tokens, checkpoint duration and next-turn TTFT. If rebuilding still
   dominates, test a 16,000-token recent window separately against the same
   recall checks.

**Acceptance.** Run the three cases above and inject a length stop, an abort
and a stream error. Verify no partial checkpoint is stored and no automatic
retry loop occurs. For a live trial, wait until Pi is idle, reload the
extension, then verify a new `fromHook=true` entry and a successful low-thinking
follow-up. On at least ten paired checkpoint scenarios, require all essential
facts to survive and target a 25% reduction in median time from trigger to
first useful next-turn content. Count failures and all retry time.

**Rollback.** Restore the prior extension version and any changed per-model
settings, reload only while idle, and verify the original model and thinking
level. Keep the original sessions and completed checkpoints.

## 2. Test the KV allocation boundary

Pi's nominal compaction threshold is 114,688 minus 40,960, or **73,728**
tokens. That is already 15 tokens above the resident limit. The engine also
projects up to 4,096 output tokens when placing a request. A request can
therefore spill before the prompt alone reaches the resident limit. In the
sample, 148 requests used spill placement. Compare actual spill bytes and
latency for each trial.

The [launcher](../startllamacpp.sh) exposes `SPLASH_QWEN4_GSQ_PLE_MEMORY`.
The measured PLE hit rates were 93.8% on prefill and 86.3% on decode.
PLE staging time was small relative to the measured wall times. A smaller
cache may increase row reads, so measure the cost as well as the extra KV.

| Arm | PLE | Experts | Vision | Question |
| --- | ---: | ---: | --- | --- |
| A | 160M | 3930M | On | Can we reproduce the 73,713-token baseline? |
| B | 152M | 3930M | On | Does freeing 8 MiB buy another KV allocation? |
| C | 144M | 3930M | On | Does 16 MiB suffice if 8 MiB does not? |

The observed allocation is 256 pages per extent, 32 tokens per page and
353,280 bytes per page. One extent holds 8,192 tokens and consumes 86.25 MiB
before index costs. Startup confirmed **81,905 resident tokens** at both
152M and 144M, with the same 4,026 expert slots. The spill-supported
limits were 136,657 and 148,145 tokens respectively.
Use the serving worktree's `runtime/engine/MemoryPlan.cpp`,
`StreamedMemoryPlan.cpp` and `EngineMemory.cpp` to explain discrepancies.

1. Check all three startup plans. Record the actual PLE bytes, slots, hot KV
   cache, spill buffers and total supported context. Keep 10.5G, auto context,
   8G disk, INT8 KV, the draft and the expert budget unchanged.
2. For candidates that gain an extent, compare identical text turns around
   69K, 73K, 76K and 80K filled tokens. Include a vision turn and a forced
   spill case at 90K. Verify answered content from both ends of the prompt.
3. Compare PLE read rows, staging time, actual spill reads, PP, TPS and TTFT.
   A larger advertised context alone is insufficient. If both candidates
   work equally well, keep the larger PLE cache.

**Acceptance.** Require the extra extent, unchanged expert slots, adequate
total context for the Pi window, and either 10% lower long-turn median TTFT
or 20% fewer active spill read bytes without slower long turns. Apply the
common regression checks below. If neither works, keep 160M. A later,
separate experiment can reduce the expert allocation slightly if profiling
justifies the trade. Do not raise the Metal cap to force a result.

## 3. Improve raw decode speed in ExpertStore

Use the serving worktree's `runtime/model/ExpertStore.cpp`,
`runtime/model/ExpertStoreStats.hpp` and `runtime/engine/Status.cpp`.
The measured decode hit rate was 75.3%, versus 24.7% on prefill. During decode
11,347,147 of 28,681,042 fully read-ahead experts were used. This is **39.6%
usefulness**. Those reads covered **24.8% of 45,725,093 routed misses**.
Track both ratios. Issuing very few reads can inflate usefulness while making
the GPU wait longer. The 69.9 TB reported by the expert source counter includes
logical reads, which cannot establish physical SSD traffic.

| Candidate | Change to evaluate independently | Evidence to collect |
| --- | --- | --- |
| E0 | Unchanged engine with equivalent counters | Cost of instrumentation and run-to-run variation |
| E1 | Adaptive depth for next-layer decode predictions | Usefulness, miss coverage, source bytes per output token, TPS |
| E2 | Improve demand-read scheduling only if demand waits are measurable | Demand wait, host work and resume distributions |
| E3 | Trial a reuse-aware eviction choice within each compatible pool | Resident hit rate, evictions, load bytes, post-topic-change recovery |

1. Add low-overhead aggregate counters by streamed layer and prediction
   rank. Separate required pending loads from speculative next-layer reads,
   whole reads from partial reads, and prefill from decode. Keep prompt
   content out of telemetry. Verify totals against the existing counters.
2. In `Impl::load`, apply E1 only after `predictedExperts` has ranked the
   next block and resident entries have been filtered out. Preserve required
   pending rounds, the zero-miss path and the existing prefill policy.
   Preserve GPU release ordering in `startAhead` and accounting in
   `retireAhead`.
3. Start at the current depth. Estimate the recent usefulness of each rank
   per layer. After a minimum observation window, reduce the least useful
   tail by one step. Periodically probe a deeper rank so a layer can recover
   when the workload changes. Restore the prior depth if demand waits or
   miss coverage worsen. Tune on one trace and validate on a separate trace.
4. For E2, measure the existing `readers->halt` behavior before changing it.
   Determine whether in-flight pieces actually delay demand reads. For E3,
   preserve pinned layers, live slots, slab compatibility and all
   synchronization guarantees. Check alternating topics and cold starts.
5. Keep a selectable baseline path for each trial. Compare each candidate
   independently against E0 before combining winners. The previous top-four
   experiment was reverted in `3584f23c`. The
   [earlier warm conversation results](../dev/benchmarks/qwen4-option27-perf-20261204.md)
   also show why a short decode microbenchmark cannot select the winner.

**Acceptance.** Target at least 5% higher median warm decode TPS on matched
coding requests, including the long conversation. Require no Metal faults,
incorrect expert data or new stalls. Treat 80-85% expert hits as exploratory.
Prefer the faster correct candidate even if its hit rate is lower. Roll back
by selecting the unchanged engine build and its matching Metal library.

## 4. Test selective reasoning for routine work

Pi reported 338,578 reasoning tokens out of 538,772 generated tokens on the
775 regular calls. This 62.8% share does not tell us which reasoning was
necessary. Keep low thinking as the normal setting.

- Compare low with thinking off only on explicitly identified routine tasks,
  such as a known file lookup or a deterministic formatting edit. Use the
  same files, tool list, prompt, and expected result. Record the actual
  effort and thinking state received by Splash.
- Include debugging, multi-file edits and recovery from tool errors as
  controls that stay on low. Do not silently switch an ambiguous task.
- Measure time to the correct result, reasoning tokens, tool calls, retries
  and final diff quality. Count reruns after failed tool calls in the total.

**Acceptance.** Require equal correctness on the paired tasks and at least
10% less median end-to-end time on routine tasks. Otherwise retain low
everywhere except the independently validated compaction path.

## 5. Benchmark an optional text-only profile

The vision projector occupies about 860 MiB. Test identical text inputs
with `SPLASH_QWEN4_GSQ_VISION=0`. Use 3,930M first to isolate the effect of
removing the projector, then 4,646M to test a larger expert pool. Keep the
selected PLE setting fixed. The historical 160M text profile reported 4,649
expert slots and 90,097 resident tokens. Recheck both on the chosen build.

**Acceptance.** Offer text-only as an explicit profile if it improves warm
TPS by at least 5% or materially reduces long-context spill latency. Verify
the reported input modalities, text-only image rejection outside timed runs,
and successful image processing after restoring vision. Keep the current
vision default and avoid advertising image support to a text-only client.

## 6. Test persistent cache capacity

The reviewed window contained 112 cache-full warnings. These indicate
missed opportunities to persist restore points. They do not establish that
more disk space will speed up generation or prevent active KV spill.

1. Compare `SPLASH_QWEN4_GSQ_MAX_CACHE_DISK=8G` with `12G` using separate
   clean test directories. Explicitly set `SPLASH_QWEN4_GSQ_EXPERT_MEMORY=3930M`
   on both vision arms. The launcher otherwise switches to automatic expert
   sizing when the disk limit changes. Check the resulting plans.
2. Replay a fixed sequence of conversations until the smaller cache reaches
   its limit. Request identical early and recent prefixes before and after a
   clean test-server restart. Reuse the same arm's directory and salt across
   the restart. Distinguish disk restoration from in-memory prefix reuse.
3. Record restore points, restored tokens, refusal counts, actual bytes used,
   bytes written, free volume space, TTFT and restart duration. Keep the
   server's free-space reserve intact. Never clear the live cache or other
   profiles to make room.

**Acceptance.** Prefer 12G only if more useful prefixes survive and median
post-restart TTFT improves by at least 10% without a material increase in
write pressure. Otherwise retain 8G. Restore the original cache path and
explicit expert setting on rollback.

## Procedure for repeating the trials

### Prepare one isolated trial

- [ ] Record both Git revisions, local diffs, executable and Metal library
  hashes, build ID, resolved model and draft revisions, launcher hash, client
  version and effective settings. Keep a separate known-good build for rollback.
- [ ] Wait for the active Pi task and inference server to be idle before any
  planned service switch. Run only one model workload on this machine at a
  time. A different port does not isolate memory or thermal load.
- [ ] Use fresh test logs and cache directories. Keep the original profile,
  its cache and any unrelated checkout changes intact. Confirm the test
  wrapper resolves the intended build before sending prompts.
- [ ] For native changes, build in a separate candidate worktree. Finish the
  build and verify artifacts before tests. Use the targets in
  `dev/native.mk` for `engine-memory-plan`, `memory-governor`, `engine-cache`,
  `expert-chunk-layout`, `verify-budget`, `expert-store` and `qwen4-kernels`.
  Include the spill tests, bitwise Qwen4 checks and real-model oracle for
  engine changes. Run the applicable source, CPU and Metal checks before
  promotion. Investigate any failures against the unchanged control.
- [ ] If a launcher default changes, test both copies with `bash -n` and
  `--list`. Extend `dev/benchmarks/test_bonsai_launcher.py` with Option 28
  cases for vision, text-only, explicit overrides and disk quota changes.
  Point `OPTION14_LAUNCHER` at each copy. Confirm effective server arguments
  and `/status` against the expected plan.

Example for a **future, isolated** baseline launch from the launcher checkout.
Choose an unused port and set `TRIAL_DIR` to a fresh absolute directory and
`TRIAL_SPLASH` to the corresponding worktree's executable `splash` wrapper.
Use a new directory for each arm except the intentional same-arm restore test.
Change only the variable specified for that arm.

```bash
env LLAMA_HOST=127.0.0.1 LLAMA_PORT=1236 \
  LLAMA_LOG_DIR="${TRIAL_DIR:?}/logs" \
  SPLASH_TELEMETRY_PATH="${TRIAL_DIR:?}/events.jsonl" \
  SPLASH_QWEN4_BIN="${TRIAL_SPLASH:?}" \
  SPLASH_QWEN4_GSQ_CACHE_DIR="${TRIAL_DIR:?}/cache" \
  SPLASH_QWEN4_GSQ_MAX_MEMORY=10.5G SPLASH_QWEN4_GSQ_MAX_CONTEXT=auto \
  SPLASH_QWEN4_GSQ_VISION=1 SPLASH_QWEN4_GSQ_MAX_CACHE_DISK=8G \
  SPLASH_QWEN4_GSQ_EXPERT_MEMORY=3930M SPLASH_QWEN4_GSQ_PLE_MEMORY=160M \
  bash ./startllamacpp.sh --direct 28
```

### Smoke test before each dependent matrix

1. Check readiness and match the listener PID, model ID, build ID, KV format,
   memory plan, modalities and initial counters using `/status` and
   `/v1/models`. Check for transport restarts or stale counters.
2. Send a short streamed request with a known answer and a fresh nonempty
   `cache_salt`. Verify the answer, finish reason, stream completion and
   token counts. Replay the identical prefix with the same salt and a short
   suffix. Verify nonzero prefix reuse and the new answer.
3. Exercise a valid tool call and verify its arguments. For vision arms,
   include a known image question. For disk recovery, confirm a small
   restart-and-replay case before filling the quota. For Pi, verify an actual
   checkpoint and continuation. Keep negative cases outside timed runs.
4. Stop the affected matrix on a smoke failure. Save the failing request
   metadata and diagnostic, resolve the cause, and repeat the focused check.

### Matched workload and reporting

Use the real streaming HTTP path and the
[telemetry definitions](../dev/benchmarks/telemetry.md). Reuse the serving
client and status utilities in `dev/benchmarks/serving/`. Measure actual
rendered tokens including tools and templates. Keep prompts, sampling,
reasoning, output budgets, concurrency, power and display state matched
unless they are the variable under test.

| Workload | Procedure | Main decision |
| --- | --- | --- |
| Short and medium | 6K, 26K and 60K filled prompts, cold then same-prefix replay, 256-token generation budget | PP, TPS and cold/cached TTFT |
| KV boundary | 69K, 73K, 76K, 80K and 90K, cold and replay | Resident versus spill behavior and answer recall |
| Coding | Fixed multi-turn tool trace growing from about 4K to 73K, plus a topic switch | Warm TPS, tool validity and tail latency |
| Pi | Paired capped and healthy histories including split turns | Successful checkpoint, preserved facts, time to resume |
| Persistence | Identical prefix set before and after restart | Restored tokens and recovery latency |

Screen candidates with three paired trials on the relevant workloads. For
finalists use at least five paired trials per applicable context, alternating
which arm runs first. Match thermal state, document pressure and swap deltas,
and repeat inconclusive comparisons. Give each cold trial a fresh salt. Keep
the same salt for its replay. Record measured cache reuse. Never label a
partial hit as a cold prompt. Persist failures, cancellations and timeouts.

Save local results under `build/validation/option28-<date>-<trial>/` with
the manifest, per-request timings, before/after status, server logs, checks
and a short decision report. Exclude private session content from shared
artifacts. Report medians and spread. Use p95 only for sufficiently populated
request groups and show individual results for small samples.

The 60K cold request and its replay illustrate the reporting format.
Each response was seven tokens long. The two launches had different thermal
states, so these single pairs cannot select the faster configuration.

| Arm | Cold / replay prompt | New tokens | PP | TPS | TTFT (s) | Spill read MiB | Thermal / pressure | Correct / attempted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A3, 160M | 60,006 / 60,040 | 60,006 / 40 | 754.57 / 119.73 | 39.77 / 104.33 | 79.778 / 0.381 | 0 / 0 | Fair / warning | 2 / 2 |
| C2, 144M | 60,006 / 60,040 | 60,006 / 40 | 898.92 / 141.78 | 44.21 / 102.70 | 67.014 / 0.313 | 0 / 0 | Nominal / warning | 2 / 2 |

See the [context table](../dev/benchmarks/qwen4-option28-performance-20261211.md#reading-the-timings)
for the other lengths, including partially cached extensions.

Calculate PP from newly processed tokens and native prefill wall time. Use
native decode wall time for TPS. Record client time to first generated token
and first useful content separately. Include output length, draft acceptance,
expert hit and prefetch ratios, memory, and cache counters as per-trial deltas.
Do not add overlapping GPU, host and I/O timings.

### Promotion and rollback

- [ ] Reject any incorrect answer, incomplete checkpoint, invalid tool call,
  new resource failure, crash, or loss of required context. Investigate noisy
  comparisons before treating them as wins. Reject a repeatable regression
  above 3% in the other primary throughput metric or above 5% in comparable
  median TTFT. Compare each intentional capability trade separately.
- [ ] Recheck the combined candidate against the original control on the
  coding trace, a real compaction and a restart. The earlier suggestions of
  650-750 PP and 45-50 sustained TPS are stretch goals for a comparable mix.
  Decide using the matched comparisons.
- [ ] Apply each accepted change separately. Preserve explicit overrides
  and unrelated options. Update the [profile notes](qwen4-option28.md)
  and compare with the verified 3,930M vision baseline.
- [ ] After an idle service switch, confirm the deployed build, profile,
  normal low thinking, cache round trip and the first complete compaction
  cycle. Monitor the next 30 ordinary turns and the first long-context turn.
  If a check fails, restore the affected prior component, relaunch only when
  needed, and verify the same checks against the known-good profile.
