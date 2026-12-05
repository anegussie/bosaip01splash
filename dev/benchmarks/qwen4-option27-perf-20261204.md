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
