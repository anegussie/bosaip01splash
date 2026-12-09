# Performance Optimizations — Last 30 Hours (2026-11-27)

- **Branch:** `option20-best-pp-20261106` (`2954b477`..`3779ad89`, **25 commits**, `2026-11-27 10:21` – `23:26 EST`)
- **Hardware:** Apple M5 (8-core GPU, GPU family 10, 16 GiB unified memory, macOS 27.2.1)
- **Target Profile (Option 21):** `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0` + local `DFlash2` BF16 draft (`10.8G` Metal cap, `4384M` `--expert-memory` = 2,983–3,069 / 24,576 resident experts, `2048`-token prefill chunks, `int8` KV, `bf16` GDN state)

---

## 1. Current Performance Snapshot (`3779ad89`)

Measured via quiet-GPU `decode-profile` (`2048`-token prompt, `B1` speculative decode):

| Metric | Cool GPU (`3779ad89`) | Warm GPU (8-cycle run) | Notes |
|---|---:|---:|---|
| **PP (fused, incl. SSD streaming)** | **506.9 tok/s** (`4040.6 ms`) | **489.2 tok/s** (`4186.7 ms`) | Best cool run (`08a1a5a2`): **511.0 tok/s** (`4008.0 ms`) |
| **PP (GPU compute only)** | **635.1 tok/s** (`3224.6 ms`) | **558.9 tok/s** (`3664.1 ms`) | Up from `605.0 tok/s` (`3385.0 ms`) at `2a24f94a` (**+5.0%**) |
| **TPS (`B1` decode, wall)** | **31.05 tok/s** (`32.21 ms/tok`) | **20.56 tok/s** (`48.64 ms/tok`) | `2.75` vs `2.25` draft tok/cycle (`829` vs `940 MiB/cycle` SSD reads) |
| **Decode GPU compute / cycle** | **71.91 ms** | **71.78 ms** | `moe_expert_load`: `7.84–7.90 ms` (`62.7–63.2 GB/s` native in `repack`) |

---

## 2. Changes by Subsystem

### A. MoE INT8 Prefill, Fusion & Glue Kernels
- **`2954b477`** — Added `Q2_0` INT8 prefill support (`prefill_int8_accum<2>` in `gguf_prefill_int8_tile.h`, `gguf_prefill_int8_q20_*`, `moe_expert_int8_q20_*`).
- **`9f265b5f`** — Enabled streamed `Q2_0` INT8 MoE passes (`moeInt8RoutedExperts`) so streamed blocks run `MOE_TILES_LOADED` on INT8 even when shared experts use a different format.
- **`68cdcb62`** — Lowered `Q2_0` MoE INT8 prefill activation threshold from 6 to 2 routes/expert.
- **`786e5956`** — Specialized `prefill_int8_accum` for `<=16`-row tiles (`-7.6%` to `-28.8%` on small expert tiles).
- **`4b6e7802`** — Fused `moe_expert_int8_*_gate` and `up` into a single `moe_expert_int8_*_gate_up` dispatch.
- **`2637aea8`** — Multiple MoE glue & router optimizations:
  - Vectorized `moe_combine` (`bfloat4`, 64-thread TG, 4-way unrolled route loads; `-25.1%` prefill `1.397 -> 1.046 ms`, `-31%` to `-37%` decode).
  - Coalesced `moe_gather_int8` scale writes by simdgroup, cached `src_rows[32]` in TG memory, added tile-range filtering.
  - Filtered `moe_gather_rows` to `MOE_TILES_RESIDENT` on streamed INT8 prefill (~85% less work) and cached `src_rows[64]` in TG memory.
  - Added 2-part (`hi + mid`) neural-accelerator router GEMM (`gguf_float_na2_*`, `-18.3%` to `-19.3%` router time).
  - Hoisted clamped row pointers in `prefill_int8_accum<2>` and vectorized `<=16`-row tiles to `uint4` activation loads (`-6%` to `-9.4%` at 256–768 rows).
- **`2a24f94a`** — Upgraded `moe_expert_int8_gate_up` to a 64-col / 4-simdgroup (128-thread) tile with 4 KiB `park[32][64]`, fusing INT8 quantization directly into `expertIntermediate` (`codes` + `scales`), eliminating the separate `gguf_prefill_int8_quantize` dispatch and `28.8 MB/layer` BF16 round-trip (`-3.1%` to `-5.0%` MoE prefill).
- **`dd370025`** — Split `MoeTileCount` resident tiles into `MOE_TILES_RESIDENT_ROUTED` and `MOE_TILES_SHARED`, added indirect dispatch grids for `MOE_TILES_SHARED` and all `moe_expert_int8_*` passes, and routed resident `Q2_0` experts through `addInt8Experts` (quantizing input rows once and reusing `inputCodes`/`inputScales` in `addRouted`):
  - MoE compute + gather: `884.12 -> 802.17 ms` (**`-81.95 ms`**, **`-9.3%`**).
  - Prefill separate dispatches: `3331.12 -> 3265.07 ms` (**`-66.05 ms`**).

### B. Dense INT8 Prefill & Activation Quantization
- **`eccb529e`** — Added 128-row × 64-col double-buffered threadgroup-staged INT8 prefill kernels for `Q3_K` (`-12.8%`) and `IQ4_XS` (`-11.1%`).
- **`3779ad89`** — Vectorized `gguf_prefill_int8_quantize` and `moe_expert_int8_gate_up`'s fused epilogue with 32 coalesced `bfloat2` loads, a single `simd_shuffle_xor(p16, 8)` register transpose, and 16 coalesced `uint` code stores per 64-element group (bit-for-bit identical):
  - `gguf_prefill_int8_quantize`: `117.46 -> 109.08 ms` (**`-8.38 ms`**, **`-7.1%`**).
  - `moe_expert_int8_q20_gate_up`: `444.37 -> 440.44 ms` (**`-3.93 ms`**).
  - Prefill separate dispatches: `3264.01 -> 3224.61 ms` (**`-39.4 ms`**).

### C. Expert Streaming, Repack (`moe_expert_load`) & Adaptive Read-Ahead
- **`90c2505c`**, **`86641cc0`**, **`27bc1240`**, **`fced76b0`**, **`ff8321c3`**, **`786e5956`** — Sized `ExpertStore` staging by lanes (`-225 MiB`), switched to 2-chunk prefill groups, raised `kLongChunkRoutes` to 6, treated all prefill expert loads (`> cycleRows`) as ARC scans to protect hot decode experts, and tightened decode read-ahead cutoffs.
- **`128565cd`** — Added adaptive per-layer decode read-ahead precision gating in `ExpertStore`.
- **`2637aea8`** — Tuned `ExpertStore` adaptive decode read-ahead (`kDecodeAheadReaders = 8`, `256 KiB` pieces, `<0.35` EWMA skip with 1-in-16 probe, row-scaled weight floor `min(0.028, 0.11 / rows)`, `massShare <= 0.78`) and prefill read-ahead (`14` readers, `512 KiB` pieces): lifted live decode read-ahead precision from `70.3%` to `75.2%` and cut max host `work_ms` from `42.6 -> 13.85 ms`.
- **`2a24f94a`** — Set prefill `roundPlaces` to `3/4` of staging (`192/256` places) to keep `64` places free for inter-round read-ahead overlap.
- **`07d7b227`** — Added a threadgroup-staged `Q2_0` fast path in `moe_expert_load` (`32` rows × up to `16` blocks in `9.1 KiB` TG memory = 3 TGs/core, `73`-uint stride for zero bank conflicts, coalesced `uint4` loads including flat contiguous `uint4` for single-span `down`):
  - `gguf-moe-benchmark repack` (`flash-next Q2_0`): **`-10.2%` to `-18.5%`** (`62.7–63.3 GB/s` native / ~84% of M5 DRAM peak, bytewise exact).
  - Prefill `moe_expert_load`: `338.05 -> 293.03 ms` (**`-45.0 ms`**, **`-13.3%`**).
  - Decode `moe_expert_load`: `9.14 -> 7.84 ms` (**`-1.30 ms`**, **`-14.3%`**).

### D. Sparse Attention (QSA), Block Indexer, GDN Scan & HyperConnection
- **`2954b477`** & **`0f0e300b`** — Optimized `block_indexer_score` with `16x64` tiles and device-memory queries (`-40%`).
- **`8edbc43c`** — Optimized sparse QSA attention with 2-part tiles, block skipping, and INT8 queries.
- **`ff8321c3`** — Halved QSA prefill score batch (`-7 MiB` scratch).
- **`6e18c7af`** — Optimized `prefill_gdn_scan_*` with 2-row-per-thread interleaving and coalesced `bfloat4` output staging.
- **`08a1a5a2`** — Vectorized `hyper_connection_norm_{loaded,quarters}` (`float2`/`bfloat2`, `#pragma clang fp reassociate(off)` for bit-for-bit parity; `qwen4-kernels PASS`) and `hyper_connection_mix` (64 threads/TG, `bfloat4`):
  - `hyper_connection_norm_loaded`: `116.54 -> 109.44 ms` (**`-7.10 ms`**, **`-6.1%`**).
  - `hyper_connection_mix`: `76.58 -> 75.28 ms` (**`-1.30 ms`**, **`-1.7%`**).
  - Prefill fused total: `4051.11 -> 4008.00 ms` (**`-43.1 ms`**).

### E. Memory Arena Aliasing & Headroom (Expanded Resident Expert Budget)
- **`2954b477`**, **`9f265b5f`**, **`90c2505c`**, **`86641cc0`**, **`27bc1240`** — Freed **>600 MiB** of Metal scratch via phase aliasing in `TargetArena` (`-316 MiB`), `ExpertStore` lane-based staging (`-225 MiB`), `PrefillArena` `Context*` aliasing (`-28` to `-48 MiB`), `GdnOutput`/`AttentionOutput` aliasing, and INT8 MoE scratch aliasing with `groupedInput`.
- **`af4acc29`** / **`5fdfb4a6`** — Tested aliasing `expertOutput` with `groupedInput` (`-94.6 MiB`), then reverted cleanly in `5fdfb4a6` because streamed `MOE_TILES_RESIDENT` and `MOE_TILES_LOADED` overlap their lifetimes.

---

## 3. Chronological Commit Log (All 25 Commits)

| # | Hash | Time (EST) | Summary |
|---:|---|---|---|
| 1 | `2954b477` | 10:21 | Optimize Option 21 memory headroom, QSA indexer scoring, and `Q2_0` INT8 prefill |
| 2 | `9ac9caa0` | 10:32 | Document Option 21 +8 GiB and +16 GiB RAM scaling estimates |
| 3 | `9f265b5f` | 10:52 | Enable streamed `Q2_0` INT8 MoE passes and alias INT8 MoE scratch in `TargetArena` |
| 4 | `06b5276a` | 10:54 | Add Option 21 optimization session summary (2026-11-27) |
| 5 | `68cdcb62` | 11:19 | Lower `Q2_0` MoE int8 prefill activation threshold to 2 routes/expert |
| 6 | `90c2505c` | 11:36 | Alias `TargetArena` phases (`-316 MiB`), size `ExpertStore` staging by lanes (`-225 MiB`), trim decode read-ahead tail |
| 7 | `86641cc0` | 11:55 | Use 2-chunk prefill groups, alias `GdnOutput`/`AttentionOutput`, tune `ExpertStore` staging/read-ahead |
| 8 | `27bc1240` | 12:08 | Alias `PrefillArena` `Context*` with `TargetArena` phase scratch (`-28` to `-48 MiB`), raise `kLongChunkRoutes` to 6 |
| 9 | `fced76b0` | 12:20 | Treat all prefill expert loads (`> cycleRows`) as ARC scans in `ExpertStore` |
| 10 | `af4acc29` | 12:36 | Alias MoE `expertOutput` with `groupedInput` in `TargetArena` (`-94.6 MiB`) |
| 11 | `eccb529e` | 13:02 | Add 128-row threadgroup-staged INT8 prefill kernels for `Q3_K` (`-12.8%`) and `IQ4_XS` (`-11.1%`) |
| 12 | `5fdfb4a6` | 13:07 | Revert `expertOutput`/`groupedInput` aliasing (streamed resident/loaded overlap) |
| 13 | `8edbc43c` | 14:40 | Optimize sparse QSA attention with 2-part tiles, block skipping, and INT8 queries |
| 14 | `0f0e300b` | 15:04 | Optimize `block_indexer_score` with 16x64 tile and device-memory queries (`-40%`) |
| 15 | `ff8321c3` | 15:13 | Halve QSA prefill score batch (`-7 MiB`) and tighten decode read-ahead cutoff to 0.78 |
| 16 | `6e18c7af` | 15:59 | Optimize GDN prefill scan with 2-row-per-thread interleaving and coalesced output staging |
| 17 | `786e5956` | 16:50 | Optimize INT8 MoE prefill for `<=16`-row tiles (`-7.6%` to `-28.8%`) and tighten `ExpertStore` read-ahead |
| 18 | `4b6e7802` | 17:15 | Fuse INT8 MoE prefill gate and up passes into one dispatch (`moe_expert_int8_*_gate_up`) |
| 19 | `128565cd` | 17:29 | Add adaptive per-layer decode read-ahead precision gating in `ExpertStore` |
| 20 | `2637aea8` | 21:25 | Optimize MoE prefill glue/router/int8 kernels and `ExpertStore` read-ahead/staging |
| 21 | `2a24f94a` | 22:08 | Fuse INT8 quantization into `moe_expert_int8_gate_up` and use 3/4-staging prefill rounds |
| 22 | `07d7b227` | 22:18 | Stage `Q2_0` `moe_expert_load` through threadgroup memory with coalesced `uint4` loads |
| 23 | `dd370025` | 22:45 | Run resident `Q2_0` experts on INT8 prefill path with indirect grids |
| 24 | `08a1a5a2` | 23:07 | Vectorize `hyper_connection_norm` (`float2`/`bfloat2`) and `hyper_connection_mix` (`bfloat4`) |
| 25 | `3779ad89` | 23:26 | Vectorize INT8 activation quantization with `bfloat2` loads and coalesced `uint` code stores |

---

## 4. Evaluated & Reverted Experiments (Do Not Repeat)

| Experiment | Outcome | Reason |
|---|---|---|
| `Q4_K` INT8 prefill (`gguf_prefill_int8_q4k_a`) | `13.57–21.11 ms` vs `9.78 ms` BF16 `prefill128` | Per-32-group `-dmin * mn` offset requires extra `sum_qa` reduction + 2nd FMA per element, hitting register/occupancy cliff |
| Padded stage stride (`KS + 4`) in `gguf_staged_tile.h` | `-1.5%` on dense `m16`, hung `moe_gguf` `m64` | Broke `moe_gguf.metal` `kStagedSimdgroupStage` `park` aliasing |
| 16-row/TG grid flip in `gguf_prefill_int8_quantize` | `+71.8 ms` (`117.5 -> 189.3 ms`) | Destroyed row-sequential DRAM locality on `input` and `codes` |
| 64-thread `float4` `hyper_connection_combine` | `+1.77 ms` (`131.6 -> 133.3 ms`) | Already at ~85% DRAM peak at 256 threads/TG |
| `MOE_COLUMN_ROWS = 4u` | `+20%` to `+27%` decode regression | Register pressure in `column_dot` |
| `uint4` activation loads on `>16`-row `prefill_int8_accum<2>` | `+5%` at 2048 rows | 16 live registers alongside `cf[2][16]` |
| `half4` `select` `Q2_0` dequant in `gguf_staged.h` | `+11%` to `+22%` slower | Slower than magic-mantissa `| 0x64006400u` on M5 |
| Unfused `gate`+`up` hybrid cutoff at 2048 rows | `19.85 ms` vs `19.27 ms` fused | Fused `moe_expert_int8_q20_gate_up` wins at every row count (`64–2048`) |
| Full-staging (`roundPlaces = places.count`) prefill | Dropped prefill read-ahead coverage `59% -> 40–46%` | Left 0 free places for inter-round overlap; replaced with `3/4` staging (`2a24f94a`) |

---

## 5. Detailed Performance Test Results (`3779ad89`)

### A. Commit-by-Commit Quiet-GPU Progression (Qwen3.8-Flash-Next Q2_0, `2048`-Token Prefill)

| Commit | Change | Prefill Fused (ms) | Fused PP (tok/s) | Prefill GPU-Only (ms) | GPU-Only PP (tok/s) | Key Kernel Delta |
|---|---|---:|---:|---:|---:|---|
| `2a24f94a` | Fused `moe_expert_int8_gate_up` + `3/4` staging | `4126.70` | `496.3` | `3385.03` | `605.0` | Baseline for quiet-GPU `decode-profile` series |
| `07d7b227` | `Q2_0` TG-staged `uint4` `moe_expert_load` | `4070.66` | `503.1` | `3331.12` | `614.8` | `moe_expert_load`: `338.05 -> 293.03 ms` (`-13.3%`), decode `9.14 -> 7.84 ms` (`-14.3%`) |
| `dd370025` | Resident `Q2_0` INT8 MoE + indirect grids | `4051.11` | `505.5` | `3265.07` | `627.2` | MoE compute + gather: `884.12 -> 802.17 ms` (`-81.95 ms`, `-9.3%`) |
| `08a1a5a2` | Vectorized `hyper_connection_{norm,mix}` | **`4008.00`** | **`511.0`** | `3264.01` | `627.4` | `norm_loaded`: `116.54 -> 109.44 ms` (`-6.1%`), `mix`: `76.58 -> 75.28 ms` (`-1.7%`) |
| `3779ad89` | Vectorized `gguf_prefill_int8_quantize` + `moe_int8` epilogue | `4040.60` | `506.9` | **`3224.61`** | **`635.1`** | `int8_quantize`: `117.46 -> 109.08 ms` (`-7.1%`), `gate_up`: `444.37 -> 440.44 ms` |

### B. Full `decode-profile` Kernel Breakdown (`3779ad89`, Cool GPU)

Command:
```bash
./build/engine-tests/decode-profile build/splash.metallib \
  /Users/mymac/splash/splash/install/models/.selections/be19a0828c0f96ac1e4ea064e868e18642917d41b5063d625fb3899718685cab \
  --prompt-tokens 2048 --cycles 4 --widths 1 --kv-format int8 --state-format bf16 \
  --expert-memory 4384M --ple-memory 64M
```

#### Prefill (`2048` rows — `4040.60 ms` fused / `506.9 tok/s`, `3224.61 ms` separate / `635.1 tok/s`)
| Kernel | Calls | GPU ms | Share |
|---|---:|---:|---:|
| `moe_expert_int8_q20_gate_up` | 96 | 440.441 | 13.7% |
| `gguf_prefill_int8_q3k_a` | 46 | 315.883 | 9.8% |
| `moe_expert_load` | 144 | 291.621 | 9.0% |
| `prefill_gdn_scan_bf16_state` | 36 | 242.154 | 7.5% |
| `moe_expert_int8_q20_down` | 96 | 222.961 | 6.9% |
| `gguf_prefill_int8_iq4xs_a` | 36 | 201.823 | 6.3% |
| `gguf_prefill_int8_q80_a` | 194 | 200.715 | 6.2% |
| `gguf_prefill_q4k_a` | 26 | 144.829 | 4.5% |
| `hyper_connection_combine` | 96 | 131.868 | 4.1% |
| `gguf_prefill_int8_quantize` | 295 | 109.077 | 3.4% |
| `hyper_connection_norm_loaded` | 97 | 108.361 | 3.4% |
| `attention_q8q_sparse_kv2_g12` | 12 | 85.225 | 2.6% |
| `gguf_prefill_iq4xs_a` | 8 | 76.165 | 2.4% |
| `hyper_connection_mix` | 97 | 74.729 | 2.3% |
| `gguf_prefill_q3k_a` | 9 | 60.815 | 1.9% |
| `moe_combine` | 48 | 53.103 | 1.6% |
| `gguf_float_na_bf16_f32` | 60 | 52.523 | 1.6% |
| `moe_expert_gguf_m32_gate_up_mixed` | 34 | 47.029 | 1.5% |
| `gguf_prefill_q5k_a` | 11 | 43.810 | 1.4% |
| `gguf_prefill_q6k_a` | 10 | 37.517 | 1.2% |
| `moe_gather_int8` | 96 | 32.229 | 1.0% |
| `attention_sparse_reduce_kv2_g12` | 12 | 28.888 | 0.9% |

#### Decode (`B1` speculative verify — `31.05 tok/s` cool 4-cycle / `20.56 tok/s` warm 8-cycle, `71.78–71.91 ms` GPU compute/cycle)
| Kernel | Calls | GPU ms | Share |
|---|---:|---:|---:|
| `gguf_decode_fused_m16` | 48 | 10.712 | 14.9% |
| `moe_expert_gguf_m8_gate_up_mixed` | 68 | 10.404 | 14.5% |
| `moe_expert_load` | 48 | 7.896 | 11.0% |
| `moe_expert_gguf_m8_down` | 96 | 7.036 | 9.8% |
| `gguf_decode_q5k_m8_a_f32` *(lm_head)* | 3 | 5.662 | 7.9% |
| `moe_expert_gguf_m8_gate_up` | 28 | 3.994 | 5.6% |
| `gguf_decode_sg_q80_l1_a` | 97 | 3.547 | 4.9% |
| `gguf_decode_q80_m8_a` | 97 | 3.195 | 4.5% |
| `gguf_float_bf16_f32` | 107 | 2.653 | 3.7% |
| `gguf_decode_iq4xs_m8_a` | 17 | 1.844 | 2.6% |
| `verify_gdn_fused_p16512_f32_bf16_state` | 36 | 1.694 | 2.4% |
| `gguf_decode_q4k_m8_a` | 15 | 1.482 | 2.1% |

### C. Microbenchmark Results (`3779ad89`)

#### `gguf-moe-benchmark repack` (`flash-next q20/q20/q20`, `1.38 MB/expert`, 15 rounds, bytewise exact)
| Jobs | Baseline (`2a24f94a`) | Optimized (`3779ad89`) | Native Bandwidth | Speedup |
|---:|---:|---:|---:|---:|
| 1 | `0.0323 ms` (`42.7 GB/s`) | `0.0283–0.0328 ms` | `42.2–48.8 GB/s` | up to `-12.4%` |
| 2 | `0.0562 ms` (`49.2 GB/s`) | `0.0458–0.0556 ms` | `49.8–60.4 GB/s` | up to `-18.5%` |
| 4 | `0.0986 ms` (`56.1 GB/s`) | `0.0882 ms` | **`62.7 GB/s`** | **`-10.5%`** |
| 8 | `0.1945 ms` (`56.9 GB/s`) | `0.1749 ms` | **`63.2 GB/s`** | **`-10.1%`** |
| 32 | `0.8044 ms` (`55.0 GB/s`) | `0.7059 ms` | **`62.7 GB/s`** (~84% M5 DRAM peak) | **`-12.2%`** |

#### `gguf-projection-benchmark` (`10240 x 2560`, `2048`-row prefill)
| Format | BF16 `prefill128` | INT8 `prefill int8*` | INT8 `codes` only | Speedup |
|---|---:|---:|---:|---:|
| `q3k` | `10.45 ms` | **`9.28 ms`** | `9.09 ms` | **`-11.2%`** |
| `iq4xs` | `10.72 ms` | **`9.64 ms`** | `9.46 ms` | **`-10.0%`** |
| `q80` | `11.31 ms` | **`9.64 ms`** | `9.51 ms` | **`-14.8%`** |
| `q4k` | **`9.78 ms`** | *(reverted — BF16 faster)* | — | — |

---

## 7. 2026-11-28 Follow-Up (`40dde1cc`..`1906b828`): Cold-SSD Overlap, Mixed-Format INT8, 2-Round Prefill & Hardware Ceiling Proof

### Commits Added (`7` commits above `5371175e`)
1. **`40dde1cc`** — Coalesced up to `8` consecutive experts (`kPrefillAheadMaxCoalesce = 8`, `225` exact 16 KiB pages for `Q2_0`) in `ExpertStore::Impl::startAhead()`, reserving all `group.count` places when routed and crediting `group.count` in `countAhead`.
2. **`511d3add`** — Switched `readBlockAhead` host step in `ExpertStore.cpp` from `HostStepGpu::Idle` to `HostStepGpu::Awake`, eliminating 47 GPU sleep/wake transitions per prefill chunk (`-82.2 ms` fused-minus-separate overhead: `1023.1 -> 940.9 ms`).
3. **`c11492bb`** — Raised `kPrefillAheadPieceBytes` from `512 KiB` to `1536 KiB` (`1.5 MiB`) so each coalesced 8-expert `Q2_0` projection (`1.17 MiB`) issues as a single `pread()`, cutting prefill read-ahead syscalls by `3x` (`288 -> 96` per block).
4. **`9a93d1b1`** — Enabled mixed-format INT8 prefill for fused projections (`KernelSelection.cpp`, `LinearGguf.cpp`), moving 19 remaining `IQ4_XS` (`76.6 ms`), `Q3_K` (`61.0 ms`), and `Q2_0` (`23.0 ms`) segments off BF16 `prefill128` onto `gguf_prefill_int8_*` (`-22.45 ms` net on moved kernels; new GPU-only prefill record `3216.18 ms` / `636.8 tok/s`).
5. **`c11671bf`** — Restored full 32-row expert staging (`240 -> 320` places, `+80` prefetched experts/block for `+41 MiB` on `Q2_0`) for single-lane live runtimes (`RuntimeResources.mm`) and tightened decode read-ahead gating (`massShare <= 0.74`, `minShare = min(0.032, 0.125 / rows)` in `ExpertStore.cpp`): `-6.8 MiB/cycle` decode SSD reads, GPU-only prefill **`3206.88 ms`** (**`638.6 tok/s`**).
6. **`e9601952`** — Raised `roundPlaces` (`ExpertStore.cpp:351`) from `3/4` (`240/320`) to `4/5` (`256/320`), dropping prefill from 3 rounds to **2 rounds/block** (`-48` empty 3rd-round host steps & `-48` `moe_expert_load` dispatches/chunk, `-22.3 ms` fused prefill `4177.98 -> 4155.66 ms` / `492.8 tok/s`, `-24.9 ms` host overhead `971.1 -> 946.2 ms`, bit-for-bit identical digest `5fb98280a2e86f73`).
7. **`1906b828` / `f2e1e609`** — Published full 48-hour architecture & profiling report at [`docs/option21-performance-architecture-20261128.md`](../../docs/option21-performance-architecture-20261128.md).
8. **`6367110b`** — Multi-chunk Round-0/Round-1 MoE overlap (`ExpertStore`, `MoE`, `QwenTarget`) + `decode-profile` grouped prefill: for multi-chunk prefill groups (`parts.size() >= 2`, i.e., live 4096-token groups), overlapped `steps[0]`'s Round-0 MoE compute beside Round-1 SSD reads (`7061.46 -> 6793.60 ms`, `-268 ms` / `-3.8%`, `580.1 -> 602.9 tok/s`).
9. **`ad61b5af`** — Dual-step Round-0/Round-1 overlap + `HostStepGpu::Awake` (`moe_combine_split`, `ExpertStore`, `MoE`, `QwenTarget`): switched multi-chunk prefill loads to `HostStepGpu::Awake` (`-79 ms`: `6793.6 -> 6714.4 ms`) and added a 20 MiB private FP32 `moe_combine_split` two-phase combine so `steps[0]` frees `expertOutput` inside Round 1's `beside`, allowing `steps[1]`'s `addResident` + Round-0 MoE compute to ALSO run beside Round-1 SSD reads (`-140 ms` more). Total 4096-token grouped prefill improved from **`7061.46 ms` (`580.1 tok/s`)** to **`6574.76–6607.92 ms` (`619.9–623.0 tok/s`, `-487 ms` / `-6.9%`, within `350 ms` of pure GPU compute `6224 ms`)**, with bit-for-bit identical digests (`5e31f76e1db4a5f7` on 4096, `5fb98280a2e86f73` on 2048).

### Decode Speculative Verification Audit (`ad61b5af`, 16 cycles, 2048 prompt)
- Audited `VerifyBudget` / `StepCosts` and swept fixed `--lane-rows 3, 4, 5, 6, 8` vs default `auto` adaptive `floor`:
  - **`auto` (adaptive `floor` `0.34 -> 0.72`):** `98.5 ms/cycle`, `840` routed, `226` misses (`371 MiB`), `2.06 tok/cycle` → **`47.95 ms/tok` (`20.85 tok/s`)**.
  - Fixed `--lane-rows`: `3` (`51.91 ms/tok`), `4` (`48.25 ms/tok`), `5` (`61.55 ms/tok`), `6` (`55.01 ms/tok`), `8` (`57.80 ms/tok`, `585` misses / `857 MiB`).
  - Confirmed `VerifyBudget`'s online streamed-expert `floor` already beats every fixed verify-row count with near-100% row retention.

### Tested & Reverted
- `Q8_0` 128-row TG-staged INT8 prefill (`+7.9%` relative regression on small-`N` dispatches).
- `prefill_gdn_scan` register-reduction rewrite (`+0.5%`, within noise — bound by `simd_shuffle_xor` dependency chain).
- `Q3_K` / `IQ4_XS` row-pointer hoisting + `uint2` activation loads (`+0.8 ms` / `+2.6 ms` register pressure).
- `ExpertStore` `320 -> 384` staging places (`+197.6 ms` fused prefill `4155.7 -> 4353.3 ms`; evicted 68 resident slots `2983 -> 2915`, decode misses `524 -> 529`).
- Chunked Parallel WY GDN Prefill (`4` variants: single-pass `C=16`, 2-pass `C=32` `Rows=32/64`, 128/256 threads): `311.2–1309 ms` vs `242.0 ms` scan (exact digest `5fb98280a2e86f73`; M5 BF16 `matmul2d` ~3× FP32 scalar ALU cannot amortize WY's 2× FLOPs and `~4.3 GB` extra DRAM traffic).
- Round-0 MoE GPU compute overlapped beside Round-1 SSD reads (36 KiB `splitTiles`/`splitTileCount` partition, zero kernel changes): `4159.47 ms` vs `4155.66 ms` (`+3.8 ms` flat, exact digest `5fb98280a2e86f73`). Proved 2048-row prefill is **100% NVMe SSD-bandwidth-saturated** (`~21,600` misses × `1.38 MB` ≈ `29.9 GB / 4.155 s ≈ 7.19 GB/s` sustained `F_NOCACHE`): hiding `~9.5 ms/layer` of Round-1 reads shortened `readBlockAhead(L+1)` by `~9.5 ms/layer`, conserving total SSD time.

### Verified Live Server Progression (`memory=warning`, `thermal=fair`, `0` Errors / `0` KV Spills)
| Live Run | Commit | 5-min `[PERF]` PP | 10-min `[PERF]` PP | Peak Live PP (`~9.9K` new @ `14.2K` ctx) | Per-req PP (`new >= 2K`) | `[PERF]` TPS |
|---|---|---:|---:|---:|---:|---:|
| `20261127-234027` | `3779ad89` | `260.9 tok/s` | `270.7 tok/s` | `437.1 tok/s` | `265.4` avg / `261.6` med | `15.6 tok/s` (`15.1–17.0`) |
| `20261128-003020` | `c11492bb` | `292.1 tok/s` | — | `425.0 tok/s` | `345.0` avg | `16.7 tok/s` |
| `20261128-004906` | `9a93d1b1` | `294.9 tok/s` | `278.5 tok/s` | `426.9 tok/s` (`23.2s` TTFT) | `296.6` avg / `277.1` med | `16.8 tok/s` (`16.6–16.9`) |
| **`20261128-010948`** | **`c11671bf`** | **`316.7 tok/s`** (`+21.4%`) | **`303.1 tok/s`** (`+12.0%`) | **`454.8 tok/s`** (`21.9s` TTFT) | **`362.9` avg / `356.2` med** | **`16.3–17.6 tok/s`** |
| `20261128-012917` | `e9601952` | `289.7 tok/s` *(2.2× load: 49.3K tok)* | — | `450.5 tok/s` | `work_ms/load 15.7 ms`, `2.06` steps/load | decode read-ahead precision **`74.7%`** |
| **`20261128-194455`** | **`ad61b5af`** | **`414.8 tok/s`** (`+59.0%`) | **`395.8 tok/s`** (`+46.2%`) | **`507.7 tok/s`** (`20.2s` TTFT @ `10.2K` new) | `365.6 tok/s` 25-min avg (up to `110K` ctx) | **`15.4–17.6 tok/s`** (`71.2%` prec, `0` spills) |

### Live-Log-Driven Experiment (`c641997b`, Reverted After `202209.log`)
- Tested `kLongChunkRoutes: 8 -> 2` and `massShare: 0.74 -> 0.84` on live `202209.log`. Under real Zipf-skewed routing, `228–307`-token turns only routed ~250–300 experts, so blind `readBlockAhead` wasted ~33% of prefill SSD bandwidth (`ahead` precision dropped `85.3% -> 66.6%`), regressing `228–307`-token TTFT from `3.0–3.1 s` to `4.3–4.4 s` and lowering 5-min `[PERF]` PP to `235.5 tok/s`. Reverted cleanly back to `ad61b5af` (`kLongChunkRoutes = 8`, `massShare <= 0.74`).

- Live `/status` (`c11671bf`): `staging_bytes = 450 MiB` (`320` places), `2,983 / 24,576` resident experts, prefill `work_ms p50 = 0.008 ms`, `resume_ms p50 = 0.256 ms`, decode `hit_rate = 62.5%`, decode read-ahead precision **`72.5%`**, `work_ms p50 = 1.024 ms` / `p95 = 8.192 ms`.

---

## 8. 2026-11-29 Follow-Up (`47fa59f7`..`69bda626`): Decode TPS, Q8_0 DFlash2 Codebooks & Prefill Write-Behind Pause

### Verified Commits Added (`3` commits above `d8b36f8a`)
1. **`47fa59f7`** — Raised decode read-ahead piece size (`256 KiB -> 512 KiB`) and reader count (`8 -> 12`) in `ExpertStore.cpp`, and updated `SlotRecycler` (`SlotRecycler.{hpp,cpp}`) to recycle dead prefill-scan slots (`scan_ == 1`) before evicting hot `Frequent` (`T2`) decode experts:
   - B1 decode (`4384M`, 16 cycles): `105.46 ms` mean (`19.48 tok/s`) → **`99.33 ms` mean (`20.69 tok/s`, `+6.2%`)**, read-ahead experts/cycle `123.2 -> 132.8–134.0`, exact digest `8b43f187f695db3d`.
   - Live (`133709.log`): decode cycle latency dropped `221.0–221.4 ms -> 205.5 ms` med (`-7.2%`) at identical `3.30 tok/cycle` acceptance.
2. **`0994ad0e`** — Quantized DFlash2's two BF16 selector codebooks (`predecessor_codebook`, `successor_codebook`, `242.50 MiB`) to `Q8_0` (`128.83 MiB`, `draft_select_edges_q80` in `sampling.metal`), reclaiming **`+113.67 MiB`** of resident Metal RAM directly for `--expert-memory` (`4784M -> 4896M` at `98,289` context under `10.8G`, `3,356 / 24,576` = `13.7%` resident experts):
   - `draft_selector_metal_test: PASS`, **100% bit-exact** output digest `8b43f187f695db3d` and identical `2.06 tok/cycle` acceptance.
   - B1 decode (`4896M`, 16 cycles): **`92.72–94.36 ms` mean / `88.54–93.25 ms` med (`45.13–45.94 ms/tok` = `21.77–22.16 tok/s`, `+11.8%–13.8%` vs `ad61b5af`)**, misses `225.6 -> 197.9–203.1`, SSD read `377.8 -> 339.3–342.9 MiB/cycle`, `2048`-tok cold prefill `4,111–4,119 ms` (`497–498 tok/s`), `4096`-tok grouped prefill `6,335 ms` (`646.6 tok/s`).
3. **`69bda626`** — Paused speculative persistent-cache `WriteBehind` SSD writes (`copyDemandBytes() == 0`) in `Engine.cpp` while any prefill is active on streamed-expert models (`streamsWeights == true`), keeping memory-pressure eviction immediate (`engine: 488 passed, 0 failed`; `engine-sim: 8 passed, 0 failed`):
   - Live HTTP benchmark (`thermal=nominal`): `cold-4096` **`575.2 tok/s`** (`6.84 s`), `cold-8192` **`519.4 tok/s`** (`14.99 s`), `139–141 ms/cycle` (`17.7–18.0 tok/s` at `2.5 tok/cycle`).
   - Live Pi sessions (`153819.log` + `160733.log`, `thermal=fair`, `0` errors): **`468.9–471.4 tok/s`** on `46K–56K` cold prompts (**`+52%`** vs `306–310 tok/s` prior), **`430.4–431.9 tok/s`** 5-min `[PERF]` PP, **`198.3–198.8 ms/cycle`** median decode latency (**`-10.4%`** vs `221 ms/cycle` prior), `15.5–16.0 tok/s` `[PERF]` TPS (peak `21.8 tok/s`).

### Cold HTTP requests during a Pi session

The November 29 replay used the same Option 21 serving profile as the idle reference (`69bda626`, 4,896 MiB expert budget, 98,289-token server context, one active request). Each prompt had zero reported cache hits and generated 256 tokens. Both runs reported 32 deduplicated tokens on each larger prompt. PP below uses the full input token count divided by the server's own prefill time. Decode TPS comes from the server completion record.

| Input tokens | Loaded request | Client TTFT, loaded (s) | Other requests' decode + prefill before first token (s) | Own prefill, idle → loaded (s) | PP, idle → loaded (tok/s) | Decode, idle → loaded (tok/s) | Accepted tok/cycle, idle → loaded |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 544 | 27 | 60.64 | 55.52 + 0.00 | 4.29 → 5.01 | 126.8 → 108.6 | 18.0 → 14.2 | 2.5 → 2.6 |
| 3,935 | 29 | 22.79 | 6.90 + 4.77 | 6.84 → 10.92 | 575.2 → 360.2 | 17.8 → 14.3 | 2.5 → 2.6 |
| 7,785 | 31 | 36.50 | 10.26 + 3.90 | 14.99 → 21.91 | 519.4 → 355.3 | 17.7 → 14.5 | 2.5 → 2.4 |

The idle requests recorded zero time waiting on other decode or prefill. In the loaded run, the preceding Pi turns carried 74,696–76,513 input tokens. Even after excluding their work, own-prefill throughput fell 14–37% and decode fell 18–21%. Accepted tokens per cycle stayed close to the idle value. The rounded server rates imply roughly 166–183 ms per decode cycle under load versus 139–141 ms idle.

The loaded server sampled `thermal=fair` and `memory=warning` at 16:22:58 and reclaimed 828 MiB of host cache as request 31 started. It recorded zero claim-wait time for all three requests. One observation per size, with thermal and cache conditions changing together, leaves their individual effects unresolved. The request records also lack the executed prefill group size.

Local evidence in `~/.local/state/llama-server/` comes from `qwen3.8-flash-next-q2-0-dflash2-bf16-splash-20261129-153325.log` (idle requests 1–3) and `qwen3.8-flash-next-q2-0-dflash2-bf16-splash-20261129-160733.log` (loaded requests 27, 29 and 31). The HTTP harness recorded client TTFT in `task-2384.log`.

### Tested & Reverted (2026-11-29)
- **Layer-0 decode expert read-ahead** (predicting Layer 0 from raw pre-PLE/GDN embeddings): flat (`98.94` / `100.04 ms` vs `99.33 ms` baseline, only `+0.3` experts/cycle prefetched).
- **Decode `massShare: 0.74 -> 0.88` & `kDecodeAheadReaders: 12 -> 14`**: `0.88` saved `0.2 ms` at `+17.1 MiB/cycle` extra SSD reads; `14` readers regressed to `100.10 ms`.
- **4-bit `af4g64` DFlash2 codebooks (`+60.6 MiB` → `4956M`)**: drifted digest (`4662ab144612f672`) and dropped acceptance `2.06 -> 2.00 tok/cycle`, netting `45.33 ms/tok` (slightly worse than `Q8_0`'s `45.13 ms/tok`).
- **Staged `Q8_0` tile for HyperConnection `hyper.down`** (`kApple10DecodeRegister` `FourBitsOrMore: 6 -> 0`): regressed `45.94 -> 46.14 ms/tok` (register tile is faster on 8-core M5).
- **Streamed exact-BF16 DFlash2 codebooks (`+128.8 MiB` → `5024M` via `8 MiB` CPU cache)**: exact digest `8b43f187f695db3d`, but regressed `94.36 -> 96.69 ms` (`45.94 -> 47.35 ms/tok`) because adding a host step in draft broke `submitCommandPartsAsync` draft/target encoding overlap (`~2.5–3.0 ms` lost vs `~0.7 ms` saved from `+98` experts).
