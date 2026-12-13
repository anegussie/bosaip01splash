# Qwen4 launcher option 28

Option 28 serves `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF:IQ2_S` (paired with the
repository's `ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf` as shard 2 and
`mmproj-Qwen4-35B-A3B-BF16.gguf` for vision) with the
`incoai/Qwen4-35B-A3B-DFlash2` draft (`c5a91526`). The launcher pins the revisions and
symlinks the target shards and vision projector into
`~/Library/Caches/Splash/models/qwen4-option28-gsq-iq2-s`. Set
`SPLASH_QWEN4_GSQ_VISION=0` to launch text-only.

## Start the server

```bash
~/startllamacpp.sh --direct 28
```

The launcher uses the Qwen4-capable binary at `~/splash/qwen4-option27/splash`
(branch `option27-perf-20261204`). Set `SPLASH_QWEN4_BIN` if you installed it
elsewhere. The default API is `http://127.0.0.1:1235/v1` and the served model
alias is `qwen4-35b-a3b-gsq-iq2-s-splash`.

On macOS the launcher checks AC power and the Option 28 server every
30 seconds. It renews `caffeinate -is` during activity, including short
requests completed between polls. The guard releases after about two idle
minutes, at the next battery check or on launcher exit. The display may
sleep. Each individual assertion expires after three minutes if polling
stalls. To skip the guard for a launch, run
`SPLASH_QWEN4_GSQ_KEEP_AWAKE=0 ~/startllamacpp.sh --direct 28`.

For a server launched before this change, `~/startllamacpp.sh --guard-option28 PID`
watches the existing process in the foreground. Use the server PID from
`/status.instance.pid` on the configured port. The watcher verifies the
model and PID. Stopping the watcher leaves that server running.

## Memory and context

| Setting | Default profile |
| --- | --- |
| Metal allocation cap | 10.5 GiB |
| Persistent KV and prefix cache on SSD | 8 GiB |
| KV quantization | Symmetric INT8 |
| Weight loading | `--weights auto` (16-bit projections quantized to `Q8_0`) |
| Active requests | 1 |
| Prefill chunks | 2,048 tokens |
| Draft verification | `auto` (`incoai/Qwen4-35B-A3B-DFlash2`) |
| Expert store | `3,930 MiB` (`4,026 / 10,240` slots = `39.3%`) with vision enabled (`SPLASH_QWEN4_GSQ_VISION=1`), or `4,646 MiB` (`4,649 / 10,240` slots = `45.4%`) in text-only mode (`SPLASH_QWEN4_GSQ_VISION=0`) |
| Vision projector | `mmproj-Qwen4-35B-A3B-BF16.gguf` (`902.8 MB`, ~`861 MiB` resident) when `SPLASH_QWEN4_GSQ_VISION=1` |
| N-gram table | 20.27 GiB (`Q8_0`) on SSD, with a 160 MiB (`899,570`-row) row cache |
| Server context | `auto` with resident / spill-supported limits of `73,713` / `125,137` tokens with vision and `90,097` / `332,497` text-only |

The persistent cache is stored under
`~/Library/Caches/Splash/qwen4-option28-gsq-iq2-s`. The tuned expert split
(`3930M` with vision, `4646M` text-only) applies automatically when
`SPLASH_QWEN4_GSQ_MAX_MEMORY=10.5G`, `SPLASH_QWEN4_GSQ_MAX_CONTEXT=auto`,
`SPLASH_QWEN4_GSQ_MAX_CACHE_DISK=8G`, and `SPLASH_QWEN4_GSQ_EXPERT_MEMORY` is
unset.

## Choosing a profile on the 16 GiB M5

Use the default command above for mixed text and images. The December 11-12
tests kept the existing launcher defaults and serving build. The smaller
144M n-gram cache added 8,192 resident tokens, but repeated long branches
read more data from disk. The adaptive expert predictor also slowed the
Python tasks and remains experimental.

### Text-only work

```bash
SPLASH_QWEN4_GSQ_VISION=0 ~/startllamacpp.sh --direct 28
```

The text-only profile uses 4,646 MiB of experts, adding 623 slots.
Compared with a text-only control pinned at 3,930 MiB, median decode speed
rose from 50.82 to 60.21 tokens/s on three short Python tasks. Both runs
had the projector disabled. Use a text-only client because the server
rejects images in this mode.

### Restoring many conversations

If the 8 GiB cache fills and recent prefixes are missing after restarts,
the tested 12 GiB vision configuration is available with two overrides.

```bash
SPLASH_QWEN4_GSQ_MAX_CACHE_DISK=12G SPLASH_QWEN4_GSQ_EXPERT_MEMORY=3930M ~/startllamacpp.sh --direct 28
```

Pin the expert budget because the launcher otherwise switches to automatic
sizing at 12G. The larger quota restored the branch prefix on 40 of 40
probes versus 31 of 40 at 8G. Median time to first token improved by
only 2.4%. This quota controls persistence across restarts. It does not
increase resident KV capacity. To undo either launch example, omit the
overrides on the next launch. Leave the cache directory intact.

## Pi on this Mac

Select `splash-local/qwen4-35b-a3b-gsq-iq2-s-splash`. The two local
extensions live in `~/.pi/agent/extensions/`. Start a new Pi session or
use `/reload` when idle to load them. They are separate from the Splash
launcher. The tested Pi window is 114,688 tokens with a 40,960-token
reserve and 20,000 recent tokens retained.

- **Normal coding** stays on low thinking, including follow-up tool results.
- **Automatic budgets** apply to short, recognizable text requests on low.
  For example, `Format this JSON: {"id":5}` and `Extract id from JSON: {"id":5}`
  turn thinking off for the first call. `Show git status` uses 512 reasoning
  tokens. `Inspect the working tree` starts at 1,024. Successful inspection
  tools can continue at 512. Errors, changes to files through edit or write
  tools, and unrecognized shell commands restore the original budget.
  Use `[plan]` plus a space to request the same 1,024-token planning policy.
  Ambiguous requests and other thinking levels keep their usual settings.
- **Routine requests** can start with `[routine]` followed by a space.
  For example, `[routine] Extract the name from {"name":"spruce"}`.
  On Option 28 at low thinking, `option28-routine.ts` turns thinking off
  for the first text request only. It leaves image prompts and other
  thinking levels alone. Omit the prefix for debugging or multi-step work.
- **Explicitly bounded tasks** can start with `[bounded]` and a space.
  For example, `[bounded] List the changed files and summarize their imports.`
  Pi keeps low effort and caps reasoning at 512 tokens per request, including
  successful `read`, `grep`, `find`, `ls` and `bash` continuations. The hook
  accepts any successful shell command in this mode. Use it for simple tasks. A tool
  error, image result, other tool, new user turn or agent end clears the cap.
  The hook treats Pi's 2,048-token low budget as the default. A different
  explicit budget passes through unchanged. The output limit stays at 8,192.
- **Compaction** runs with thinking off and at most 4,096 output tokens
  per call. History and a partially completed turn share one request
  when they fit. Pi asks for under 800 words and a final `## Turn Context`
  section for unfinished work. Oversized inputs use separate requests,
  each targeting under 400 words. A length stop or missing turn section
  allows one shorter retry. Repeated failure preserves history and
  suppresses repeated automatic attempts on that input.
  Use `/compact` with a narrower focus to retry deliberately.
- **Rebuilding context** keeps the checkpoint, user text, assistant answers,
  tool calls, results and the last two pre-checkpoint assistant messages.
  It omits earlier reasoning blocks for successful text-only tool calls
  from replay. Original session records are preserved.

To disable an individual optimization, set its variable to `0` before
starting Pi. `SPLASH_PI_OPTION28_ADAPTIVE` controls automatic task detection,
`SPLASH_PI_OPTION28_SINGLE_PASS` controls combining summaries, and
`SPLASH_PI_OPTION28_REBUILD` controls pruning old tool reasoning.
Explicit prefixes still work with automatic detection disabled.

The 16,000-token retention trial moved a user message out of verbatim
history in one of 30 checkpoints. Keep 20,000 until model recall and
total resume time have been tested. See the
[December 12 replay](../dev/benchmarks/qwen4-option28-performance-20261212.md),
[measurements and rollback steps](../dev/benchmarks/qwen4-option28-performance-20261211.md#verification-and-rollback)
and [remaining checks](qwen4-option28-performance-plan.md#remaining-validation).

## OpenCode on this Mac

Start the Option 28 server first. Select
`local-llama/qwen4-35b-a3b-gsq-iq2-s-splash` in OpenCode, or select it for
one command while keeping the global default model unchanged.

```bash
opencode run --standalone --model local-llama/qwen4-35b-a3b-gsq-iq2-s-splash \
  '[routine] Extract the name from {"name":"spruce"}'
```

The global plugins under `~/.config/opencode/plugins/` apply the following
rules in a fresh OpenCode process. Restart an existing client when idle
to load changes.

- Ordinary Option 28 turns use low thinking. `[routine]` turns thinking
  off for the marked top-level text request. Workers, image prompts and
  follow-ups keep their own settings. The parent can still delegate.
- OpenCode's `bounded-compaction` variant allows 2,048 output tokens and
  disables thinking. The plugin requires a final `<CHECKPOINT_END>` marker
  and rejects explicit length stops or errors. An incomplete checkpoint
  falls back to transcript evidence. The history lookup reads assistant
  text from the current task and session, including OpenCode 2.5's
  `session_part` storage.

These checks used OpenCode 2.5.1 and an isolated mock provider. The Pi
latency measurements apply only to Pi.

## Mixed-quant `ExpertStore` optimizations (2026-12-08)

Unlike Option 27 (`UD-IQ3_XXS`, 3 distinct `(gate, up, down)` MoE layouts),
Option 28's GSQ-RCO quant uses **17 distinct layouts** across its 40 MoE blocks
(8 single-block layouts + 9 multi-block layouts). The original per-layout pool
design pinned all 8 single-block layouts at 100% and starved 21 of the 32
streamed layers at `16.7–20.0%` residency (floor == cap == `4,646 MiB` across
17 chunks).

Four commits on `option27-perf-20261204` (`fda66458`, `8448a6c3`, `2fba42db`,
`d1687c7c`; with the read-ahead cap experiment `7508eb2b` reverted in
`3584f23c`) resolved this:

1. **Contiguous-slab `ExpertChunks::ofSlab` + Metal `slot_stride` (`fda66458`)**:
   Added `slot_stride` and per-projection `plane_offset[3]` to `MoE.h` and the
   MoE Metal kernels (`moe_expert_slab.h`, `moe_gguf.metal`, `moe_int8.metal`,
   `gguf_repack.metal`), allowing layers with different quant formats to share
   unified slab-size pools with zero per-plane max padding waste. Models with
   `<= 3` distinct layouts (such as Option 27) keep the exact legacy path.
2. **Hybrid pinning + 3-bucket DP pooling (`8448a6c3`)**:
   For models with `> 3` layouts, pins the smallest layers (`<= 80%` of median
   slab size, up to 20% of blocks — 8 layers on Option 28) 100% resident in
   their exact unpadded layout (eliminating their GPU↔Host syncs) and partitions
   the remaining 32 layers into 3 optimal contiguous slab buckets.
3. **Lean single-request staging (`2fba42db`)**:
   When `--max-concurrent-requests 1`, sizes `ExpertStore` staging to `16`
   cycle rows (`128` places, `174 MiB`) instead of `32` cycle rows (`256`
   places, `348 MiB`), returning **~174 MiB** directly to resident expert slots
   (`4,498 → 4,649` slots).
4. **Zero-miss load fast path & off-critical-path `publish()` (`d1687c7c`)**:
   Skips `stage()` and `readers->halt()` on blocks with zero missing experts,
   moves `publish()` into `startAhead()` after GPU release, and reuses scratch
   vectors across layers.

## Measured live performance (Apple M5, 8-core GPU, 16 GiB RAM)

| Run (2026-12-08) | Build | Slots | Staging | Prefill PP | Decode TPS | Decode hit (streamed) | `work_ms` / cyc | Max `resume_ms` | Active KV spill |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `11:20:55` (baseline) | 17 pools | 4,352 (21 layers starved) | 348 MiB | 675.2 tok/s | 37.4 tok/s | 77.3% | 21.90 ms | 1,496.1 ms | 0 B |
| `14:10:25` | `8448a6c3` (`pin=8` + 3-bucket) | 4,498 (43.9%) | 348 MiB | 583.4 tok/s | 40.5 tok/s (peak 55.5) | 84.3% | 17.06 ms | 315.9 ms | 0 B |
| `15:56:11` | `d1687c7c` (+ lean staging + fast path) | **4,649 (45.4%)** | **174 MiB** | **761.9 tok/s** (101K @ 888.5) | **44.2 tok/s** (41.8–47.3) | 83.4% (~86.7% all 40) | 20.43 ms | **12.5 ms** | **0 B** |
| `21:17:09` | `3584f23c` (reverted cap, awake) | **4,649 (45.4%)** | **174 MiB** | **634.6 tok/s** (55K @ 798.2) | **47.0–56.0 tok/s** awake (40.6 overall incl. display-sleep) | 83.4% (28.0% misses prefetched) | **19.39 ms** | 1,547.3 ms (sleep wake) | **0 B** |
| `2026-12-09` (`13:21`, Vision) | `src-0190726b` (`3,850 MiB`, awake, 5-trial HTTP) | 3,956 (38.6%) | **174 MiB** | **922.1 tok/s** (**1,016.6** @ 6.2K, 964.2 @ 26.3K) | **45.6 tok/s** (41.4–51.5, 67.8% draft acc) | 81.3% (11,549 prefetched) | **0.512 ms** p50 | **1.33 ms** | **0 B** |
| `2026-12-09` (`14:16`, Vision) | `4cfe51b6` (+ upstream `90755113`, `int8`, `3,850 MiB`, `nominal`) | 3,956 (38.6%) | **174 MiB** | **1,091.6 tok/s** @ 6.1K (829.7 avg) | **50.4 tok/s** (45.6–**55.8**, 81.6% draft acc) | — | — | — | **0 B** |
| `2026-12-09` (`15:02`, Vision) | `2ce75847` (`incoai` draft + `--weights auto` + `3,930 MiB`, `fair`) | **4,026 (39.3%)** | **174 MiB** | **937.6 tok/s** @ 9.0K (+16.7% vs baseline) | **62.1 tok/s** (60.6–**67.3**, 4.1–4.7 tok/cyc) | 74.9% | — | — | **0 B** |
| `2026-12-09` (`15:05`, Vision live) | `2ce75847` (15-turn coding 4K→72.8K, `incoai`, `3,930 MiB`, `fair`) | **4,026 (39.3%)** | **174 MiB** | **796–960 tok/s** (4K–41K), 507–686 (48K–72.8K) | **39.6–43.9 tok/s** (4K–41K), 29.0–39.7 (48K–72.8K, up to **5.9 tok/cyc**) | 75.0% (37.7K prefetched) | **1.024 ms** p50 | **0.128 ms** p50 | 180.6 MiB (1 turn @ 72.8K, 80.6% hot hit, 244 ms total) |

### Matched 3-way A/B on `2ce75847` (2026-12-09, Vision ON, `10.5G`, `thermal: fair`, 4-trial suite)

| Arm | Slots | Resident / Spilled KV | 9K Cold PP | Short TPS | 9K Cold TPS | 9K Cached TPS | Tool-Call TPS | Overall PP / TPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline (`RadixArk`, `int8`, `original`, `3,850M`) | 3,956 (38.6%) | 81.9K / 179.9K | 803.2 tok/s | 60.1 tok/s (4.3/c) | 54.5 tok/s (3.6/c) | 57.1 tok/s (4.0/c) | 37.2 tok/s (3.1/c) | 803.2 / 54.8 tok/s |
| **Default (`incoai`, `int8`, `--weights auto`, `3,930M`)** | **4,026 (39.3%)** | 73.7K / 125.1K | **937.6 tok/s** | **67.3 tok/s (4.5/c)** | **60.6 tok/s (4.1/c)** | **64.8 tok/s (4.7/c)** | 44.9 tok/s (4.2/c) | **937.6 / 62.1 tok/s** |
| Opt-in (`incoai`, `nvfp4`, `--weights auto`, `4,100M`) | 4,174 (40.8%) | **106.5K / 181.3K** | 741.4 tok/s | 61.0 tok/s (4.6/c) | 59.4 tok/s (4.7/c) | 61.8 tok/s (5.2/c) | **47.9 tok/s (3.9/c)** | 741.4 / 59.4 tok/s |

Upgrading Option 28 to `incoai/Qwen4-35B-A3B-DFlash2` + `--weights auto` + `3,930M` experts (keeping Vision ON and `--kv-format int8`) delivered **+16.7% prefill PP**, **+13.3% overall decode TPS**, and **+20.7% tool-call decode TPS** (`3.1 → 4.2 tok/cycle`) on the same `thermal: fair` hardware.

### Matched KV format A/B on `4cfe51b6` (2026-12-09, Vision mode, fixed salt, `thermal: nominal`)

| Arm | KV Page / Resident KV | Cold 6K PP | Cold 6K Decode TPS | Cached 6K Decode TPS | Overall PP / TPS | Draft Acc |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **Default (`--kv-format int8 --weights original`, `3,850M`)** | 353 KiB / 81,905 tok | **1,091.6 tok/s** | 55.8 tok/s | **52.7 tok/s** | **829.7 / 50.4 tok/s** | **81.6%** |
| Opt-in (`--kv-format nvfp4 --weights auto`, `4,050M`) | **205 KiB / 114,673 tok** | 1,042.4 tok/s | **67.4 tok/s** | 42.0 tok/s | 799.9 / 49.0 tok/s | 68.6% |

`--kv-format int8` remains Option 28's default (higher prefill PP, +13.0 pts higher `RadixArk` DFlash2 draft acceptance, and higher overall TPS), while `--kv-format nvfp4` is available when maximizing resident KV context (`114.7K` tokens, +40%) and peak decode speed (`67.4 tok/s`).

### Same-day 3-way comparison (2026-12-09, identical 5-trial HTTP suite, awake)

| Option & Model | Cap / Experts (Slots) | 6K Prefill PP | 26K Prefill PP | Overall Decode TPS | Peak Decode TPS | 26K Cache-Hit TTFT | Decode Hit |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Option 28** (`Qwen4-35B GSQ IQ2_S`, Vision, `2ce75847`, `incoai` draft, `--weights auto`) | 10.5G / 3,930M (4,026 = 39.3%) | 1,091.6 tok/s (`nominal`) / 937.6 @ 9K (`fair`) | 964.2 tok/s (`src-0190726b`) | **62.1 tok/s** (50.4 on `RadixArk`) | **67.3 tok/s** | **654 ms** | 75.0–81.3% |
| **Option 27** (`Qwen4-35B UD-IQ3_XXS`, Text, `4cfe51b6`, `--weights auto`) | 10.5G / 4,850M (3,315 = 32.4%) | **1,122.1 tok/s** | **1,042.9 tok/s** | 39.5 tok/s | 46.8 tok/s | 699 ms | **85.6%** |
| **Option 21** (`Qwen3.8-Flash-Next Q2_0`, Text, `--weights auto`) | 10.8G / 4,896M (3,356 = 13.7%) | 494.7 tok/s | 493.8 tok/s | 21.6 tok/s | 36.3 tok/s | 2,221 ms | 64.7% |

**Option 28 vs Option 27 trade-offs:** Option 28 is **~40–55% faster on decode TPS** (`62.1` vs `39.5 tok/s`, thanks to smaller `IQ2_S` expert footprints + `incoai` DFlash2 draft + 39.3% expert residency) while keeping Vision enabled. Option 27 edges out Option 28 on **Prefill PP** (`1,122` vs `938–1,092 tok/s` at 6K–9K) because Option 27 runs `--language-only` (freeing `861 MiB` for `4,850 MiB` experts), uses a 2× smaller `10.73 GiB` n-gram table on SSD (vs Option 28's `20.75 GiB` `Q8_0` table), and has only 3 MoE quant layouts (vs Option 28's 17 mixed-quant layouts).

### Operational notes
- **Required Qwen4 binary fix (`2ce75847`):** The initial upstream merge commit
  `4cfe51b6` on `option27-perf-20261204` reverted `hyper_connection_combine` in
  `runtime/metal/kernels/shared/hyper_connection.metal` to 1 element/thread
  while `HyperConnection::addCombine` still dispatched `kThreads / 4` (64
  threads/TG), leaving 75% of hidden dimensions uncombined and causing
  repetitive emoji/token loops. Commit `2ce75847` restores the 4-element/thread
  vectorized `hyper_connection_combine` (verified with `qwen4-kernels`,
  `gdn-metal`, `draft-selector`, `attention-variants`, and `target-sampling`
  Metal tests); always build `qwen4-option27/build/splash` at `2ce75847` or
  later.
- **Thermals & display sleep:** On a passively cooled 16 GiB M5, hitting
  `thermal: fair → critical` cuts sustained decode by ~15–20%. Letting the
  display sleep during unattended runs triggers macOS idle throttling (~`30–32 tok/s`
  even at `thermal=nominal`), recovering immediately to `47–56 tok/s` once awake;
  use `caffeinate -d -i -m -s` for unattended long sessions.
- **KV placement** depends on the prompt, projected output and available
  memory. The 90,097-token resident limit belongs to the text-only profile.
  The 160 MiB PLE vision profile reported a 73,713-token resident limit.
  A December 11 trace recorded spill reads with 72,998 input tokens. Check
  the change in `/status.disk.spilled_kv_read_bytes` for the specific turn.

See also [Qwen4 launcher option 27](qwen4-option27.md) for client setup (Pi and
OpenCode) and `[PERF]` monitor log format.
