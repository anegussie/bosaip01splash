# Splash option 27 performance optimizations (2026-12-04)

Same `unsloth/Qwen4-35B-A3B-GGUF:UD-IQ3_XXS` target and
`RadixArk/Qwen4-35B-A3B-Dflash2` draft, INT8 KV, one active request, 9 GiB
Metal limit, 3 GiB persistent SSD quota (measured at 2.4 GiB usable above the
10.0 GiB volume reserve, giving `227,872`-`227,936` disk-bound server context),
automatic verify rows, BF16 activations, and thinking off on the same 16 GiB
Apple M5 Mac.

The engine (`qwen4-option27`, branch `option27-perf-20261204`, commit
`3e2815cd`) reclaims ~469 MiB of transient/selector memory, eliminates
redundant prefill expert rounds and unrouted decode blocking in `ExpertStore`, protects decoded T2 slots in
`SlotRecycler`, pauses speculative write-behind during streamed prefill, and
adds vectorized/coalesced Qwen4Exp GPU kernels (`block_indexer_score` 16x64
tile, 2-row GDN prefill scan with `bfloat4` output staging, sparse QSA 2-part
tiles + block compaction + `q8q` support, `float2`/`bfloat2` hyper-connection
norms, 64-thread `bfloat4` `hyper_connection_mix` / `hyper_connection_combine`,
`bfloat4` `moe_combine`, TG-cached `moe_gather_rows`, and 2-part NA float router).

Reclaiming transient memory raised the default expert store budget for the
`9G` / `auto` / `3G` preset from `2368M` (**1,387** slots) to `2880M`
(**1,752** slots, **+26.3%**) while keeping planned **resident KV capacity
at 139,249 tokens** and the **n-gram row cache at 208,142,336 bytes (198.5 MiB)**.

## Live 30K / 60K Coding Benchmark (Port 1236)

| Profile | Workload | Reused tokens | PP tok/s | Decode tok/s | Expert hit rate | Expert MB/out tok | TTFT s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prior default (`2368M`, 1,387 slots) | Smoke cold (601 tok) | 0 | 326.5 | 62.5 | — | — | 1.88 |
| Prior default (`2368M`, 1,387 slots) | Smoke replay (601 tok) | 576 | 51.5 | 66.8 | — | — | 0.49 |
| Prior default (`2368M`, 1,387 slots) | 30K cold (29,956 tok) | 0 | 674.2 | 31.4 | 48.5% | 174.3 | 45.09 |
| Prior default (`2368M`, 1,387 slots) | 60K follow-up (59,921 tok) | 29,920 | 471.2 | 29.8 | 52.0% | 174.2 | 64.34 |
| **Optimized (`2880M`, 1,752 slots)** | Smoke cold (601 tok) | 0 | 294.9 | **67.6** | — | — | 2.07 |
| **Optimized (`2880M`, 1,752 slots)** | Smoke replay (601 tok) | 576 | 54.2 | **82.9** | — | — | **0.46** |
| **Optimized (`2880M`, 1,752 slots)** | 30K cold (29,956 tok) | 0 | **867.1** (+28.6%) | **36.8** (+17.2%) | **57.8%** | **142.2** (-18.4%) | **35.10** (-9.99 s) |
| **Optimized (`2880M`, 1,752 slots)** | 60K follow-up (59,921 tok) | 29,920 | **493.4** (+4.7%) | **30.3** (+1.7%) | **61.5%** | **155.8** (-10.6%) | **61.35** (-2.99 s) |

- All requests passed digit verification, Python AST parsing of `summarize_jobs`,
  prefix cache reuse checks (`576` on smoke replay, `29,920` on 60K), zero
  extra KV spills, and OS memory pressure level `1` (normal).
- 30K finished cleanly in `508` tokens (`36.8 tok/s`, `418/479` accepted draft
  tokens), and 60K hit the `512`-token cap (`30.3 tok/s`, `379/443` accepted
  draft tokens).

## `--activations bf16` vs `--activations auto` (`decode-profile`, 2048 tokens)

Tested on `2368M` / `198.5 MiB` PLE to isolate kernel effects:
- `--activations bf16`: prefill `2171.30 ms` fused (`2018.52 ms` separate, `1186` dispatches; `prefill_gdn_scan_vh32` `163.28 -> 139.55 ms`, `moe_combine` `37.69 -> 30.83 ms`, `hyper_connection_norm_loaded_2048` `72.43 -> 69.65 ms`).
- `--activations auto`: prefill `2804.40 ms` fused (`2422.84 ms` separate, `1418` dispatches; `gguf_prefill_int8_q80_a` `373.78 ms` + `gguf_prefill_int8_quantize` `85.94 ms` was `+633 ms` slower than `bf16` even with vectorized quantize).
- Default remains `--activations bf16`.

## Verification

- Engine & metal checks passed (`exit 0`): `qwen4-kernels` (plain and `bitwise`),
  `gdn-metal`, `paged-attention-plan`, `kernel-selection` (all `5,460` groups /
  `1,417` pipeline lookups), `GGUF_PROJECTION_ONLY=int8 gguf-projection`,
  `convolution-mix-kernels`, and `expert-store` (`256 KiB` / `6` readers prior
  to Step 3 kernel edits).
- Live serving (`port 1236`): smoke cold/replay, `30K` cold, and `60K`
  follow-up all passed end-to-end with `bash -n` passing on both updated
  launchers.

---

## Pass 2: Live-Log Review, Decode State Folding, and `3456M` / `106.5 MiB` Reallocation

### 2-Hour Live Session Telemetry (Motivation)
Reviewing a 2-hour production coding session (`93` requests submitted, `92`
completed, `0` errors) on `2880M` / `198.5 MiB` (`1,752` expert slots) showed:
- **Decode dominance & SSD expert loading:** `88.1%` of server compute wall time
  was decode (`3,248.8 s` for `74,656` tokens = `22.98 tok/s`, `2.30 tok/cycle`,
  `70.6%` draft acceptance) vs `11.9%` prefill (`436.9 s` for `221,975` tokens =
  `508.1 tok/s`). Streamed-expert host steps consumed `1,731.3 s` (**53.3%** of
  all decode time: `work_ms = 1,492.2 s`, `resume_ms = 203.4 s`,
  `pickup_ms = 35.7 s`) reading `13.62 TB` at a `65.29%` decode hit rate.
- **Multi-turn reply state misses (`kv_without_state`):** `88 / 93` turns
  (`94.6%`) ended prefix reuse at `kv_without_state`, forcing `58,272`
  deduplicated KV tokens (`26.3%` of all prefilled tokens) to be re-prefilled
  solely to rebuild recurrent GDN/PLE state because `QwenTarget::foldsState()`
  returned `false` whenever `auxiliaryBytes > 0`.
- **Underutilized PLE & KV headroom:** After 2 hours, `streamed_table` held only
  `940,597` of `2,097,152` capacity rows (`44.9%`, `~89 MiB`) with `evictions = 0`
  and only `13.8 s` total decode staging time (`0.4%` of decode). Resident KV
  averaged `562.2 MiB` (`47,432` tokens; peak `68,525`) against a `1,466 MiB`
  (`139,264`-token) reservation while Pi compacts at `73,728` tokens and SSD KV
  spill remained active (`0` spills).

### Engine & Launcher Changes
1. **Qwen4 decode state folding (`foldsState() == true`):**
   - Added `fold_rows` to `NgramEmbeddingParams` (`runtime/metal/abi/NgramEmbedding.h`),
     honored it with a bounds guard in `ngram_embedding_commit`
     (`runtime/metal/kernels/shared/ngram_embedding.metal`), and added
     `NgramEmbedding::addFold` (`runtime/ops/NgramEmbedding.hpp/.cpp`) to fold
     PLE dilated-convolution history after `pathRows` accepted tokens.
   - Added `block_indexer_clear_pending` (`runtime/metal/kernels/shared/block_indexer.metal`)
     and `BlockIndexer::addClearPending` (`runtime/ops/BlockIndexer.hpp/.cpp`)
     to zero QSA pending keys at page boundaries (where every 4-token QSA block
     closes).
   - Overrode `Qwen4ExpTarget::foldsState()` (`true`) and implemented
     `Qwen4ExpTarget::addStateFold()` (`runtime/model/Qwen4ExpTarget.hpp/.cpp`)
     alongside `QwenTarget::addStateFold()`.
2. **Rolling reply checkpoints under `warning` memory pressure:**
   - In `Engine::reserveReplyCapture` (`runtime/engine/EngineMemory.cpp`), promoted
     the checkpoint claim to `ClaimClass::InService` (retaining
     `NeedTiming::Immediate` and `ReclaimClass::Ordinary`) so rolling decode
     reply checkpoints are not rejected when `MemoryGovernor` reports `warning`
     on a 16 GiB host (`host_spare_bytes < 2 GiB`).
3. **Memory split update in `startllamacpp.sh` (both repo and `~/startllamacpp.sh`):**
   - `SPLASH_QWEN4_EXPERT_MEMORY`: `2880M` → `3456M` (`2,165 / 10,240` expert slots, `+23.6%`).
   - `SPLASH_QWEN4_PLE_MEMORY`: `208142336` → `111673344` (`106.5 MiB`, exact `1,048,576`-row cache).
   - Verified `/status` `memory_plan.budget`: `deficit_bytes = 0`, `kv_capacity_tokens = 90,112` (above Pi's `73,728`-token compaction limit).

### 4-Turn Coding Conversation Benchmark (Port `1239`, Temp Cache Dir, `reasoning_effort=none`, `max_tokens=384`)

| Configuration | Expert slots | `ckpt_pub` / `kv_without_state` | `dedup_kv` | Turn 2 / 3 / 4 TTFT (s) | Prefill tok/s | Decode tok/s | Decode hit rate | Host `work_ms` / `resume_ms` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `2880M / 198.5M` (reply folding blocked) | 1,752 | 0 / 3 | 1,024 | 2.47 / 3.41 / 3.31 | 466.3 | 21.70 | 66.62% | 29,574.5 / 5,191.3 |
| `2880M / 198.5M` (reply folding active) | 1,752 | **47** / **0** | **0** | 2.18 / 2.96 / 2.64 | 497.4 | 20.69 | 68.23% | 29,689.4 / 5,620.1 |
| **`3456M / 106.5M` (reply folding active)** | **2,165** | **47** / **0** | **0** | **1.98 / 2.04 / 2.00** | **628.6** | **29.74** | **72.92%** | **23,757.4 / 2,979.4** |

### Decode Read-Ahead Experiments in `ExpertStore.cpp` (Reverted)
- Tested reducing `kDecodeAheadReaders` from `6` to `4` and capping
  `LoadUse::Decode` read-ahead missing experts to the top `12` by summed routing
  weight:
  - Cold `decode-profile` B1 (`3456M / 106.5M`, 8 cycles): baseline `83.084 ms`
    mean GPU (`31.85 wall ms/tok`), `kDecodeAheadReaders = 4` `76.046 ms`
    (`29.14 ms/tok`), top-12 cap `66.731 ms` (`25.55 ms/tok`).
  - Warm 4-turn conversation (`3456M / 106.5M`): baseline **`29.74 tok/s`**
    (`resume_ms = 2,979.4 ms`), `kDecodeAheadReaders = 4` dropped to
    `24.32 tok/s` (`resume_ms = 4,907.7 ms`), and top-12 cap measured `28.51 tok/s`
    (`resume_ms = 3,230.8 ms`, `accept = 0.529`).
- Because neither candidate improved warm multi-turn decode over baseline,
  `ExpertStore.cpp` was reverted to clean `HEAD`.

### Pass 2 Verification
- Unit tests (`qwen4-option27`): `qwen4-kernels` (plain and `bitwise`, including
  new `PLE fold`, `PLE fold guard`, and `QSA clear pending` checks),
  `memory-governor`, `engine-cache`, `engine` (`525 passed, 0 failed`), and
  `expert-store` (`MTL_SHADER_VALIDATION=1`) all passed. *(Under
  `MTL_SHADER_VALIDATION=1`, the 9 pre-existing prefill `QSA select` checks in
  `qwen4-kernels` fail while all new fold/clear-pending checks pass.)*
- Real-model oracle (`model-runtime-oracle --ane-ffn-share 0 --ple-memory 198M --expert-memory 2880M`, non-spill): **`model_runtime_oracle_test: PASS`**, including
  `decode_capture=PASS`, `decode_capture_inside_path=PASS` (`cell_bytes_differing=0 window_bytes_differing=0`),
  and `reply_state_cold=PASS` (`prompt=200 reply=102 captures=3 resumed_at=288 next_prompt=311 cold_top=830 hit_top=830 kl=0.000971037 bound=0.013`).
  *(Pre-existing spilled-KV retry failure at `model_runtime_oracle_test.mm:6922`
  reproduced identically with `foldsState() == false` and is unrelated.)*

### Post-Deploy Live Session Check (2026-12-04 20:45–22:00, 56 Requests)
Checked live `/status`, `splash-status.jsonl`, and `splash-performance.jsonl` on the deployed `3456M / 106.5M` profile (`instance c5bc6ab05d6de262b5f765d2`, port `1235`):
- **Session totals & state folding:** `56` completed requests (`0` failed, `0` cancelled), **97.36%** prompt token reuse (`2,853,824 / 2,931,266` tokens), `1,172` checkpoint publications, `51` state captures, and only `2 / 56` `kv_without_state` stops (down from `88 / 93` before decode folding).
- **Decode throughput:** **25.64 tok/s** (`37,328` output tokens in `1,455.6 s`, **71.62%** decode expert hit rate vs `65.29%` prior, `71.54%` draft acceptance, TTFT `p50 = 2.05 s`, `p95 = 3.37 s`).
- **Prefill throughput (PP) behavior:**
  - Lifetime PP **415.1 tok/s** (`77,442` uncached tokens in `186.5 s`). Recent 5-minute intervals measured **219.5–266.1 tok/s** on normal cached turns (`~485–528` uncached tok/req, TTFT `1.9–2.8 s`) and **578.2 tok/s** in the interval containing two ~27k-token prefills (request 25: `27,474` new tokens in `45.1 s` = **608.9 tok/s**; request 27: `26,699` new tokens in `44.0 s` = **606.5 tok/s**).
  - With `2,165 / 10,240` resident experts (`21.1%`), 8-of-256 routing activates nearly every expert across all 40 layers even for short `120–800`-token suffixes, streaming `~8–11 GiB` from SSD per chunk (`588.2 GiB` across `78` chunks / `3,120` layer loads, `22.7%` prefill hit rate, `46.0 s` / `24.7%` of prefill wall time in `prefill.host_steps.work_ms`). Dividing small suffixes by that `~1.9–2.4 s` SSD floor yields lower per-token PP despite fast `~2 s` TTFT.
  - Secondary host pressure during the `21:43–21:59` burst: `memory_pressure=warning`, `thermal=fair`, `host_headroom_bytes=0` (`1,309` denied reservations, `9,888` swapouts across `21:56–21:58`), and persistent disk cache near capacity (`3.09 / 3.22 GiB`, `7,116` blocks reclaimed).
- **Telemetry update:** Added 5-minute `interval average PP=... TPS=...` to `dev/tools/monitorsplash.sh` and `~/monitorsplash.sh` (all 10 tests in `dev/tests/tools/test_monitor_splash.py` passing; live monitor hot-swapped without restarting inference).

---

## Pass 3: `capture_cuts` Prefill Group Fix & `8G` SSD Cache Verification

### Root Cause & Engine Fixes (`qwen4-option27`, commit `2c5a05b3`)
Under `MemoryPressure::Warning`, `Optional` checkpoint state captures failed with `HostPressure` and triggered `capture_cuts` inside `Engine::reserveCaptures()`, splitting 8,192-token streamed-expert prefill groups in half (`160` layer loads / `~36.5–37.0 GiB` read on 10K–14K prompts vs `80` loads) and cutting final commands at `promptReplayBoundary`:
1. **`Engine::checkpointReclaimable()` (`runtime/engine/Engine.cpp`):** Now requires `cache_.stateResident(point.kvBlock)` so disk-only checkpoints do not falsely set `fromLane = true` (`Refusal::SettledOnce`) and bypass host-exemption retry for `promptReplayBoundary`.
2. **`Engine::reserveCapture()` / `Engine::reserveCaptures()` (`runtime/engine/Engine.hpp`, `runtime/engine/EngineMemory.cpp`):** Added `Reservation::hostPressure` (`allocationFailure == metal::AllocationFailure::HostPressure`) and skipped mid-command disposable checkpoints (`kind == StateClass::Checkpoint && tokens < end && reservation.hostPressure`) rather than cutting streamed-expert prefill groups. Non-disposable boundaries, end-of-command captures, hard model denials, and `EngineBudget` limits keep existing behavior.
3. **Launcher & disk quota:** Raised `SPLASH_QWEN4_MAX_CACHE_DISK` default from `3G` to `8G` in `startllamacpp.sh` (and `~/startllamacpp.sh`) after freeing ~78 GiB of disposable `build/` scratch directories (`11 GiB` → `89 GiB` free).

### Verification
- **Engine suites (`qwen4-option27`):** Added `testHostRefusedMidCommandCheckpointCutsNoGroup` in `dev/tests/engine/engine_memory_test.cpp`; `engine` (`526 passed, 0 failed`), `engine-cache`, `memory-governor`, and `engine-memory-plan` all passed.
- **Isolated live test (port `1239`, temp cache, `3456M / 106.5M`, `8G` SSD quota, `memory_pressure=warning`, `thermal_state=nominal`, `reasoning_effort=none`):**
  - Plan: `maximum_context_tokens = 311,234` (`bound = memory`, `kv_capacity_tokens = 90,112`, `deficit_bytes = 0`).
  - **Turn 1 (`15,918` prompt tokens, `128` output):** **`1,026.1 tok/s`** native prefill (`15.51 s`, `TTFT = 15.71 s`), **`80` prefill loads** (2 prefill groups), **`22.65 GiB`** expert reads (`81.8 ms` `host_steps.work_ms`), **`0` `capture_cuts`**, `1` `replay_state_publications`, `26.91 tok/s` native decode.
  - **Turn 2 (`16,068` input, `16,032` reused = `99.78%`, `34` output):** `0` `kv_without_state` (`state_source = memory`), **`0` `capture_cuts`**, `TTFT = 572.3 ms`, **`31.58 tok/s`** native decode.

### Full 5-Workload Benchmark (2026-12-05, Port 1236, `3456M / 106.5M / 8G`, Commit `2c5a05b3`)
Same `3456M` expert / `106.5 MiB` PLE / `8G` SSD cache defaults (`build_id = src-4b17678f...`, `maximum_context_tokens = 311,234`, `deficit_bytes = 0`), temp cache dir, `temperature = 0`, and `reasoning_effort = none`. All 5 turns completed with `memory_pressure = warning`, `thermal_state = nominal`, and **`kv_without_state = 0`**:

| Workload | Input tok | Reused tok | New PP tok | PP tok/s | Decode tok/s | TTFT s | Prefill loads | Prefill GiB | Decode hit % | Expert MB/out tok | `capture_cuts` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Smoke cold | 723 | 0 | 723 | **358.1** | **27.0** | 2.09 | 40 | 11.12 | 77.0% | 152.5 | 0 |
| Smoke replay | 723 | 704 | 19 | 43.3 | **32.7** | **0.44** | 40 | 2.54 | 79.9% | 124.1 | 0 |
| **30K cold** | 29,825 | 0 | 29,825 | **997.5** | **29.5** | **30.11** | 160 | 45.52 | 70.5% | 148.8 | 0 |
| **60K follow-up** | 59,610 | 29,792 | 29,818 | **861.7** | **30.6** | **34.72** | 200 | 49.36 | 69.1% | 145.5 | 1 |
| **60K warm turn** | 60,144 | 60,096 | 48 | 64.1 | **27.5** | **0.76** | 40 | 3.15 | 68.3% | 165.0 | 0 |
