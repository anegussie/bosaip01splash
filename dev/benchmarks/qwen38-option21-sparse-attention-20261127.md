# Qwen3.8-Flash-Next Sparse QSA Attention Optimization (2026-11-27)

- **Commit:** `8edbc43c` on `origin/option20-best-pp-20261106` (baseline: `5fdfb4a6`)
- **Device:** Apple M5 (8-core GPU, 16 GiB unified memory, Page32 `int8` KV, `top_blocks = 1024`)
- **Benchmark:** `build/engine-tests/attention-sweep build/splash.metallib --shapes fn --qsa indexer --repeat 3` (1 full-attention layer, median of 3 fused graphs; Qwen3.8-Flash-Next has 12 full-attention layers)

## Motivation

Profiling Flash-Next's long-context QSA attention and indexer pipeline showed `attention_q8_sparse_kv2_g12` accounted for **87%–96%** of attention layer GPU time (`87.3–117.1 ms` per layer, or `1.05–1.41 s` across 12 layers per 2,048-token prefill chunk), while `block_indexer_score` (`2.4–11.3 ms`) and `block_indexer_select` (`1.3–3.0 ms`) were secondary.

## Changes

1. **2-Part Sparse Tiles (`M = 48` vs `96`) + On-the-Fly 4-Row Block Skipping + Vectorized Softmax**
   - Files: `runtime/metal/kernels/common/sparse_attention_tile.h`, `runtime/metal/kernels/shared/sparse_attention.metal`, `runtime/ops/PagedAttention.cpp`
   - Enabled `SPLASH_ATTENTION_TILE_PARTS(12) == 2` (`4 rows × 12 heads = 48` fused rows per threadgroup instead of `96`, zero extra workspace bytes), halving accumulator register pressure (`96 -> 48` floats/thread), shrinking threadgroup scratch (`28.1 -> 17.9 KiB`), and fitting softmax in a single pass (`192 <= 256` threads) with `float4`/`bfloat4` vectorized loads/stores and a fast unmasked causal check.
   - Added a `simdgroup 0` 32-wide block-list scan inside each split that skips entries whose 4-row part mask is empty, avoiding ~30% of wasted QK/PV work from the 8-row union list.
2. **Hardware INT8 Queries (`attention_q8q_sparse_kv2_g12` / `attention_q8q_sparse_located_kv2_g12`)**
   - Quantizes each 48-row query tile to `int8_t` once in the split's partials slot (`splash_attention_query_codes`) and runs `QK` on Apple10's `int8 × int8 -> int32` `matmul2d` whenever a split reads `>= int8QueriesFromPages` pages (`8` on Apple10+).
3. **Tests & Golden Updates**
   - Files: `dev/tests/engine/paged_attention_plan_test.mm`, `dev/tests/engine/q8_flash_attention_metal_test.mm`, `dev/tests/engine/kernel_selection_golden.txt`

## Benchmark Results (Apple M5, 1 Layer, Median of 3 Graphs)

### Prefill (`rows = 2048`, `lanes = 1`)

| History | Baseline (`5fdfb4a6`) Split / Fused | After `Parts=2` + Block Skip | After `+ Int8Queries` (`8edbc43c`) | Split Kernel Speedup | Layer (`fused_ms`) Speedup | Saved Across 12 Layers |
|---:|---:|---:|---:|---:|---:|---:|
| `16,384` | `87.34 ms` / `91.11 ms` | `48.93 ms` / `55.23 ms` | **`41.68 ms` / `47.87 ms`** | **`-52.3%` (`2.10×`)** | **`-47.5%`** | `519 ms` / chunk |
| `32,768` | `101.99 ms` / `108.81 ms` | `54.69 ms` / `63.38 ms` | **`46.26 ms` / `55.10 ms`** | **`-54.6%` (`2.20×`)** | **`-49.4%`** | `644 ms` / chunk |
| `65,536` | `111.93 ms` / `126.37 ms` | `58.67 ms` / `72.94 ms` | **`49.92 ms` / `64.22 ms`** | **`-55.4%` (`2.24×`)** | **`-49.2%`** | `746 ms` / chunk |
| `81,920` | `117.11 ms` / `134.53 ms` | `60.93 ms` / `77.89 ms` | **`51.89 ms` / `68.75 ms`** | **`-55.7%` (`2.26×`)** | **`-48.9%`** | **`789 ms` / chunk** |

### Verify / Decode (`rows = 8`, `lanes = 1`)

| History | Baseline (`5fdfb4a6`) Split / Fused | After `Parts=2` + Block Skip | After `+ Int8Queries` (`8edbc43c`) | Split Kernel Speedup | Layer (`fused_ms`) Speedup | Saved Across 12 Layers |
|---:|---:|---:|---:|---:|---:|---:|
| `16,384` | `0.429 ms` / `0.499 ms` | `0.254 ms` / `0.341 ms` | **`0.245 ms` / `0.320 ms`** | **`-42.9%` (`1.75×`)** | **`-35.9%`** | `2.15 ms` / step |
| `32,768` | `0.503 ms` / `0.629 ms` | `0.307 ms` / `0.425 ms` | **`0.283 ms` / `0.402 ms`** | **`-43.8%` (`1.78×`)** | **`-36.0%`** | `2.72 ms` / step |
| `65,536` | `0.570 ms` / `0.746 ms` | `0.327 ms` / `0.484 ms` | **`0.313 ms` / `0.471 ms`** | **`-45.2%` (`1.82×`)** | **`-36.9%`** | `3.30 ms` / step |
| `81,920` | `0.586 ms` / `0.760 ms` | `0.337 ms` / `0.508 ms` | **`0.324 ms` / `0.494 ms`** | **`-44.8%` (`1.81×`)** | **`-35.0%`** | **`3.20 ms` / step** |

### Remaining Per-Layer Breakdown at `81,920` Prefill (`68.75 ms` total)

- `attention_q8q_sparse_kv2_g12`: `51.89 ms` (`75.5%`)
- `block_indexer_score`: `11.24 ms` (`16.3%`, `135 ms` across 12 layers)
- `block_indexer_select`: `2.94 ms` (`4.3%`, `35 ms` across 12 layers)
- `attention_sparse_reduce_kv2_g12`: `2.43 ms` (`3.5%`)
- `attention_block_lists` + `block_indexer_project` + `block_indexer_pool`: `0.17 ms` (`0.2%`)

## Verification

- `build/engine-tests/q8-flash-attention build/splash.metallib`: **PASS** (covers both `attention_q8_sparse_kv2_g12` and `attention_q8q_sparse_kv2_g12`; QSA `q8_cosine = 0.999990–0.999998`, tree chain error `<= 0.58` bf16 ULP, 131K QSA verified).
- `build/engine-tests/paged-attention-plan build/engine-tests/production-and-test.metallib`: **PASS** (including located sparse lanes and INT8 query planning).
- `build/engine-tests/kernel-selection --library build/splash.metallib dev/tests/engine/kernel_selection_golden.txt`: **PASS** (1,710 pipelines across 5,999,304 plans of 15 devices; 5,145 groups match).
- `execution-plans`, `model-execution-plans`, `command-limits`, `engine-memory-plan`, `memory-audit`: all **PASS**.
