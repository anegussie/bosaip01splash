# Option 28 on the 16 GiB M5

**11-12 December 2026** · [Profile](../../docs/qwen4-option28.md) · [Test plan](../../docs/qwen4-option28-performance-plan.md) · [Per-request results](qwen4-option28-performance-20261211.csv)

**Keep the serving defaults.** The tests support vision, the 160 MiB
n-gram cache, 3,930 MiB of experts and 8 GiB of persistent storage for
general use. The changes installed on this Mac are the Pi compaction
guard and the optional `[routine]` prefix.

| Decision | Result that informed it |
| --- | --- |
| Use `[routine]` for straightforward text transformations | Median time fell 63.7% on JSON extraction and 82.9% on formatting. All 20 replies were correct. |
| Keep compaction retries bounded | The short histories improved 7.7%. The single pair at the usual retention setting took 46.13 s without the hook and 47.00 s with it. |
| Keep text-only mode optional | Within text-only mode, 4,646M versus 3,930M of expert memory improved median Python decode speed by 18.5%. |
| Keep the 160M n-gram cache | On repeated branches the 144M cache increased spill reads by 7.3% despite adding 8,192 resident tokens. |
| Keep adaptive prefetch experimental | Median Python decode speed fell 16.3% against the instrumented control. |
| Keep the 8G disk quota | At 12G, nine more probes recovered the branch prefix across five restarts. Median latency fell only 2.4%. |

## Changes on this Mac

- Global Pi now recognizes Option 28 for compaction. The hook checks both parts of a split summary before Pi can store a checkpoint. It disables thinking for summaries, caps each call at the smaller of 4,096 and the supplied limit, and allows one shorter retry per checkpoint after a length stop. A second length stop keeps the history and suppresses automatic attempts on the same input. A changed summary range or instructions, or a manual `/compact`, can retry. Only the latest failed input digest stays in the extension's memory. Reloading clears it.
- Use `[routine] ` at the start of a simple text prompt to disable thinking for its first request. The opt-in only applies to Option 28 on `splash-local` at low thinking. Image prompts, other levels, follow-up tool results and normal turns keep their existing behavior. The marker remains in the prompt.
- Both extensions are in `~/.pi/agent/extensions/`. Use a fresh Pi process or `/reload` while idle. No changes to Pi's 114,688-token window, 40,960-token reserve, 20,000-token recent window or normal low thinking. The running interactive Pi session was left alone.

### Pi checks

The real Pi SDK sent requests to the isolated HTTP server. In ten alternating pairs with a synthetic short history and 120 tokens retained, all 20 checkpoints contained the marker and path. Each follow-up recovered the marker on low. Timing starts at compaction and ends at first text from the next answer.

| Measure | Original median | Hook median | Change |
| --- | ---: | ---: | ---: |
| Summary time | 6.519 s | 5.621 s | −13.8% |
| Time to first follow-up text | 9.037 s | 8.342 s | −7.7% |
| Summary output tokens | 252 | 197.5 | −21.6% |
| Summary reasoning tokens | 36 | 0 | −100% |

Follow-up times ranged from 7.250 to 12.036 s and 6.427 to 11.218 s respectively. The hook missed the 25% time target. Its reason for installation is to bound repeated failed summaries. These samples cannot establish how much time it saves on long live sessions. An independent SDK session recorded `fromHook=true`, zero reasoning in the checkpoint and eight reasoning tokens on the successful low follow-up.

The tests include capped, incomplete, aborted and failed streams, retry suppression, manual retry, split turns and model guards. Replaying 22 saved histories through a mock provider exercised 31 calls including nine split turns. This checks boundaries only. No live user session was compacted.

Five paired JSON extractions returned the correct key in all ten requests. Median completion fell from 1.545 to 0.561 s (−63.7%). Median reasoning fell from 46 tokens to zero. This is a narrow task with an explicit answer, so the result supports an opt-in only.

On five additional pairs of one-line Python formatting tasks, all ten outputs matched exactly. Median latency went from 1.520 to 0.260 s and median reasoning from 32 tokens to zero. These were direct responses with no tool retries.

A separate synthetic SDK pair used both installed extensions together and the production 20,000-token retention setting. Pi estimated 36,880 tokens before compaction. The control and hook sent 12,326 and 12,383 tokens for the summary, generated 239 and 267 tokens (33 and 0 reasoning), then sent 15,977 and 16,039 uncached tokens on low. Both preserved the facts and returned the marker. Summary time was 23.076 vs 23.866 s and time to follow-up text was 46.130 vs 47.000 s. One pair shows no speed benefit here. Keeping less history was not tested.

## Memory allocation and long-context results

Measurements use the 16 GiB M5, eight GPU cores, a 10.5 GiB cap, INT8 KV, auto weights, auto context, one active request, 2,048-token prefill chunks and auto draft verification. The target was `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF:IQ2_S` at `44ffdcf7`, Q8_0 n-gram table and `incoai/Qwen4-35B-A3B-DFlash2` at `c5a91526`. Vision used the BF16 projector. The launcher's `--direct 28` path served the model on isolated loopback port 1236. The production port and cache were excluded.

| Test | Vision | PLE MiB / rows | Expert MiB requested / slots | Resident limit | Spill-supported limit | Spill staging MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A, A2, A3 | Yes | 160 / 899,570 | 3,930 / 4,026 | 73,713 | 125,137 | 130 |
| B | Yes | 152 / 842,890 | 3,930 / 4,026 | 81,905 | 136,657 | 146.25 |
| C, C2 | Yes | 144 / 786,210 | 3,930 / 4,026 | 81,905 | 148,145 | 162.5 |
| T0 | No | 160 / 899,570 | 3,930 / 4,026 | 155,633 | 848,145 | 763.75 |
| T1 | No | 160 / 899,570 | 4,646 / 4,649 | 90,097 | 332,497 | 341.25 |

These five profiles had 8 GiB persistent storage, 487.5 MiB of hot spill cache and 10 MiB of index runway. Expert budgets round down to whole slots. Resident and spill-supported limits are alternatives. Actual placement depends on pending output, resource pressure and history. With 32 tokens per page, 256 pages per extent and 353,280 bytes per page, the extra extent gives 8,192 tokens. The smaller PLE caches both reached it.

### Same growing conversation, one run per profile

All 16 responses per run gave the expected boundary codes in both orders. At each step the model read the codes in the latest appended text. This checks local recall only. The first turn was cold, subsequent turns extended the saved history. The A conversation followed an earlier harness check that had already warmed the n-gram table. Read counts across these three runs are therefore descriptive only.

| Run | Aggregate PP | PP at 69K and above | Long extension TTFT, median | Long replay TTFT, median | Spill reads MiB | PLE prefill reads / staging ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 635.64 | 520.64 | 7.612 s | 0.508 s | 7,015 | 96 / 22.0 |
| B | 613.36 | 587.75 | 6.453 s | 0.500 s | 4,277 | 10,863 / 101.1 |
| C | 623.39 | 595.60 | 6.400 s | 0.474 s | 1,751 | 10,863 / 88.8 |

A, B and C reported fair thermal state and warning pressure. The first spill reads appeared near 73K, 76K and 90K respectively. B's overall PP was 3.5% below A in this screen. C cut reads by 75% here but the result did not hold up when the same prefix was used for multiple branches.

### Five branches from one 69K checkpoint

On fresh launches we reversed the C and A order, filled 60K cold, extended to 69K, then made five different branches each with a 73K turn and a 76K turn. All ten 73K extensions reported 69,024 cached tokens. All ten 76K extensions reported 73,024. Each turn also got a replay. The last branch continued to 80K and 90K. The 20 requests per arm at 73K and 76K determine the comparison below.

| Run | Extension TTFT median (range) | Replay TTFT median (range) | PP | Total spill reads MiB | PLE prefill reads / ms | PLE decode reads / ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A3, 160M | 4.222 (3.653-4.872) s | 0.379 (0.344-0.639) s | 763.01 | 7,504 | 336 / 15.9 | 32 / 0.6 |
| C2, 144M | 4.428 (3.846-5.030) s | 0.392 (0.330-0.583) s | 729.36 | 8,051 | 344 / 19.4 | 48 / 1.9 |

**Retain 160M.** In the branch comparison C2 read 7.3% more spill data and had 4.9% higher median extension TTFT. It missed both the 20% spill reduction and 10% latency improvement thresholds. Median list / Python TPS was 104.81 / 52.04 on A3 and 107.73 / 56.82 on C2. A3 logged 14 nominal and 6 fair branch requests while C2 logged 20 fair. This is insufficient to establish a causal slowdown or to replace the default. A3's earlier 69K seed also had a client timing outlier of 65.038 s against 15.0 s reported by the server. It remains in the table and is outside the branch comparison.

## Expert reads and text-only mode

E0 observes predictions. E1 lets each layer trim the least useful trailing ranks after 32 samples, keeps at least four candidates when available and restores a missed rank. Both use the same experimental binary and the 3,930 MiB vision allocation. The change only targets speculative decode reads. In the separate worktree, `SPLASH_EXPERT_PREFETCH` selects `observe`, `adaptive` or the unchanged default `off`.

Each row below covers nine warm lists of 24 exact filenames, then three independent low-thinking Python list-comprehension tasks. The lists generated 1,440 tokens with about 99% draft acceptance. They overstate ordinary coding speed. Python requests generated 236 tokens per row including reasoning. Checks covered syntax, function shape, constants, filtering and inspection of the returned code. The test did not execute generated code.

| Arm | Warm list TPS, median (range) | Aggregate TPS | Median TTFT | Python TPS, median (range) | Aggregate TPS | Median TTFT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| E0 | 94.42 (77.13-97.44) | 90.11 | 720 ms | 50.23 (39.65-53.58) | 47.24 | 760 ms |
| E1 | 95.49 (84.04-99.77) | 93.76 | 713 ms | 42.06 (39.20-53.97) | 44.39 | 731 ms |
| T0, text 3,930M | 92.32 (87.22-103.91) | 93.18 | 720 ms | 50.82 (40.89-54.13) | 48.12 | 690 ms |
| T1, text 4,646M | 106.09 (82.30-116.94) | 103.54 | 593 ms | 60.21 (47.13-62.80) | 56.06 | 611 ms |

**Keep the original engine.** E1 gained 1.1% on median list TPS and lost 16.3% on median Python TPS. Aggregate changes were +4.1% and −6.0%. On lists, expert hits moved from 84.02% to 84.23%, logical source MiB per token from 35.64 to 35.09, prefetch usefulness from 29.41% to 28.85%, and coverage of routed misses from 22.29% to 21.60%. E1 skipped 582 candidates, 29 of which were needed. Demand-wait observations rose from 5,251 to 5,450. These counts do not measure stall duration or physical SSD traffic. The 5% median threshold failed before a longer engine trial was warranted. Demand scheduling and eviction remain unmodified. The existing path already halts outstanding reads and uses adaptive replacement. Measure blocked time before changing either.

**Keep text-only optional.** T1 improved median warm TPS by 14.9% and Python TPS by 18.5% over T0. Both ran at fair thermal state with memory pressure reported as warning. Use `SPLASH_QWEN4_GSQ_VISION=0 ~/startllamacpp.sh --direct 28` with a text-only client. The server rejected the image check with HTTP 400. A later vision launch correctly identified the red image. Omitting the override restores the projector. No client modality declaration was changed.

## Persistent cache after restart

**Keep 8 GiB by default.** The larger cache helped the most recent conversations survive. Pooled median TTFT improved by 2.4% across 40 probes per arm, short of the 10% threshold. With room for another 4 GiB and many sessions to revisit, use both settings when launching with vision.

```bash
SPLASH_QWEN4_GSQ_MAX_CACHE_DISK=12G SPLASH_QWEN4_GSQ_EXPERT_MEMORY=3930M ~/startllamacpp.sh --direct 28
```

Set both variables together. Changing just disk capacity otherwise enables automatic expert sizing. Remove both overrides to restore the 8 GiB profile. No change to the production cache path is required.

The two arms used independent copies of the same cleanly stopped test cache. Each adopted 303 states and 4,569 KV blocks, used the same model, 3,930 MiB of experts and 160 MiB of PLE, and added 56 branches to the 296 already present. Before the first restart both arms returned 44,352 cached tokens across eight prompts. Their median TTFT was 451 ms and 516 ms respectively.

| Measurement | 8 GiB | 12 GiB |
| --- | ---: | ---: |
| Used before restart, MiB | 8,191.8 | 9,017.1 |
| Written in fill process, MiB | 1,532.3 | 1,462.2 |
| Quota counters for states / KV copies | 30 / 881 | 0 / 0 |
| States / KV blocks taken back at first restart | 328 / 4,637 | 364 / 5,388 |
| Written by five recovery processes, MiB | 158 | 0 |
| Branch hits above 5,300 cached tokens | 31 / 40 | 40 / 40 |
| Total cached tokens across recovery probes | 212,800 | 221,760 |
| Median post-restart TTFT, ms | 480.5 | 469 |
| Median loading to ready, log seconds | 5 | 5 |

We alternated launch order on five restart pairs. Each round revisited three early prompts, a midpoint and four distinct late prompts. The late groups stepped backward from indices 348-351 to 332-335. Each arm retained its own cache across rounds. The rounds share a single initial fill per arm. Every returned key was correct. The first round accounts for most of the difference.

| Restart | 8G cached | 12G cached | 8G median TTFT, ms | 12G median TTFT, ms | 8G / 12G loading to ready, s |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 37,440 | 44,352 | 848.5 | 470 | 5 / 5 |
| 2 | 43,456 | 44,352 | 481.5 | 468.5 | 5 / 8 |
| 3 | 43,200 | 44,352 | 517.5 | 474.5 | 4 / 5 |
| 4 | 44,352 | 44,352 | 466 | 478.5 | 5 / 8 |
| 5 | 44,352 | 44,352 | 468.5 | 472 | 5 / 5 |

A preliminary attempt with 104-110 token requests had no useful restoration, so the measured set used an explicit 5K history and distinct follow-ups. The machine slept during the 8G fill. One 121 s fill outlier is preserved, and one completed server response exceeded the client's deadline. Replaying index 326 returned the correct key. Only post-restart probes enter the recovery median. They ran at nominal thermal state. Free volume space was 31.0 and 29.5 GiB at the end of the two fills. The temporary KV directories were removed after testing.

## Verification and rollback

- The unchanged serving worktree is `~/splash/qwen4-option27` at `2ce75847`, build `src-33fe77001297d44d773bb9529db6c39cbe82c46b664c4260c111efd6e10212e6`. The experimental worktree at `~/splash/qwen4-option28-perf` is based on the same commit with local changes. Its tested build is `src-2a1597bca447732436eb507616fc4498036f382964c1074bba798fab06418702`. The serving binary and Metal library were left unchanged.
- The native checks covered source rules, status, depth, 528 engine tests, memory planning and governor, engine cache, verify budget, Qwen4 normal and bitwise kernels, and Metal-validated ExpertStore tests with prediction off, observation and adaptation. The real-model oracle passed with 3,400 MiB of experts and the four-lane minimum. The oracle rejected one lane and 3,930 MiB lacked room for its spill check. Serving comparisons used the actual single-request profile.
- Four Option 28 launcher tests passed against both copies. They check vision, text-only, smaller PLE settings, a custom disk directory and an explicit expert budget. The server smoke checks covered a known answer, cache round trip, forced tool name and argument, ordinary low thinking and a red image where supported.
- Pi passed 13 tests and strict TypeScript checking. For a local rollback, restore `~/.pi/agent/backups/option28-20261211/option21-compaction.ts` over `~/.pi/agent/extensions/option21-compaction.ts`, move `option28-routine.ts` outside the extension directory and reload while idle. Keep saved checkpoints and sessions. To undo only the routine behavior, omit the prefix.
- Local logs, status snapshots, timing JSONL, validation fixtures and build logs are in `build/validation/option28-20261211/`. Large test cache files were disposable. No production cache was cleared. Initial fixture issues included an unavailable image client dependency and a history that did not guarantee reuse. The corrected checks used a generated red PNG and explicit prior turns. An earlier T1 attempt timed out at 69K during a period of system sleep. One request was cancelled. Its partial trace is excluded and the full rerun completed under a process-scoped idle-sleep assertion.
- The shared machine reported warning memory pressure. Recorded starting swap ranged from about 3,254 to 3,550 MiB across the non-disk arms that captured it. A3 grew from 3,550 to 3,934 MiB including the additional SDK checks. Only A3 has a matching end sample. Thermal state and power interruptions limit small speed comparisons.

The full alternating five-run cold matrix at every length, a sustained multi-file coding and tool-recovery trace through 73K, and observation of 30 ordinary turns in the user's interactive session remain unverified. The screens above support retaining the original serving settings. The first live long checkpoint after Pi reload still needs observation for a complete summary, preserved task details, low-thinking follow-up and absence of repeated capped calls.

## Using the request data

The [CSV](qwen4-option28-performance-20261211.csv) has 785 unique
`arm` and `label` pairs. It includes cache preparation and replays.
Select a workload before computing a median. Pi SDK scenarios are
reported separately above.

| CSV arms | Rows | Workload |
| --- | ---: | --- |
| A, A2, A3, B, C, C2 | 162 | Vision baseline, restarts and n-gram cache trials |
| E0, E1 | 30 | Observed and adaptive expert prefetch |
| T0, T1 | 46 | Text-only expert allocations and the complete T1 growth trace |
| D8, D8sm, D8seed, Limit8 and Limit12 families | 547 | Disk preparation, checks and recovery probes |

- To reproduce the text-only Python result, filter `label` to `held-`
  prefixes and compare the median `tps` of T0 and T1. The `coding-`
  labels are repetitive filename lists.
- To reproduce the repeated-branch comparison, select A3 and C2 labels
  beginning with `fork-` at 73,000 and 76,000. Sum `spillMB` in MiB across
  extensions and replays. Compare median `ttft` separately for each.
- For recovery, use only arms starting with `Limit8R` or `Limit12R`.
  Each has 40 probes. Count `cached > 5300` for branch hits and take
  the median of `ttft` over all 40 requests, including misses.

## Reading the timings

PP means new input tokens divided by native prefill time. TPS uses native decode tokens and wall time. Aggregate rates divide totals. TTFT is streaming client time to the first generated token. The CSV also keeps the first content time where available. The harness used temperature zero and a maximum of 256 generated tokens for boundary checks. Seven-token answers measure recall and response latency. Their TPS cannot predict sustained coding speed.

The context table shows the first request and then the same-history follow-up, separated by a slash. Growth starts cold only at 6K. Higher growth rows and 69K seeds extend existing history. A 60K seed and rows labeled fresh start cold. Restore rows use a cache persisted by a previous process. Branch rows report medians, computed separately for each column. The CSV lists individual requests, including output size, native phase counters, speculative acceptance counts, memory pressure and thermal state. Each boundary check required both the original and reversed order. The A, B and C growth traces used identical inputs. T1 used a new salt and a different deterministic trial after cancellation. Treat its nominal-temperature trace separately from the fair-temperature runs.

| Run | Input k | Pairs | Prompt | Cached | New | PP | TPS | TTFT (s) | Spill MiB |
| --- | ---: | ---: | --- | --- | --- | --- | --- | --- | --- |
| A growth | 6 | 1 | 6005 / 6039 | 0 / 5984 | 6005 / 55 | 882.0 / 129.3 | 70.2 / 131.7 | 6.829 / 0.429 | 0.0 / 0.0 |
| A growth | 26 | 1 | 25997 / 26031 | 6016 / 25984 | 19981 / 47 | 807.7 / 144.4 | 99.0 / 94.2 | 24.785 / 0.332 | 0.0 / 0.0 |
| A growth | 60 | 1 | 60001 / 60035 | 26016 / 59968 | 33985 / 67 | 662.4 / 123.8 | 53.5 / 87.5 | 51.412 / 0.572 | 0.0 / 0.0 |
| A growth | 69 | 1 | 69001 / 69035 | 60000 / 68992 | 9001 / 43 | 550.7 / 126.7 | 61.2 / 92.8 | 16.388 / 0.348 | 0.0 / 0.0 |
| A growth | 73 | 1 | 72998 / 73032 | 69024 / 72992 | 3974 / 40 | 527.9 / 111.1 | 48.3 / 84.7 | 7.612 / 0.380 | 680.8 / 659.0 |
| A growth | 76 | 1 | 75993 / 76027 | 73024 / 75968 | 2969 / 59 | 514.1 / 112.1 | 73.7 / 74.9 | 5.813 / 0.544 | 673.3 / 677.6 |
| A growth | 80 | 1 | 79992 / 80026 | 76032 / 79968 | 3960 / 58 | 529.6 / 115.8 | 80.7 / 59.7 | 7.511 / 0.516 | 1320.8 / 682.7 |
| A growth | 90 | 1 | 90001 / 90035 | 80032 / 89984 | 9969 / 51 | 538.4 / 104.4 | 54.0 / 92.4 | 18.568 / 0.508 | 1499.7 / 820.9 |
| A fresh | 6 | 1 | 6006 / 6040 | 0 / 5984 | 6006 / 56 | 688.7 / 120.1 | 34.0 / 83.2 | 8.742 / 0.470 | 0.0 / 0.0 |
| A2 restore | 6 | 1 | 6006 / 6040 | 5984 / 6016 | 22 / 24 | 51.6 / 85.7 | 35.3 / 114.6 | 0.453 / 0.293 | 0.0 / 0.0 |
| A3 seed | 60 | 1 | 60006 / 60040 | 0 / 60000 | 60006 / 40 | 754.6 / 119.7 | 39.8 / 104.3 | 79.778 / 0.381 | 0.0 / 0.0 |
| A3 seed | 69 | 1 | 68997 / 69031 | 60032 / 68992 | 8965 / 39 | 608.1 / 136.1 | 93.4 / 123.7 | 65.038 / 0.312 | 0.0 / 0.0 |
| A3 branch | 73 | 5 | 72997 / 73031 | 69024 / 72992 | 3973 / 39 | 846.4 / 126.6 | 81.0 / 128.8 | 4.725 / 0.432 | 584.0 / 0.0 |
| A3 branch | 76 | 5 | 75998 / 76032 | 73024 / 76000 | 2974 / 32 | 791.7 / 96.0 | 70.2 / 122.8 | 3.787 / 0.365 | 177.0 / 576.5 |
| A3 branch | 80 | 1 | 79996 / 80030 | 76000 / 80000 | 3996 / 30 | 816.3 / 87.2 | 81.0 / 128.2 | 4.916 / 0.355 | 579.7 / 575.1 |
| A3 branch | 90 | 1 | 89991 / 90025 | 80032 / 89984 | 9959 / 41 | 818.6 / 104.0 | 74.0 / 102.7 | 12.201 / 0.409 | 1449.1 / 760.0 |
| B growth | 6 | 1 | 6005 / 6039 | 0 / 5984 | 6005 / 55 | 723.6 / 115.9 | 41.9 / 95.0 | 8.378 / 0.478 | 0.0 / 0.0 |
| B growth | 26 | 1 | 25997 / 26031 | 6016 / 25984 | 19981 / 47 | 634.4 / 116.0 | 68.9 / 76.7 | 31.580 / 0.410 | 0.0 / 0.0 |
| B growth | 60 | 1 | 60001 / 60035 | 26016 / 59968 | 33985 / 67 | 621.2 / 126.5 | 55.7 / 84.2 | 54.796 / 0.537 | 0.0 / 0.0 |
| B growth | 69 | 1 | 69001 / 69035 | 60000 / 68992 | 9001 / 43 | 610.6 / 129.3 | 91.8 / 100.6 | 14.781 / 0.354 | 0.0 / 0.0 |
| B growth | 73 | 1 | 72998 / 73032 | 69024 / 72992 | 3974 / 40 | 618.3 / 126.2 | 63.1 / 114.7 | 6.453 / 0.464 | 0.0 / 0.0 |
| B growth | 76 | 1 | 75993 / 76027 | 73024 / 75968 | 2969 / 59 | 584.6 / 113.3 | 78.3 / 91.0 | 5.123 / 0.537 | 180.7 / 576.3 |
| B growth | 80 | 1 | 79992 / 80026 | 76032 / 79968 | 3960 / 58 | 617.6 / 119.0 | 71.4 / 82.5 | 6.440 / 0.500 | 585.1 / 587.2 |
| B growth | 90 | 1 | 90001 / 90035 | 80032 / 89984 | 9969 / 51 | 606.2 / 103.5 | 68.0 / 72.1 | 16.493 / 0.504 | 1498.5 / 849.5 |
| C growth | 6 | 1 | 6005 / 6039 | 0 / 5984 | 6005 / 55 | 786.8 / 113.3 | 38.4 / 93.8 | 7.694 / 0.489 | 0.0 / 0.0 |
| C growth | 26 | 1 | 25997 / 26031 | 6016 / 25984 | 19981 / 47 | 637.8 / 114.1 | 64.9 / 75.7 | 31.416 / 0.418 | 0.0 / 0.0 |
| C growth | 60 | 1 | 60001 / 60035 | 26016 / 59968 | 33985 / 67 | 631.6 / 122.9 | 53.0 / 67.2 | 53.938 / 0.575 | 0.0 / 0.0 |
| C growth | 69 | 1 | 69001 / 69035 | 60000 / 68992 | 9001 / 43 | 623.2 / 132.9 | 94.6 / 104.0 | 14.491 / 0.334 | 0.0 / 0.0 |
| C growth | 73 | 1 | 72998 / 73032 | 69024 / 72992 | 3974 / 40 | 623.8 / 112.7 | 49.9 / 110.8 | 6.400 / 0.362 | 0.0 / 0.0 |
| C growth | 76 | 1 | 75993 / 76027 | 73024 / 75968 | 2969 / 59 | 588.1 / 112.5 | 90.6 / 102.7 | 5.062 / 0.533 | 0.0 / 0.0 |
| C growth | 80 | 1 | 79992 / 80026 | 76000 / 79968 | 3992 / 58 | 634.3 / 124.5 | 74.1 / 115.2 | 6.313 / 0.474 | 0.0 / 0.0 |
| C growth | 90 | 1 | 90001 / 90035 | 80000 / 89984 | 10001 / 51 | 610.9 / 104.4 | 64.4 / 76.8 | 16.484 / 0.501 | 965.5 / 785.7 |
| C2 seed | 60 | 1 | 60006 / 60040 | 0 / 60000 | 60006 / 40 | 898.9 / 141.8 | 44.2 / 102.7 | 67.014 / 0.313 | 0.0 / 0.0 |
| C2 seed | 69 | 1 | 68997 / 69031 | 60032 / 68992 | 8965 / 39 | 806.5 / 132.4 | 101.3 / 123.3 | 11.167 / 0.326 | 0.0 / 0.0 |
| C2 branch | 73 | 5 | 72997 / 73031 | 69024 / 72992 | 3973 / 39 | 798.3 / 120.7 | 75.5 / 118.8 | 5.005 / 0.389 | 679.1 / 660.4 |
| C2 branch | 76 | 5 | 75998 / 76032 | 73024 / 76000 | 2974 / 33 | 771.2 / 90.3 | 87.2 / 115.8 | 3.874 / 0.394 | 672.2 / 658.3 |
| C2 branch | 80 | 1 | 79996 / 80030 | 76000 / 80000 | 3996 / 30 | 791.2 / 76.0 | 69.3 / 107.4 | 5.073 / 0.426 | 682.1 / 741.6 |
| C2 branch | 90 | 1 | 89991 / 90025 | 80032 / 89984 | 9959 / 41 | 801.1 / 95.1 | 66.5 / 111.1 | 12.469 / 0.453 | 1496.4 / 822.2 |
| D8 fresh | 6 | 1 | 6006 / 6040 | 0 / 5984 | 6006 / 56 | 818.1 / 126.5 | 38.1 / 104.8 | 7.407 / 0.446 | 0.0 / 0.0 |
| D8sm restore | 6 | 1 | 6006 / 6040 | 5984 / 6016 | 22 / 24 | 73.9 / 89.0 | 57.5 / 101.0 | 0.324 / 0.283 | 0.0 / 0.0 |
| T1 growth | 6 | 1 | 6004 / 6038 | 0 / 5984 | 6004 / 54 | 1092.4 / 154.8 | 45.8 / 118.3 | 5.513 / 0.352 | 0.0 / 0.0 |
| T1 growth | 26 | 1 | 26000 / 26034 | 6016 / 25984 | 19984 / 50 | 1019.8 / 157.0 | 86.9 / 94.4 | 19.647 / 0.323 | 0.0 / 0.0 |
| T1 growth | 60 | 1 | 59996 / 60030 | 26016 / 60000 | 33980 / 30 | 974.2 / 128.8 | 89.5 / 94.3 | 34.960 / 0.239 | 0.0 / 0.0 |
| T1 growth | 69 | 1 | 68998 / 69032 | 60032 / 68992 | 8966 / 40 | 912.6 / 143.0 | 105.6 / 120.9 | 9.863 / 0.287 | 0.0 / 0.0 |
| T1 growth | 73 | 1 | 72992 / 73026 | 69024 / 72960 | 3968 / 66 | 898.0 / 155.3 | 101.4 / 133.6 | 4.447 / 0.433 | 0.0 / 0.0 |
| T1 growth | 76 | 1 | 75997 / 76031 | 72992 / 75968 | 3005 / 63 | 863.8 / 157.3 | 98.1 / 119.2 | 3.489 / 0.407 | 0.0 / 0.0 |
| T1 growth | 80 | 1 | 80001 / 80035 | 76032 / 79968 | 3969 / 67 | 840.9 / 159.1 | 109.1 / 126.9 | 4.736 / 0.429 | 0.0 / 0.0 |
| T1 growth | 90 | 1 | 89998 / 90032 | 80000 / 89984 | 9998 / 48 | 856.9 / 125.1 | 103.1 / 117.1 | 11.743 / 0.397 | 1576.8 / 821.9 |
