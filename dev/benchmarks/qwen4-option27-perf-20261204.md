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
