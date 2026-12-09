# Qwen3.8-Flash-Next QSA `top_k = 2048` vs `4096` Analysis (2026-11-27)

- **Model:** `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0` (12 full-attention layers, QSA block size = `4` tokens)
- **Current Configuration:** `runtime/model/Qwen4Exp.hpp` (`indexerTopBlocks = 1024`, i.e., `attention.indexer.top_k = 4096` tokens; MoE `expertsPerToken = 10` of `512`)
- **Benchmark:** `build/engine-tests/attention-sweep build/splash.metallib --shapes fn --qsa indexer --qsa-top-blocks 512` vs `1024` on Apple M5

## Block List Reduction (`list_entries` per 8-row tile)

| History | `top_k = 4096` (`1024` blocks) | `top_k = 2048` (`512` blocks) | Reduction |
|---:|---:|---:|---:|
| `16,384` | `1,899.9` | `1,088.0` | `-42.7%` |
| `32,768` | `2,200.0` | `1,224.9` | `-44.3%` |
| `65,536` | `2,450.6` | `1,332.9` | `-45.6%` |
| `81,920` | `2,571.4` | `1,413.0` | `-45.0%` |

## Expected Performance Impact

- **Prefill (`R=2048`):** Cuts `attention_q8q_sparse_kv2_g12` by roughly **`-40% to -45%`** (`~51.9 ms -> ~29 ms/layer` at `82K`), saving **`~270 ms` per 2K prefill chunk** across 12 layers (~**`+3% to +4%`** end-to-end PP tok/s at `64K–96K` context).
- **Decode (`R=8`):** Saves **`~1.5 ms` per verify step** across 12 layers (~**`+1%`** decode tok/s), because `49%` of decode wall time is SSD expert streaming (`ExpertStore`), not attention.
- **No effect on:** `block_indexer_score` / `block_indexer_select` (still score all history blocks), GDN layers, dense/MoE projections, or SSD expert streaming.
- **Spilled-KV Bonus (past 128K):** Halves hot block-cache pressure during spilled-KV decode.

## Quality & Speculative Acceptance Trade-Offs

1. **Long-context recall:** Qwen3.8-Flash-Next was trained with `attention.indexer.top_k = 4096`; halving it to `2048` can miss distant needles/code references in `64K–96K` prompts.
2. **Speculative acceptance:** If altering the target's sparse attention mask nudges logits enough to reduce `DFlash2` draft acceptance by `1–2%` (from `78%`), that would offset the `~1%` decode gain.
3. **Implementation note:** `indexerTopBlocks = 1024` is currently validated against the GGUF's `attention.indexer.top_k` metadata; overriding it would require adding an optional CLI/env override flag for A/B testing.
