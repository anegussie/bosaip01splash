# Qwen3.8-Flash-Next Block Indexer Optimization & Recommendation Outcomes (2026-11-27)

- **Commit:** `0f0e300b` on `origin/option20-best-pp-20261106` (baseline: `8edbc43c`; session baseline: `5fdfb4a6`)
- **Device:** Apple M5 (8-core GPU, 16 GiB unified memory, Page32 `int8` KV, `top_blocks = 1024`)
- **Benchmark:** `build/engine-tests/attention-sweep build/splash.metallib --shapes fn --qsa indexer --phases prefill --histories 32768,65536,81920 --rows 2048 --repeat 3` (1 full-attention layer, median of 3 fused graphs; Qwen3.8-Flash-Next has 12 full-attention layers)

## 1. Shipped: `block_indexer_score` `16×64` Tile (`-39.6%` to `-42.5%`, bit-for-bit identical)

- **Files:** `runtime/metal/abi/BlockIndexer.h`, `runtime/ops/BlockIndexer.cpp`, `runtime/metal/kernels/shared/block_indexer.metal`
- **Changes:**
  - Widened `block_indexer_score` from `8×32` (`M=32, N=32`) to **`16×64` (`M=64, N=64`)** — reading queries directly from L1/L2-cached device memory so staged keys (`16 KiB`) + products (`16 KiB`) fit in `32 KiB` threadgroup memory, halving key-index reloads and quadrupling `matmul2d` tile size.
  - Replaced per-element `/ sqrt(float(kDimension))` with compile-time `* kInvSqrtDimension` (`0.08838834764831845f`).

### Verified Apple M5 Results (`R=2048`, 1 Layer, Median of 3 Graphs)

| History | `block_indexer_score` Before (`8edbc43c`) | `block_indexer_score` After (`0f0e300b`) | Score Speedup | Layer `fused_ms` (Before -> After) | Saved Across 12 Layers | Output Digest |
|---:|---:|---:|---:|---:|---:|---|
| `32,768` | `4.613 ms` | **`2.653 ms`** | **`-42.5%` (`1.74×`)** | `55.10 -> 53.30 ms` (`-3.3%`) | `21.6 ms` / chunk | `118832c9139c1879` (exact) |
| `65,536` | `9.047 ms` | **`5.394 ms`** | **`-40.4%` (`1.68×`)** | `64.22 -> 60.52 ms` (`-5.8%`) | `44.5 ms` / chunk | `87c6057706817fd9` (exact) |
| `81,920` | `11.238 ms` | **`6.791 ms`** | **`-39.6%` (`1.66×`)** | `68.75 -> 64.26 ms` (`-6.5%`) | **`53.9 ms` / chunk** | `8a3e941f0166d821` (exact) |

- **Combined with `8edbc43c` (vs `5fdfb4a6`):** 1-layer Flash-Next `82K` prefill attention+indexer dropped from `134.53 ms -> 64.26 ms` (**`-52.2%`**, **`2.09×` faster**), saving **`843 ms` per 2K prefill chunk** across 12 layers.

## 2. Tested & Reverted (Did Not Beat Baseline)

- **`block_indexer_select` `uint4` histogram/gather:** Regressed `+25%` due to back-to-back threadgroup atomic contention on `histogram` — reverted.
- **`Q6_K` 128-row staged INT8 prefill:** Benchmarked in ABBA order via `build/engine-tests/gguf-projection-benchmark build/splash.metallib q6k 6144 4096 none 10 prefill=2048`: `prefill128 = 9.7834 ms` vs `prefill int8 = 12.0188 ms` (`+22.8%` slower due to per-16-group scaling) — reverted.

## 3. Confirmed Already Optimal

- **Local `DFlash2` draft quantization:** `runtime/model/DraftCheckpoint.cpp` (`lines 39–51`) already quantizes BF16 draft projections to 4-bit `AF4G64` on load.
- **`ExpertStore` `prefill.host_steps.resume_ms`:** Confirmed in `runtime/metal/MetalBackend.mm` (`lines 1766–1783`) that `resumeSeconds` includes the GPU wait for the overlapped `beside` pass (`MOE_TILES_RESIDENT`), not idle stalls.

## Verification

- Rebuilt `build/splash` and `build/splash.metallib`.
- `qwen4-kernels`, `execution-plans`, `model-execution-plans`, `command-limits`, `engine-memory-plan`, `memory-audit`, and `kernel-selection` (1,710 pipelines across 5,999,304 plans of 15 devices; 5,145 groups match): all **PASS**.
