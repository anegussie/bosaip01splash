# Qwen3.8-Flash-Next Option 21 — Live Telemetry & 15-Commit Performance Analysis

- **Date:** 2026-11-27 17:35 EST
- **Branch / HEAD:** `option20-best-pp-20261106` @ `128565cd`
- **Model / Profile:** `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0` + local `DFlash2` BF16 draft, Apple M5 (8-core GPU, 16 GiB unified memory, `10.8G` Metal cap, `4384M` `--expert-memory` = `3,069 / 24,576` resident experts, `2048`-token prefill chunks, `int8` KV, `bf16` GDN state, `3G` persistent SSD cache)
- **Live Logs Analyzed:**
  - `/Users/mymac/.local/state/llama-server/qwen3.8-flash-next-q2-0-dflash2-bf16-splash-20261127-173004.log` (`splash-latest.log`, instance `9fdf318d2f1a8c2dfadda58b`)
  - `/Users/mymac/.local/state/llama-server/splash-status.jsonl`

---

## 1. Last 15 Commits (`68cdcb62` → `128565cd`)

| Commit | Change |
|---|---|
| `128565cd` | Add adaptive per-layer decode read-ahead precision gating in `ExpertStore` |
| `4b6e7802` | Fuse INT8 MoE prefill gate and up passes into one dispatch (`moe_expert_int8_*_gate_up`) |
| `786e5956` | Optimize INT8 MoE prefill for `<=16`-row tiles (`-7.6%` to `-28.8%`) and tighten `ExpertStore` read-ahead |
| `6e18c7af` | Optimize GDN prefill scan with 2-row-per-thread interleaving and coalesced output staging (`-8.2%` to `-9.4%`) |
| `ff8321c3` | Halve QSA prefill score batch (`-7 MiB` scratch) and tighten decode read-ahead cutoff to `0.78` |
| `0f0e300b` | Optimize `block_indexer_score` with `16×64` tile and device-memory queries (`-40%`) |
| `8edbc43c` | Optimize sparse QSA attention with 2-part tiles, block skipping, and INT8 queries (`-55.7%` prefill, `-44.8%` verify) |
| `5fdfb4a6` | Revert `expertOutput`/`groupedInput` aliasing (overlapped streamed `MOE_TILES_RESIDENT` and `MOE_TILES_LOADED`) |
| `eccb529e` | Add 128-row threadgroup-staged INT8 prefill kernels for `Q3_K` (`-12.8%`) and `IQ4_XS` (`-11.1%`) |
| `af4acc29` | Alias MoE `expertOutput` with `groupedInput` in `TargetArena` (`-94.6 MiB`, later reverted in `5fdfb4a6`) |
| `fced76b0` | Treat all prefill expert loads (`> cycleRows`) as ARC scans in `ExpertStore` |
| `27bc1240` | Alias `PrefillArena` `Context*` with `TargetArena` phase scratch (`-28` to `-48 MiB`) and raise `kLongChunkRoutes` to `6` |
| `86641cc0` | Use 2-chunk prefill groups, alias `GdnOutput`/`AttentionOutput`, and tune `ExpertStore` staging/read-ahead |
| `90c2505c` | Alias `TargetArena` phases (`-316 MiB`), size `ExpertStore` staging by lanes (`-225 MiB`), trim decode read-ahead tail |
| `68cdcb62` | Lower `Q2_0` MoE INT8 prefill activation threshold to 2 routes/expert (later lowered to 1 in `786e5956`) |

---

## 2. Live Session Telemetry Comparison

| Session / Commit | Completed / PP Tokens | Lifetime PP | Lifetime Decode | Draft Accept | Decode Expert Hit | Decode Read-Ahead Precision | Decode `work_ms` p50 | Disk Cache Used |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `16:00` (`e8aa1027`, `6e18c7af`) | 21 req / 26,760 tok | `243.9 tok/s` | `18.10 tok/s` | `81.2%` | `60.3%` | `64.1%` | `2.048 ms` | `3.16 / 3.22 GB` (`916 ms` def) |
| `16:52` (`90826b52`, `786e5956`) | 18 req / 68,602 tok | `253.2 tok/s` | `14.24 tok/s` | `72.0%` | `61.5%` | `65.7%` | `2.048 ms` | `3.22 / 3.22 GB` (`693 ms` def) |
| `17:16` (`03cde9a6`, `4b6e7802`) | 18 req / 59,651 tok | `232.7 tok/s` | `15.14 tok/s` | `76.1%` | `61.3%` | `63.5%` | `2.048 ms` | `3.22 / 3.22 GB` (`1,030 ms` def) |
| **`17:30` (`9fdf318d`, `128565cd`)** | **8 req / 44,204 tok** | **`260.6 tok/s`** *(cold 9.2K req 2: `398.6 tok/s`)* | **`16.60 tok/s`** *(peaks `21.0 tok/s`)* | **`76.9%`** | **`62.2%`** | **`70.3%`** *(**+6.8 pp**)* | **`1.024 ms`** *(**−50%**)* | `3.19 / 3.22 GB` (`470 ms` def) |

### Key Live Observations (`9fdf318d` on `128565cd`)
1. **Adaptive per-layer decode read-ahead gating (`128565cd`) worked immediately:**
   - Decode read-ahead precision jumped **`63.5% → 70.3%`** (`+6.8 pp`), cutting median decode SSD stall (`work_ms` p50) in half (`2.048 → 1.024 ms`) and lifting decode from `15.14 → 16.60 tok/s` (`+9.6%` at comparable ~76–77% acceptance).
   - Startup completed cleanly on the first try in **9 seconds** with zero memory retries.
2. **Prefill (`169.7 s` for `44,204` tok = `260.6 tok/s`, up to 48K context) is `79.7%` GPU compute:**
   - `prefill.work_ms = 26.71 s` (`15.7%`), `resume_ms = 7.69 s` (`4.5%`), GPU compute = `135.3 s` (`79.7%`, `3.06 ms/tok`).
   - Compare GPU-only prefill cost: `786e5956` (before `gate_up` fusion) averaged `3.03 ms/tok` vs `3.06–3.33 ms/tok` after `4b6e7802`, indicating fused `moe_expert_int8_q20_gate_up` may be neutral or slightly slower on full `2,048`-row chunks despite being `-15%` to `-32%` faster on `64–512`-row turns.
   - Request 7 (`27,500` new tokens, `18.8K → 46.3K`) ran 115.3 s continuously in `thermal = fair` at `238.5 tok/s` (vs `398.6 tok/s` nominal on Request 2).
3. **Decode (`79.7 s` for `1,323` tok = `16.60 tok/s`) is `52.4%` GPU compute + `47.6%` SSD I/O:**
   - `decode.work_ms = 34.74 s` (`43.6%`), `resume_ms = 3.20 s` (`4.0%`), GPU compute = `41.8 s` (`52.4%`).
4. **Disk cache quota is saturated:** `3.19–3.22 / 3.22 GB` (99–100% full) across all four sessions, with `470–1,030 ms` of deferred writes.

---

## 3. Ranked Next Performance Recommendations

### 1. Hybrid `moe_expert_int8_gate_up` Dispatch Cutoff by Row Count (`runtime/ops/MoE.cpp`) — **Prefill 2K-Chunk Win**
- Run a clean quiet-GPU A/B of fused `moe_expert_int8_q20_gate_up` vs separate `gate` + `up` across `256, 512, 1024, 2048` rows.
- Dispatch fused `gate_up` only below its crossover (e.g., `rows <= 512` or `<= 1024`) so short/medium cached turns keep the `-15%` to `-32%` fusion win while `2,048`-row chunks avoid any `threadgroup_barrier` / `N/32` scheduling overhead.

### 2. Optimize MoE Prefill Glue Kernels (`moe_combine`, `moe_gather_int8`, `gguf_float_na_f32_f32`) — **`~208 ms` / 2K Chunk**
- Per-layer Apple M5 timings across 48 layers of a 2,048-token chunk:
  - `gguf_float_na_f32_f32` (router GEMM): `1.78 ms/layer` (`85 ms`)
  - `moe_combine`: `1.40 ms/layer` (`67 ms`)
  - `moe_gather_int8`: `1.17 ms/layer` (`56 ms`)
- Vectorizing `moe_combine` (`bfloat4` loads/stores + unrolled route accumulation) and coalescing `moe_gather_int8` directly reduces prefill GPU time and thermal load.

### 3. Deepen Adaptive Decode Read-Ahead Filtering (`runtime/model/ExpertStore.cpp`) — **Decode SSD I/O Win**
- Building on the `+6.8 pp` precision gain in `128565cd`, add a per-expert minimum weight floor (dropping predicted tail experts below ~3–4% of total routing mass) and skip read-ahead on layers whose EWMA precision drops below `0.35` (with a 1-in-16 probe cycle for recovery) to push decode read-ahead precision toward `75–80%`.

### 4. Config Win: Raise `--max-cache-disk` from `3G` to `6G`
- Eliminates 99–100% prefix-cache saturation and `470–1,030 ms` deferred writes on 48K+ multi-turn sessions.
