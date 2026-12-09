# Qwen3.8-Flash-Next Option 21 Live Performance Analysis (2026-11-27)

- **Build:** `8edbc43c` (`origin/option20-best-pp-20261106`), summarizing commits `06b5276a..8edbc43c`
- **Live Log:** `/Users/mymac/.local/state/llama-server/qwen3.8-flash-next-q2-0-dflash2-bf16-splash-20261127-144257.log`
- **Device:** Apple M5 (8-core GPU, 16 GiB unified memory, `10.8G` Metal cap, `4384M` `--expert-memory`, `3,069 / 24,576` resident experts = `12.5%`)
- **Workload:** 18 completed requests (`89,130` prefill tokens, `2,980` output tokens, contexts up to `66.7K+`)

## Live Impact of Last 10 Commits (`06b5276a..8edbc43c`)

- **Prefill:** **`254.1 tok/s`** lifetime average across `89,130` PP tokens (up from `236.4 tok/s` before `8edbc43c`), reaching **`399.7 tok/s`** at `13.5K` context (`req 3`) and **`241.5 tok/s`** at `66.7K` context (`req 16`, up `+10.8%` from `218 tok/s` at `67.6K`).
- **Decode:** **`17.63 tok/s`** in the 300s window (`16.72 tok/s` lifetime, **`21.8 tok/s`** early, **`20.2 tok/s`** at `66.7K` ctx, `78.0%` draft acceptance).
- **Stability:** `0` capacity/Metal failures, `0` claim waits, `0` KV spills.

## Live Wall-Time Breakdown (from `/status`)

| Phase | Total Wall | GPU Compute | Expert Store Host/SSD (`pickup + work + resume`) | Other (`streamed_table`, `rest`) |
|---|---:|---:|---:|---:|
| **Prefill** (`89,130` tok) | `350.7 s` | **`271.3 s` (`77.4%`)** | **`79.4 s` (`22.6%`)** (`pickup 0.54 s`, `work 63.06 s`, `resume 15.81 s`) | `2.6 s` (`0.7%`) |
| **Decode** (`2,980` tok) | `178.2 s` | **`90.9 s` (`51.0%`)** | **`87.3 s` (`49.0%`)** (`pickup 1.50 s`, `work 78.52 s`, `resume 7.31 s`) | `0.6 s` (`0.3%`) |

### Key Live Telemetry Counters

- **Streamed Experts (Prefill):** `hit_rate = 14.9%`, `663,095` read (`375,020` prefetched / `431,723` read-ahead = `86.9%` precision; `288,075` synchronous misses = `43.4%`), `resume_ms` p95 `16.4 ms` / p99 `32.8 ms` / total `15.81 s`.
- **Streamed Experts (Decode):** `hit_rate = 58.9%`, `477,804` read (`188,946` prefetched / `294,086` read-ahead = `64.2%` precision; `288,858` synchronous misses = `60.5%`), `work_ms` p50 `1.024 ms` / p95 `8.192 ms` / total `78.52 s`.
- **Memory & Pressure:** `memory_pressure = "warning"`, `thermal_state = "fair"`, `phys_footprint = 10.42 GiB`, `compressed = 504 MiB`, `host_headroom = 0`, `denied_reservations = 54`, `draft_weights_bytes = 523.4 MB` (BF16), `shared_prefill_bytes = 839.2 MB`.
- **Draft Context:** `91,616` target prefill rows, `49,696` materialized (`54.2%`), `39,072` avoided, `34` resets.
- **Streamed Table (`per_layer_token_embd.weight`):** `prefill.stage_ms = 2.44 s` (`0.7%`, `67.7%` hit rate), `decode.stage_ms = 0.57 s` (`0.3%`, `49.2%` hit rate) — not a bottleneck.

## Top 4 Ranked Performance Improvements

1. **Decode & Memory (Biggest Decode Win): Quantize local `DFlash2` draft (`BF16 -> Q8_0`) + reallocate freed RAM to `ExpertStore`**
   - `streamed_experts.decode.host_steps` is **`49.0%` of all decode time** (`87.3 s / 178.2 s`), while `draft_weights_bytes` consumes `523.4 MB` in BF16 under `warning` memory pressure.
   - Quantizing `DFlash2` to `Q8_0` (~`262 MB`) frees **`~250 MiB` of fixed RAM** (funding **+175 resident expert slots** or relieving macOS memory compression) and speeds up draft forward passes + `draft_context` materialization (`49,696` rows).

2. **Long-Context Prefill (Biggest Scaling Win): Optimize `block_indexer_score` + `block_indexer_select`** (`runtime/metal/kernels/shared/block_indexer.metal`)
   - After `8edbc43c` cut sparse attention by `2.26×`, `block_indexer_score` (`11.24 ms/layer`) + `block_indexer_select` (`2.94 ms/layer`) account for **`20.6%` of the attention layer** (`170 ms` per 2K chunk across 12 layers at `82K` context) and scale linearly with context length.
   - Targets: double-buffer `tile.k`, replace `/ sqrt(float(kDimension))` with compile-time `* rsqrt`, evaluate `bfloat`/`half` score scratch (halving the `161 MB`/layer score buffer bandwidth), and cut the 3–4 global score sweeps + `atomic_fetch_add` contention in `block_indexer_select`.

3. **Prefill Compute: Add 128-row Staged INT8 Prefill Kernel for `Q6_K`** (`runtime/metal/kernels/prefill/gguf_prefill_int8.metal`)
   - `Q2_0`, `Q3_K`, and `IQ4_XS` (`61.1%` of Flash-Next dense prefill FLOPs) now run on Apple10 hardware INT8 `matmul2d`.
   - Unlike `Q4_K` (asymmetric per-32 zero-point), `Q6_K` is symmetric (no zero-point `m`) and fits the same double-buffered 128-row staged INT8 path that gave `-12.8%` on `Q3_K` and `-11.1%` on `IQ4_XS`.

4. **Prefill & Decode Expert Store: Cut `prefill.host_steps.resume_ms` (`15.8 s`, `4.5%` of prefill) & Decode Read-Ahead Misses (`60.5%` on-demand)** (`runtime/model/ExpertStore.cpp`)
   - Tighten staging overlap / prefetch depth to reduce `prefill.resume_ms` (`p95 = 16.4 ms`, `p99 = 32.8 ms`) and synchronous decode misses (`288,858` reads, `78.5 s` `work_ms`).
