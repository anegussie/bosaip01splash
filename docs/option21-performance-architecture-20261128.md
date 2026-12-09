# Option 21 Performance Optimization Architecture (2026-11-26 – 2026-11-29)

- **Branch:** `option20-best-pp-20261106` (`c2a85f9e`..`69bda626` — **45 tracked commits** across 72 hours)
- **Target Hardware:** Apple M5 (8-core GPU, Apple GPU Family 10, 16 GiB unified memory, ~100–153 GB/s DRAM, 7.2 GB/s NVMe SSD, 16 KiB host pages, macOS 27.2.1)
- **Target Model & Serving Profile (Option 21):**
  - **Target:** `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0` (48 layers: 36 GDN + 12 Sparse Attention QSA, 512 routed experts/layer = 24,576 total experts, top-10 routing, mixed dense segment formats `Q2_0`/`Q3_K`/`IQ4_XS`/`Q4_K`/`Q5_K`/`Q6_K`/`Q8_0`, 4-stream HyperConnection)
  - **Speculative Draft:** Local `DFlash2` draft model (5 layers; `af4g64` projections + `Q8_0` selector codebooks = `385.5 MiB` total)
  - **Serving Budget (`10.8 GiB` Metal Cap):** `4,896 MiB` `--expert-memory` (`3,356 / 24,576` = `13.7%` resident experts + `470 MiB` staging/tables), `2048`-token prefill chunks (`4096`-token grouped prefill), `int8` KV cache (`98,289` server / `81,905` client context), `bf16` GDN recurrent state, `presence_penalty=1.5`, `reasoning=low`, `--max-concurrent-requests 1`

---

## 1. Executive Summary & System Architecture

Serving a 24,576-expert MoE model at 60K–131K context on a **16 GiB** Apple M5 is governed by three tightly coupled constraints:

1. **Unified Memory Budget (`10.8 GiB` Hard Cap):** Every MiB spent on scratch arenas directly steals from resident expert cache slots or KV cache capacity (pushing the server into KV disk spilling or `memory_pressure=critical`).
2. **Cold-SSD Expert Streaming (`~12.1%` Resident Ratio):** A 2048-token prefill chunk routes ~448 of 512 experts per layer (~21.9 GB of `Q2_0` weights per chunk). Without deep NVMe-to-GPU overlap, synchronous SSD reads dominate prefill wall time (>50%). During speculative decode, each verify cycle reads ~640–860 MiB of cold experts from NVMe.
3. **Apple10 GPU Compute & DRAM Bandwidth:** Once SSD stalls are hidden, prefill GPU time is dominated by MoE `Q2_0` GEMMs, dense `Q3_K`/`IQ4_XS`/`Q8_0`/`Q4_K` GEMMs, `moe_expert_load` weight repacking, GDN recurrent scans, Sparse QSA attention, and HyperConnection stream math.

Over the last 48 hours, we engineered optimizations across **six architectural pillars**:

```mermaid
flowchart TD
    A["Pillar 1: Memory Arena Aliasing (>600 MiB reclaimed -> 0 KV spills at 74K ctx)"] --> B["Pillar 2: ExpertStore Cold-SSD Overlap (320 places, 2 rounds, 8x coalescing, 1.5 MiB pread, Awake)"]
    B --> C["Pillar 3: TG-Staged Q2_0 Repack (moe_expert_load, 9.1 KiB TG, 63 GB/s / 84% DRAM peak)"]
    C --> D["Pillar 4: MoE INT8 Prefill & Fusion (Resident+Loaded INT8, Fused Gate+Up+Quantize, Glue/Router)"]
    D --> E["Pillar 5: Dense Mixed-Format INT8 Prefill (Q3_K/IQ4_XS staged128, Mixed-Segment Selection)"]
    E --> F["Pillar 6: Sequence & Residual Kernels (QSA INT8, Indexer 16x64, GDN 2-Row, HC Vectorized)"]
```

### Headline End-to-End Impact

| Metric | Before Sprint (`2026-11-26`) | 48h Milestone (`e9601952`) | **November 29 results (`4896M`)** | Total Improvement |
|---|---:|---:|---:|---:|
| **GPU-only Prefill (`2048` tok, `decode-profile`)** | `~550 tok/s` (`>3700 ms`) | `638.6 tok/s` (`3206.9 ms`) | **`639–641 tok/s` (`3197–3204 ms`)** | **`+16%+`** |
| **Fused Prefill (`2048` tok, `decode-profile`)** | `~440 tok/s` (`~4650 ms`) | `492.8 tok/s` (`4155.7 ms`) | **`497.2–498.2 tok/s` (`4111–4119 ms`)** | **`+13%` (NVMe cap)** |
| **Fused Grouped Prefill (`4096` tok, `decode-profile`)** | `580.1 tok/s` (`7061.5 ms`) | `580.1 tok/s` | **`625.3–646.6 tok/s` (`6335–6551 ms`)** | **`+11.5%` (98% GPU)** |
| **Live 5-min `[PERF]` PP (`memory=warning`)** | `231.5 tok/s` | `316.7 tok/s` | **`430.4–431.9 tok/s`** | **`+86.6%`** |
| **Live Huge Cold PP (`46K–56K` tok, `thermal=fair`)** | `~260–308 tok/s` | `~310 tok/s` | **`468.9–471.4 tok/s`** (`575 tok/s` 4K HTTP) | **`+52%+`** |
| **Live `[PERF]` TPS / Cycle Latency (`thermal=fair`)** | `~14.5 tok/s` (`~221 ms/cyc`) | `15.4–16.3 tok/s` | **`15.5–16.0 tok/s` (`198.3 ms/cyc` med, peak `21.8`)** | **`-10.4%` cycle time** |
| **B1 Decode (`2048` prompt, `decode-profile`)** | `19.48 tok/s` (`105.5 ms` @ `ad61b5af`) | `19.48 tok/s` | **`21.77–22.16 tok/s` (`92.7–94.4 ms` mean)** | **`+11.8%–13.8%`** |
| **Live Reliability (up to `98K`–`113K` Context)** | — | `0` errors, `0` spills | **`0` errors, `0` KV spills** | Clean |

### Cold HTTP performance during a 75K-token Pi session

On November 29, the single-request server interleaved three cold HTTP prompts with Pi turns. The 544-token request took **60.64 s** to return its first token to the client. The server attributed **55.52 s** to the preceding Pi decode and **5.01 s** to the request's own prefill. Prefill itself also slowed. At 3,935 and 7,785 prompt tokens, throughput during own prefill fell from **575 and 519 tok/s** in the idle reference to **360 and 355 tok/s** under load. Decode across the three cases fell from **17.7–18.0** to **14.2–14.5 tok/s**.

The loaded run recorded fair thermal state and memory pressure at warning level. The logs quantify time spent serving other requests, but the comparison cannot isolate the contribution of thermals, cache state, or prefill grouping to the remaining slowdown. [Per-request timings and run conditions](../dev/benchmarks/qwen38-option21-perf-changes-30h-20261127.md#cold-http-requests-during-a-pi-session)

---

## 2. Pillar 1: Unified Memory Budget & Arena Aliasing (`>600 MiB` Reclaimed)

**Files:** [`runtime/model/RuntimeArenas.hpp`](../runtime/model/RuntimeArenas.hpp), [`runtime/model/RuntimeArenas.cpp`](../runtime/model/RuntimeArenas.cpp), [`runtime/model/Qwen4Steps.cpp`](../runtime/model/Qwen4Steps.cpp)
**Commits:** `2954b477`, `9f265b5f`, `90c2505c`, `86641cc0`, `27bc1240`, `ff8321c3` (and safety revert `af4acc29`/`5fdfb4a6`)

### 16 GiB Option 21 Memory Footprint (Live `/status` After Optimization)

| Region | Allocated Bytes | Purpose |
|---|---:|---|
| Target Weights (`Q2_0` non-expert + `ExpertStore` cap) | `7.15 GiB` (`7.67 GB`) | Dense weights + `2,983` resident experts (`3.84 GiB`) + `450 MiB` staging |
| Draft Weights (`DFlash2` BF16) | `499 MiB` (`523 MB`) | 5-layer speculative draft model |
| Shared Prefill + Decode Arenas *(post-aliasing)* | `947 MiB` (`993 MB`) | `793 MiB` prefill + `154 MiB` decode (**`>600 MiB` reclaimed**) |
| Lane State + PLE Table + Reserves | `541 MiB` (`567 MB`) | `156 MiB` GDN/lane state, `64 MiB` PLE, pipeline & runtime reserves |
| Dynamic KV Cache (`int8`, `131,072` tokens) | `1.62 GiB` (`1.74 GB`) | `4,096` pages × `423,936 B/page` (`0` disk spills up to 74K+ ctx) |
| **Total Peak Metal Allocation** | **`9.84 GiB` (`10.57 GB`)** | **`675 MiB` headroom under `10.8 GiB` governor cap** |

### Phase-Aliasing Architecture

Before this sprint, `TargetArena` and `PrefillArena` allocated independent Metal buffers for every operator's scratch space despite strictly disjoint execution phases inside each transformer block:

```mermaid
flowchart LR
    subgraph Phase1 ["Phase 1: Sequence Mixing (Disjoint: GDN or QSA)"]
        A1["GdnOutput <--> AttentionOutput (aliased)"]
        A2["QSA Score Scratch (halved batch, -7 MiB)"]
    end
    subgraph Phase2 ["Phase 2: MoE Execution (Strict Lifetime Order)"]
        M1["1. groupedInput (MOE_TILES_SHARED BF16)"]
        M2["2. inputCodes / inputScales (aliases groupedInput!)"]
        M3["Dedicated: expertOutput (NEVER aliases groupedInput)"]
    end
    subgraph Phase3 ["Phase 3: Draft Context Capture"]
        C1["PrefillArena::Context* <--> TargetArena Phase Scratch (-28 to -48 MiB)"]
    end
    Phase1 --> Phase2 --> Phase3
```

### Key Aliasing Optimizations & Safety Invariants
- **`TargetArena` Phase Aliasing (`90c2505c`, `-316 MiB`):** Sub-allocated non-overlapping mixing and MoE scratch views from one shared phase buffer.
- **Disjoint Mixer Output Aliasing (`86641cc0`):** Because every Flash-Next block is *either* GDN (36 layers) or QSA (12 layers), `GdnOutput` and `AttentionOutput` share the exact same backing memory.
- **`PrefillArena` Cross-Aliasing (`27bc1240`, `-28` to `-48 MiB`):** Aliased `PrefillArena::Context*` with `TargetArena` phase scratch.
- **INT8 MoE Scratch Aliasing (`9f265b5f`):** Aliased `inputCodes`/`inputScales` with `groupedInput`.
- **Invariant #1 (Reverted `af4acc29` → `5fdfb4a6`):** `expertOutput` **cannot** alias `groupedInput` because in streamed MoE, `MOE_TILES_RESIDENT` writes to `expertOutput` while `MOE_TILES_LOADED` subsequently reads `groupedInput` before combining both.
- **Invariant #2 (`dd370025`):** Because `groupedInput` aliases `inputCodes`/`inputScales`, `MoE::addResident` **must** execute `MOE_TILES_SHARED` (BF16 gather/compute) *before* quantizing `input` into `inputCodes`/`inputScales` for `MOE_TILES_RESIDENT_ROUTED`, allowing `MoE::addRouted` to reuse `inputCodes`/`inputScales` with zero re-quantization.

---

## 3. Pillar 2: Expert Streaming, Cold-SSD Overlap & Adaptive Read-Ahead

**Files:** [`runtime/model/ExpertStore.cpp`](../runtime/model/ExpertStore.cpp), [`runtime/model/ExpertStore.hpp`](../runtime/model/ExpertStore.hpp), [`runtime/engine/RuntimeResources.mm`](../runtime/engine/RuntimeResources.mm)
**Commits:** `90c2505c`, `86641cc0`, `27bc1240`, `fced76b0`, `ff8321c3`, `786e5956`, `128565cd`, `2637aea8`, `2a24f94a`, `40dde1cc`, `511d3add`, `c11492bb`, `c11671bf`, `e9601952`

### Prefill Streaming Pipeline (Final `e9601952`)

```mermaid
sequenceDiagram
    participant GPU as Apple M5 GPU
    participant Host as Host Step Thread
    participant SSD as SsdReaders (14 Prefill / 8 Decode)

    Note over GPU,SSD: Block L-1 finishes Round 1 repack
    GPU->>Host: readBlockAhead(L) [HostStepGpu::Awake, ~5 us CPU]
    Host->>GPU: Release GPU immediately (no sleep/wake penalty)
    Host->>SSD: startAhead(L): 320 experts, 8x coalesced, 1.5 MiB pread()
    par GPU Computes Block L-1 MoE + Block L Mixing (~65 ms)
        GPU->>GPU: MoE L-1 + Mixing L + Route L
    and SSD Prefetches Block L (~25-35 ms)
        SSD->>SSD: Fill 320 staging places (~71% of ~448 misses)
    end
    GPU->>Host: load(L, round=0)
    Host->>SSD: halt(ahead) & stage(all 320 prefetched places, p50 ~0.5 ms)
    Host->>GPU: moe_expert_load (repack 320 experts)
    GPU->>Host: load(L, round=1)
    Host->>SSD: Synchronous read of remaining ~128 misses (4 MiB pread)
    Host->>GPU: moe_expert_load (repack ~128 experts)
    Note over GPU,SSD: 2 rounds total (0 empty 3rd-round host steps / dispatches)
```

### Engineering Mechanics

1. **8-Expert Page-Aligned Coalescing (`40dde1cc`):**
   - `F_NOCACHE` uncached I/O on macOS bypasses the unified buffer cache (cutting CPU cost per GB by ~2×) **only** when file offsets and memory destinations are 16 KiB page-aligned (`kHostPageBytes`).
   - For Flash-Next `Q2_0`, one projection of one expert is `153,600 B` (`9.375` pages). Coalescing `kPrefillAheadMaxCoalesce = 8` consecutive experts yields `8 × 153,600 B = 1,228,800 B = 75` **exact 16 KiB pages** per projection (`225` exact pages across gate/up/down), eliminating all page-boundary re-reads.
   - **Place-Overlap Safety:** Coalesced runs pack experts tightly at `stagedBytes` (`460,800 B`) `< placeBytes` (`540,672 B`), meaning expert `k` can overlap place `k - 1`. In `stage()`, whenever *any* expert in a coalesced group is routed, all `group.count` places are reserved (`taken[group.place + k] = 1`), `due` is clamped by `freePlaces`, and `countAhead()` credits `group.count`.

2. **1.5 MiB Prefill Piece Size (`c11492bb`):**
   - Raised `kPrefillAheadPieceBytes` from `512 KiB` to `1536 KiB` (`1.5 MiB`) so every `1.17 MiB` 8-expert coalesced projection issues as **1 `pread()`** instead of 3, cutting prefill read-ahead syscalls by **3×** (`288 -> 96` per block across 14 reader threads).

3. **Eliminating GPU Sleep/Wake Stalls (`511d3add`, `-82.2 ms`):**
   - `readBlockAhead()` executes only ~5 µs of CPU list building before `startAhead()` spawns async SSD readers, yet ran with `HostStepGpu::Idle` (causing 47 GPU sleep/wake transitions per prefill chunk). Switching to `HostStepGpu::Awake` cut `fused - separate` overhead from `1023.1 ms` to `940.9 ms` (`-8.0%`) and dropped live `resume_ms p50` to `0.256–0.512 ms`.

4. **Full 32-Row Single-Lane Staging (`c11671bf`, `240 -> 320` Places):**
   - Single-lane live serving (`--max-concurrent-requests 1`) had clamped `expertCycleRows` to `24` (`240` places = ~55% prefill coverage). Restoring `expertCycleRows = ExpertStore::cycleRows()` (`32` rows = `320` places, `450 MiB` staging) adds **+80 prefetched experts/block** (~71% coverage, cutting synchronous Round-1 misses from `~208` to `~128` = **`-38%`**), driving live 5-min PP from `294.9 -> 316.7 tok/s` and peak live PP to **`454.8 tok/s`**.

5. **2-Round Prefill via `4/5` Staging (`2a24f94a` → `e9601952`):**
   - With `320` places, `roundPlaces = 3/4 * 320 = 240` forced `ceil(512 / 240) = 3` rounds, emitting 48 empty 3rd-round host steps + 48 `moe_expert_load` dispatches per chunk.
   - Raising `roundPlaces` to `4/5` (`256 / 320` places) drops to **`ceil(512 / 256) = 2` rounds/block** while keeping 64 free places for inter-round read-ahead (`-22.3 ms` fused prefill, `-24.9 ms` host overhead, live host samples/load `2.66 -> 2.06`).

6. **ARC Scan Protection (`fced76b0`) & Adaptive Per-Layer Decode Precision Gating (`128565cd`, `2637aea8`, `c11671bf`):**
   - All prefill loads (`rows > cycleRows`) are marked `scan = true` so prompt scans never evict hot decode working sets from ARC T1/T2.
   - Each block maintains an online EWMA of decode read-ahead precision (`decay = 0.96`):
     - Layers with `precision < 0.35` skip decode read-ahead except for a `1-in-16` recovery probe.
     - Active layers scale cumulative routing-mass cutoff smoothly: `massShare = clamp(0.35 + 0.52 * precision, 0.45, 0.74)` with row-scaled per-expert floor `min(0.032, 0.125 / rows)` across `kDecodeAheadReaders = 8` (`256 KiB` pieces).
     - Live decode read-ahead precision climbed from **`70.3%` → `74.7%`**, max decode host `work_ms` fell from `42.6 ms` → `16–17 ms`, and decode SSD reads dropped `-6.8 MiB/cycle`.

---

## 4. Pillar 3: Threadgroup-Staged `Q2_0` Repack (`moe_expert_load`)

**File:** [`runtime/metal/kernels/shared/gguf_repack.metal`](../runtime/metal/kernels/shared/gguf_repack.metal)
**Commit:** `07d7b227`

### Architectural Design
Repacking `Q2_0` weights converts native GGUF rows (`18 B` per 64-weight block: `2 B` half scale `d` + `16 B` 2-bit codes) into Splash's `QUANT_TILE_ROWS = 32` planar layout (`plane0`: `8 B` per 32-group, `meta`: `half d` per 64-group). The generic path suffered from strided scalar device reads (~55 GB/s).

The dedicated `Q2_0` threadgroup-staged fast path processes `32 rows × up to 16 blocks` per tile:
- **Zero-Bank-Conflict TG Tile (`9.1 KiB` → 3 TGs/core):** `uint stage[32][73]` holds `32 rows × 72 uints` (`288 B/row`) with a `+1 uint` stride padding so both row-major stores and column-major transposed reads hit 32 distinct banks.
- **Coalesced `uint4` Loads:** 128 threads load `32 × 288 B = 9,216 B` via 16-byte `uint4` transactions (`8` loads/thread). For single-span `down` projections (`rowBytes == 288`), all 32 rows are flat-contiguous in memory, eliminating per-row offset math.
- **Measured Results (Bytewise Exact):**
  - `gguf-moe-benchmark repack`: **`62.7–63.3 GB/s` native** (~84% M5 DRAM peak), **`-10.2%` to `-18.5%`** faster.
  - `decode-profile`: prefill `moe_expert_load` `338.05 -> 293.03 ms` (`-13.3%`, down to `286.63 ms` in `e9601952`), decode `9.14 -> 7.84 ms` (`-14.3%`).

---

## 5. Pillar 4: MoE INT8 Prefill Pipeline, Kernel Fusion & Glue Kernels

**Files:** [`runtime/metal/kernels/common/gguf_prefill_int8_tile.h`](../runtime/metal/kernels/common/gguf_prefill_int8_tile.h), [`runtime/metal/kernels/shared/moe_int8.metal`](../runtime/metal/kernels/shared/moe_int8.metal), [`runtime/metal/kernels/shared/moe.metal`](../runtime/metal/kernels/shared/moe.metal), [`runtime/metal/kernels/shared/gguf_float.metal`](../runtime/metal/kernels/shared/gguf_float.metal), [`runtime/metal/abi/MoE.h`](../runtime/metal/abi/MoE.h), [`runtime/ops/MoE.cpp`](../runtime/ops/MoE.cpp)
**Commits:** `2954b477`, `9f265b5f`, `68cdcb62`, `786e5956`, `4b6e7802`, `2637aea8`, `2a24f94a`, `dd370025`, `3779ad89`

### MoE Prefill Dataflow

```mermaid
flowchart LR
    R["Router: gguf_float_na2_* (2-part NA, -19%)"] --> G["moe_group_routes_e512 (SHARED / RESIDENT_ROUTED / LOADED)"]
    G --> S["1. MOE_TILES_SHARED (BF16 gather + compute, indirect grid)"]
    S --> Q["2. gguf_prefill_int8_quantize (bfloat2 + simd_shuffle_xor + uint, -7.1%)"]
    Q --> GI1["3. moe_gather_int8 + fused gate_up+quantize + down [RESIDENT_ROUTED]"]
    GI1 --> LD["4. ExpertStore 2-Round Load + TG-staged moe_expert_load"]
    LD --> GI2["5. Reuse inputCodes/inputScales -> moe_gather_int8 + fused gate_up+quantize + down [LOADED]"]
    GI2 --> C["6. moe_combine (bfloat4, 64-thread TG, -25%)"]
```

### Bit-Level & Kernel-Level Innovations

1. **Branchless `Q2_0` INT8 `matmul2d` (`2954b477`, `9f265b5f`, `68cdcb62`, `786e5956`):**
   - `prefill_int8_accum<2>` unpacks four 2-bit codes `{0,1,2,3}` into signed `int8_t` `{-1,0,1,2}` in two instructions with zero cross-byte borrow:
     ```metal
     const uint bits = (s & 0x0303u) | ((s & 0x0C0Cu) << 14);
     const char4 quad = as_type<char4>((bits + 0x7F7F7F7Fu) ^ 0x80808080u);
     ```
   - Feeds Metal 4 hardware `mpp::tensor_ops::matmul2d` (`16×32×16` INT8 fragments), folding `sa * d` once per 64-element group.
   - Lowered activation threshold to `2` routes/expert (`68cdcb62`), specialized `<=16`-row tiles to skip `acc1` and issue single `uint4` activation loads (`-7.6%` to `-28.8%`), and hoisted clamped row pointers `c00..c11` for `>16`-row tiles.

2. **Fused 64-Column `moe_expert_int8_gate_up` + Inline INT8 Quantization (`4b6e7802`, `2a24f94a`):**
   - Fused `gate` and `up` into one 128-thread (4-simdgroup) tile covering 64 output columns, writing `SiLU(gate) * up` into a `4 KiB` threadgroup `park[32][64]` buffer and immediately quantizing into INT8 `codes` + `scales` inside the epilogue.
   - Eliminated the separate `gguf_prefill_int8_quantize` dispatch and **`28.8 MB/layer` (`1.38 GB/chunk`)** of BF16 intermediate DRAM round-trips (`-3.1%` to `-5.0%` MoE prefill).

3. **Resident `Q2_0` Experts on INT8 Path with Indirect Grids (`dd370025`, `-81.95 ms`):**
   - Split `MoeTileCount` into `MOE_TILES_SHARED`, `MOE_TILES_RESIDENT_ROUTED`, and `MOE_TILES_LOADED` with GPU-written indirect grids, moving resident `Q2_0` routed experts onto `addInt8Experts` and reusing `inputCodes`/`inputScales` in `addRouted` (`-9.3%` MoE compute+gather).

4. **Register-Transposed INT8 Activation Quantization (`3779ad89`, `-7.1%`):**
   - Replaced scalar scattered stores in `gguf_prefill_int8_quantize` and `moe_expert_int8_gate_up`'s epilogue with 32 coalesced `bfloat2` loads, a single `simd_shuffle_xor(p16, 8)` register transpose into `prefill_int8_position(quant_slot(e))` order, and 16 coalesced `uint` stores (`117.46 -> 109.08 ms`, bit-for-bit identical):
     ```metal
     const uint p16 = (uint(uchar(q0)) & 0xFFu) | ((uint(uchar(q1)) & 0xFFu) << 16);
     const uint partner = simd_shuffle_xor(p16, 8);
     if ((lane & 15u) < 8u)
       reinterpret_cast<device uint *>(codes + at)[(lane >> 4) * 8u + (lane & 15u)] = p16 | (partner << 8);
     ```

5. **MoE Glue & Router Kernels (`2637aea8`):**
   - `moe_combine`: 64-thread TG, `bfloat4` vectorized accumulation, 4-way unrolled route loads (`-25.1%` prefill, `-31%` to `-37%` decode).
   - `moe_gather_int8` / `moe_gather_rows`: coalesced scale writes, TG-cached `src_rows`, tile-range filtering (~85% less work on `moe_gather_rows`).
   - 2-part neural-accelerator router GEMM (`gguf_float_na2_*`): `-18.3%` to `-19.3%` router latency.

---

## 6. Pillar 5: Dense INT8 Prefill & Mixed-Format Fused Projections

**Files:** [`runtime/metal/kernels/prefill/gguf_prefill_int8.metal`](../runtime/metal/kernels/prefill/gguf_prefill_int8.metal), [`runtime/ops/KernelSelection.cpp`](../runtime/ops/KernelSelection.cpp), [`runtime/ops/LinearGguf.cpp`](../runtime/ops/LinearGguf.cpp)
**Commits:** `eccb529e`, `9a93d1b1`

1. **128-Row Double-Buffered TG-Staged INT8 Kernels (`eccb529e`):**
   - Added `prefill_int8_q3k_staged128` (`-12.8%`) and `prefill_int8_iq4xs_staged128` (`-11.1%`, 16-byte TG-cached `iq_lut`).
   - 8 simdgroups (`256` threads = `4` row-slices × `2` col-slices) cooperatively unpack `64` columns × `4` `cx` slots into double-buffered TG memory (`w_stage[2][16][64]` = `8 KiB` for `Q3_K`, `w_stage[2][8][64]` = `4 KiB` for `IQ4_XS`) with **1 barrier per group**, halving weight DRAM reads and dequant ALU across the 4 row-slices.

2. **Mixed-Format Fused Projection INT8 Dispatch (`9a93d1b1`, `-22.45 ms`):**
   - Previously, `unitFormats()` required *every* segment of a fused projection to support INT8 (`&=`), trapping 19 `IQ4_XS` (`76.6 ms`), `Q3_K` (`61.0 ms`), and `Q2_0` (`23.0 ms`) segments on BF16 `prefill128` whenever fused alongside `Q4_K`/`Q5_K`/`Q6_K`.
   - Switched selection to `|=` and updated `Linear::addGgufPrefillInt8` to dispatch INT8-capable segments on `gguf_prefill_int8_*` and remaining segments on BF16 `gguf_prefill_*` (preserving format grouping for plain projections). Eliminated 100% of BF16 `Q3_K`/`IQ4_XS`/`Q2_0` fallback dispatches.

---

## 7. Pillar 6: Sparse Attention (QSA), Block Indexer, GDN Scan & HyperConnection

**Files:** [`runtime/metal/kernels/shared/block_indexer.metal`](../runtime/metal/kernels/shared/block_indexer.metal), [`runtime/metal/kernels/common/sparse_attention_tile.h`](../runtime/metal/kernels/common/sparse_attention_tile.h), [`runtime/metal/kernels/shared/sparse_attention.metal`](../runtime/metal/kernels/shared/sparse_attention.metal), [`runtime/metal/kernels/prefill/gdn.metal`](../runtime/metal/kernels/prefill/gdn.metal), [`runtime/metal/kernels/shared/hyper_connection.metal`](../runtime/metal/kernels/shared/hyper_connection.metal)
**Commits:** `2954b477`, `8edbc43c`, `0f0e300b`, `6e18c7af`, `08a1a5a2`

- **Block Indexer (`2954b477`, `0f0e300b`, `-40%`):** `16×64` tile with device-memory queries in `block_indexer_score`.
- **Sparse QSA Attention (`8edbc43c`):** 2-part tiles, zero-block skipping, and INT8 queries (`attention_q8q_sparse_kv2_g12`).
- **GDN Prefill Scan (`6e18c7af`):** 2-row-per-thread interleaving (`RowsPerThread = 2`, 16 key cols/lane) to hide `simd_shuffle_xor` latency and halve `q`/`k` loads, plus coalesced `bfloat4` TG output staging.
- **HyperConnection (`08a1a5a2`, `-43.1 ms` fused):** Vectorized `hyper_connection_norm_{loaded,quarters}` (`float2`/`bfloat2`, with `#pragma clang fp reassociate(off)` and sequential `+=` for bit-for-bit parity across `qwen4-kernels`) and `hyper_connection_mix` (64 threads/TG, `bfloat4`): `norm_loaded` `-6.1%`, `mix` `-1.7%`.

---

## 8. Final GPU Kernel Profile (`e9601952`, `decode-profile`)

### Prefill (`2048` rows — `4155.66 ms` fused / `492.8 tok/s`, `3209.50 ms` separate / `638.1 tok/s`, `2017` dispatches)
| Top Prefill Kernels | Calls | GPU ms | Share | Status After Sprint |
|---|---:|---:|---:|---|
| `moe_expert_int8_q20_gate_up` | 96 | 442.0 | 13.8% | Fused 64-col + inline INT8 quantize + vectorized epilogue |
| `gguf_prefill_int8_q3k_a` | 56 | 370.1 | 11.5% | 128-row double-buffered TG-staged + mixed-format enabled |
| `moe_expert_load` | 96 | 286.6 | 8.9% | TG-staged `Q2_0` `uint4` (`63 GB/s`) + 2-round prefill (`-48` calls) |
| `gguf_prefill_int8_iq4xs_a` | 45 | 272.3 | 8.5% | 128-row double-buffered TG-staged + mixed-format enabled |
| `prefill_gdn_scan_bf16_state` | 36 | 242.0 | 7.5% | 2-row interleaving + `bfloat4` output staging |
| `moe_expert_int8_q20_down` | 96 | 222.3 | 6.9% | Resident + loaded INT8 indirect grids + `<=16`-row `uint4` |
| `gguf_prefill_int8_q80_a` | 194 | 199.9 | 6.2% | INT8 64-row tile (optimal for small-`N` dispatch mix) |
| `gguf_prefill_q4k_a` | 26 | 144.8 | 4.5% | BF16 `prefill128` (proven faster than INT8 for `Q4_K`) |
| `hyper_connection_combine` | 96 | 130.4 | 4.1% | ~99 GB/s (~100% M5 DRAM bandwidth peak) |
| `gguf_prefill_int8_quantize` | 311 | 111.5 | 3.5% | `bfloat2` + `simd_shuffle_xor` + coalesced `uint` (`-7.1%`) |
| `hyper_connection_norm_loaded` | 97 | 107.1 | 3.3% | Vectorized `float2`/`bfloat2` (`-6.1%`) |
| `attention_q8q_sparse_kv2_g12` | 12 | 84.8 | 2.6% | 2-part tiles + block skipping + INT8 queries |

### Decode (`B1` Speculative Verify — `82.43–83.34 ms` fused, `69.88 ms` GPU compute/cycle)
| Top Decode Kernels | Calls | GPU ms | Share |
|---|---:|---:|---:|
| `gguf_decode_fused_m16` | 48 | 10.6 | 15.1% |
| `moe_expert_gguf_m8_gate_up_mixed` | 68 | 9.4 | 13.4% |
| `moe_expert_load` | 48 | 8.8 | 12.7% |
| `moe_expert_gguf_m8_down` | 96 | 6.3 | 9.1% |
| `gguf_decode_q5k_m8_a_f32` *(lm_head)* | 3 | 5.6 | 8.0% |
| `moe_expert_gguf_m8_gate_up` | 28 | 3.8 | 5.5% |

---

## 9. Verification & Correctness Gates

Every optimization was validated against strict numerical, structural, and live-serving gates before committing:
- **Projection & INT8 Accuracy:** `gguf-projection` (all 49 formats, `int8 prefill`, `int8 prefill edges`: worst added relative RMS `< 0.0042`), `linear-plan` (`PASS`).
- **MoE & Repack Exactness:** `gguf-moe-e512` (`PASS`), `gguf-moe-benchmark repack` (bytewise exact vs scalar reference).
- **Sequence & Residual Exactness:** `qwen4-kernels` (`PASS`, bit-for-bit parity via `#pragma clang fp reassociate(off)`), `gdn-metal` (`PASS`, `< 1.3` ULP / `< 8.7e-8` state error).
- **End-to-End Deterministic Digest:** `decode-profile` output digest verified bit-for-bit identical across all non-precision-changing optimizations (`940608ad312da24b` through `c11492bb`, `5fb98280a2e86f73` after `9a93d1b1` through `e9601952`).
- **Live Server Soak:** Multi-run verification on real traffic up to `60K–74K` context (`0` errors, `0` failures, `0` cancellations, `0` KV spills).

---

## 10. Negative Results & Hardware Boundaries (Tested & Reverted)

| Experiment | Measured Result | Root Cause on Apple M5 |
|---|---|---|
| `Q4_K` INT8 prefill (`gguf_prefill_int8_q4k_a`, 3 variants) | `13.57–21.11 ms` vs `9.78 ms` BF16 | Per-32-group `-dmin * mn` requires extra `sum_qa` reduction + 2nd FMA, hitting register/occupancy cliff |
| `Q8_0` 128-row TG-staged INT8 (`prefill_int8_q80_staged128`) | `+7.9%` slower relative to `IQ4_XS` | 194 `Q8_0` dispatches include many small-`N` layers where 128-row TGs under-utilize 8 cores and add a barrier every 32 inputs |
| `prefill_gdn_scan` register-reduction rewrite | `+0.5%` (flat) | Bound by per-token `simd_shuffle_xor` recurrence chain, not register occupancy |
| `Q3_K` / `IQ4_XS` row-pointer hoisting + `uint2` loads | `+0.8 ms` / `+2.6 ms` | Compiler already hoisted `Q3_K`; `uint2` added 8 live registers on `IQ4_XS` |
| `expertOutput` / `groupedInput` aliasing (`af4acc29`) | Reverted (`5fdfb4a6`) | Streamed `MOE_TILES_RESIDENT` and `MOE_TILES_LOADED` overlap lifetimes |
| Padded TG stride (`KS + 4`) in `gguf_staged_tile.h` | `-1.5%` dense, hung MoE `m64` | Broke `moe_gguf.metal` `kStagedSimdgroupStage` `park` aliasing |
| 16-row/TG grid flip in `gguf_prefill_int8_quantize` | `+71.8 ms` (`117.5 -> 189.3 ms`) | Destroyed row-sequential DRAM locality on `input` and `codes` |
| 64-thread `float4` `hyper_connection_combine` | `+1.77 ms` slower | Already at ~99 GB/s (~100% M5 DRAM peak); fewer threads lowered latency hiding |
| `uint4` loads on `>16`-row `prefill_int8_accum<2>` | Slower | Extra live activation registers across 4 `t`-steps spilled occupancy |
| `half4 select` `Q2_0` dequant / `MOE_COLUMN_ROWS = 4u` | Slower | Higher ALU/register pressure than bit-manipulation unpack |
| `ExpertStore` `320 -> 384` staging places (`ExpertStore.cpp`) | `+197.6 ms` fused prefill (`4155.7 -> 4353.3 ms`), decode misses `524 -> 529` | Extra staging memory evicted 68 resident expert slots (`2983 -> 2915`) and lengthened cold-SSD bursts; `320` places is the optimum |
| Chunked Parallel WY GDN Prefill (`gdn.metal` + `GDN.cpp`, 4 variants: single-pass `C=16`, 2-pass `C=32` `Rows=32/64`, 128/256 threads) | `311.2–1309 ms` vs `242.0 ms` scan (exact digest `5fb98280a2e86f73`) | On Apple M5, BF16 `matmul2d` is ~3× FP32 scalar ALU, which cannot amortize WY's 2× FLOPs (`492` vs `232` GFLOP), 110,592 triangular inversions, and `~4.3 GB` extra intermediate DRAM traffic |
| Round-0 MoE GPU compute overlapped with Round-1 SSD reads on **single-chunk 2048** prefill | `4159.47 ms` vs `4155.66 ms` (`+3.8 ms`, flat) | **NVMe SSD bandwidth ceiling on 2048:** 2048-row prefill misses `~21,600` `Q2_0` experts (`~29.9 GB` / `4.155 s` = **`~7.19 GB/s`** sustained `F_NOCACHE`). Hiding `~9.5 ms/layer` of Round-1 reads shortened `readBlockAhead(L+1)` by `~9.5 ms/layer`. **Major win on multi-chunk 4096-token groups (`parts.size() >= 2`):** where GPU time (`~133 ms/layer`) exceeds SSD time (`~86 ms/layer`), overlapping both `steps[0]` and `steps[1]` Round-0 MoE beside Round-1 reads (with `HostStepGpu::Awake` and a 20 MiB private FP32 `moe_combine_split` accumulator) cut 4096-token prefill from **`7061.5 -> 6574.8–6607.9 ms` (`580.1 -> 619.9–623.0 tok/s`, `-487 ms` / `-6.9%`)** with exact digest `5e31f76e1db4a5f7`! |

---

## 11. Chronological Commit Ledger (Last 48 Hours, 36 Commits)

| # | Hash | Date / Time (EST) | Pillar | Summary |
|---:|---|---|---|---|
| 1 | `c2a85f9e` | 11-26 03:23 | Config | Name the expert store Option 21 needs |
| 2 | `809e6686` | 11-26 03:59 | Config | Name the Option 21 expert store in launcher menu |
| 3 | `eb454aaf` | 11-26 09:19 | Merge | Merge upstream Splash from `incoai/splash` |
| 4 | `2954b477` | 11-27 10:21 | 1, 4, 6 | Option 21 memory headroom, QSA indexer scoring, `Q2_0` INT8 prefill |
| 5 | `9ac9caa0` | 11-27 10:32 | Docs | Document Option 21 +8 GiB / +16 GiB RAM scaling estimates |
| 6 | `9f265b5f` | 11-27 10:52 | 1, 4 | Enable streamed `Q2_0` INT8 MoE passes & alias INT8 MoE scratch |
| 7 | `06b5276a` | 11-27 10:54 | Docs | Option 21 optimization session summary |
| 8 | `68cdcb62` | 11-27 11:19 | 4 | Lower `Q2_0` MoE INT8 prefill threshold to 2 routes/expert |
| 9 | `90c2505c` | 11-27 11:36 | 1, 2 | Alias `TargetArena` phases (`-316 MiB`), lane-sized staging, trim decode read-ahead |
| 10 | `86641cc0` | 11-27 11:55 | 1, 2 | 2-chunk prefill groups, alias `GdnOutput`/`AttentionOutput`, tune `ExpertStore` |
| 11 | `27bc1240` | 11-27 12:08 | 1, 2 | Alias `PrefillArena` `Context*` (`-28` to `-48 MiB`), `kLongChunkRoutes = 6` |
| 12 | `fced76b0` | 11-27 12:20 | 2 | Treat all prefill expert loads (`> cycleRows`) as ARC scans |
| 13 | `af4acc29` | 11-27 12:36 | 1 | *(Reverted in #15)* Alias `expertOutput` with `groupedInput` |
| 14 | `eccb529e` | 11-27 13:02 | 5 | 128-row TG-staged INT8 prefill for `Q3_K` (`-12.8%`) & `IQ4_XS` (`-11.1%`) |
| 15 | `5fdfb4a6` | 11-27 13:07 | 1 | Revert `expertOutput`/`groupedInput` aliasing (streamed lifetime overlap) |
| 16 | `8edbc43c` | 11-27 14:40 | 6 | Sparse QSA attention 2-part tiles, block skipping, INT8 queries |
| 17 | `0f0e300b` | 11-27 15:04 | 6 | `block_indexer_score` `16×64` tile & device-memory queries (`-40%`) |
| 18 | `ff8321c3` | 11-27 15:13 | 1, 2 | Halve QSA prefill score batch (`-7 MiB`) & tighten decode cutoff to `0.78` |
| 19 | `6e18c7af` | 11-27 15:59 | 6 | GDN prefill scan 2-row-per-thread interleaving & coalesced output staging |
| 20 | `786e5956` | 11-27 16:50 | 2, 4 | INT8 MoE `<=16`-row tile specialization (`-7.6%` to `-28.8%`) & read-ahead tuning |
| 21 | `4b6e7802` | 11-27 17:15 | 4 | Fuse INT8 MoE `gate` + `up` into `moe_expert_int8_*_gate_up` |
| 22 | `128565cd` | 11-27 17:29 | 2 | Adaptive per-layer decode read-ahead precision EWMA gating |
| 23 | `2637aea8` | 11-27 21:25 | 2, 4 | Vectorized `moe_combine`, coalesced gathers, 2-part NA router, decode read-ahead tuning |
| 24 | `2a24f94a` | 11-27 22:08 | 2, 4 | Fuse INT8 quantization into `moe_expert_int8_gate_up` & `3/4`-staging rounds |
| 25 | `07d7b227` | 11-27 22:18 | 3 | TG-staged `Q2_0` `moe_expert_load` with coalesced `uint4` loads (`63 GB/s`) |
| 26 | `dd370025` | 11-27 22:45 | 4 | Run resident `Q2_0` experts on INT8 prefill path with indirect grids (`-82 ms`) |
| 27 | `08a1a5a2` | 11-27 23:07 | 6 | Vectorize `hyper_connection_norm` (`float2`/`bfloat2`) & `mix` (`bfloat4`) |
| 28 | `3779ad89` | 11-27 23:26 | 4 | Vectorize INT8 activation quantization (`bfloat2` + `simd_shuffle_xor` + `uint`) |
| 29 | `5371175e` | 11-28 00:01 | Docs | Document 30-hour performance changes & benchmark results |
| 30 | `40dde1cc` | 11-28 00:19 | 2 | Coalesce up to 8 consecutive experts in prefill read-ahead (`225` exact pages) |
| 31 | `511d3add` | 11-28 00:25 | 2 | Keep GPU awake (`HostStepGpu::Awake`) during `readBlockAhead` (`-82.2 ms`) |
| 32 | `c11492bb` | 11-28 00:29 | 2 | Match prefill read-ahead piece size to 8-expert projections (`1.5 MiB`) |
| 33 | `9a93d1b1` | 11-28 00:45 | 5 | Enable mixed-format INT8 prefill for fused projections (`-22.5 ms`) |
| 34 | `c11671bf` | 11-28 01:09 | 2 | Full 32-row single-lane staging (`320` places) & tighter decode read-ahead |
| 35 | `23176c85` | 11-28 01:26 | Docs | Append 2026-11-28 SSD overlap, mixed-format INT8 & live verification |
| 36 | `e9601952` | 11-28 01:28 | 2 | `4/5`-staging prefill rounds (`256/320` → 2 rounds/block, `-48` host steps/chunk) |
| 37 | `1906b828` | 11-28 01:38 | Docs | Publish 48-hour Option 21 performance architecture report |
| 38 | `f2e1e609` | 11-28 14:56 | Docs | Document WY GDN, single-chunk overlap & M5 NVMe SSD ceiling |
| 39 | `6367110b` | 11-28 15:02 | 2, 4 | Overlap `steps[0]` round-0 MoE beside round-1 SSD reads in multi-chunk 4096 prefill (`-268 ms`) |
| 40 | `ad61b5af` | 11-28 15:09 | 2, 4 | Dual-step round-0 MoE overlap (`moe_combine_split`) + `HostStepGpu::Awake` (`7061.5 → 6574.8 ms`, `-487 ms` / `623.0 tok/s`) |
| 41 | `d86d531a` | 11-28 20:07 | Docs | Document 4096-token overlap commits and `VerifyBudget` decode sweep |
| 42 | `c641997b` | 11-28 20:13 | 2 | *(Reverted in `d8b36f8a`)* Lower `kLongChunkRoutes: 8 → 2` & decode `massShare: 0.74 → 0.84` — regressed `228–307`-tok live PP (`3.0s → 4.3s`) and dropped prefill ahead precision (`85.3% → 66.6%`) under Zipf routing |
| 43 | `47fa59f7` | 11-29 13:28 | 2 | `512 KiB` decode read-ahead pieces + `12` readers + `SlotRecycler` `T2` decode-slot protection from prefill scans (`105.46 → 99.33 ms` B1 mean, `-7.2%` live `ms/cycle`) |
| 44 | `0994ad0e` | 11-29 15:16 | 1 | Quantize DFlash2 selector codebooks (`predecessor_codebook`, `successor_codebook`) from BF16 → `Q8_0` (`draft_select_edges_q80`, `242.5 → 128.8 MiB`, **`+113.7 MiB`** free RAM for experts, bit-exact digest `8b43f187f695db3d`) |
| 45 | `69bda626` | 11-29 15:30 | 2 | Pause speculative persistent-cache `WriteBehind` SSD writes (`copyDemandBytes() == 0`) while streamed-expert prefill is active (`engine: 488/488`, `engine-sim: 8/8`, **`+52%` live 46K–56K cold PP**: `308 → 470 tok/s`) |

---

## 12. Confirmed Hardware Ceilings & Remaining Opportunities

On `option20-best-pp-20261106`, the `0994ad0e` profiler build with a 4,896 MiB expert budget reached **646.6 tok/s** at 4,096-token grouped prefill (6,335 ms fused), **498.2 tok/s** at 2,048-token single-chunk prefill (4,111 ms), and **21.77–22.16 tok/s** at B1 decode (92.7–94.4 ms mean per cycle). At `69bda626`, live 46K–56K cold prefills reached **468.9–471.4 tok/s** and **430–432 tok/s** over five-minute intervals. Live median decode cycle time was **198.3–198.8 ms**, down from 221 ms in the earlier reference. The November 29–30 benchmark build used `7a69a55c` plus local edits and recorded **647.3 PP** for standalone 4K prefill and **18.3 TPS** for 40K HTTP decode. [Historical profiler and live results](../dev/benchmarks/qwen38-option21-perf-changes-30h-20261127.md) · [Benchmark revisions and binary checksums](../dev/benchmarks/qwen38-option21-retest-20261130.md#reproduction)

### Adaptive layer passes in 40K HTTP prefill

Two cold runs of the same 40,960-token prompt used ten groups with the same serving settings. The first ran **230 layer passes** at **513.4 tok/s**, and the second ran **468 passes** at **349.3 tok/s**. Expert reads stayed near 280 GB and neither run queued, spilled KV, or added system swap-outs. The first run moved from nominal to fair thermal state and the second ran entirely at fair. [40K timing breakdown](../dev/benchmarks/qwen38-option21-best-run-20261129.md#why-the-second-cold-run-took-longer)

The scheduler applies its 500 ms decode-gap target when sizing layer passes for grouped prefill, including when no other request is decoding. Slower measured layers can lead to smaller passes and more command boundaries. The 40K comparison leaves open how much the pass split contributed to the slowdown. A fixed-size pass comparison under matched thermal starting conditions would measure that effect. A test with competing decode would then check the latency trade-off. [Grouped prefill scheduling](../runtime/engine/Scheduler.cpp#L475)

In the November 30 head-to-head, clean `0994ad0e` and the current benchmark build had overlapping 2K decode rates with identical shaders and output digests. The launcher uses the current build's tested 16 GiB profile and explicitly selects automatic verification. [Clean revision comparison](../dev/benchmarks/qwen38-option21-retest-20261130.md#clean-revision-comparison) · [Launcher profile](../dev/benchmarks/qwen38-option21-retest-20261130.md#option-21-launcher-profile-on-the-16-gib-m5)

### Memory, storage, and kernel opportunities

1. **Larger `--expert-memory` (24–32 GiB+ Macs):** Every additional `+1 GiB` of resident expert cache cuts cold-SSD misses linearly during both prefill and decode, lifting prefill from the `~493 tok/s` NVMe ceiling toward the `638 tok/s` GPU compute ceiling.
2. **Lower On-Disk Expert Footprint (Sub-2-Bit / Compressed Storage):** Reducing per-expert SSD bytes directly reduces the `29.9 GB` per-chunk prefill read volume below the `7.19 GB/s` NVMe floor.
3. **Decode MoE Kernel Fusion (`moe_expert_gguf_m8_*` + `gguf_decode_fused_m16`, `~30%` decode GPU):** On warm cache / larger RAM machines where SSD misses vanish, decode GPU compute becomes the primary TPS limiter.

### Read-ahead scheduling avenues closed on December 1

Three Pillar 2 follow-ups were built and measured against the live Option 21 server: demand-read overlap that issues stage reads while ahead pieces are still in flight, an ahead-governor exposing the mass-share and skip-floor constants as environment variables, and decode read parallelism (`SPLASH_DECODE_AHEAD_READERS` 8 to 24, `SPLASH_DECODE_AHEAD_PIECE_KB` 256 to 2048). Demand-read overlap cuts host spins from 139 per stage call to 2.4 to 4.1 and cumulative join waits from 1.6 s to under 60 ms, with parity preserved across all 129 harness assertions, yet paired A/B runs move decode throughput by only 2 to 5 percent, within the noise between identical builds. Reader count and piece size change nothing: achieved SSD rate stays between 3.8 and 4.3 GB/s against a 6.2 GB/s measured ceiling, and no governor setting beat the defaults. The shipping engine is unchanged; the code and raw results stay in `build/validation/option2[123]*` and [the December 1 report](../dev/benchmarks/qwen38-option21-demand-read-20261201.md). Decode throughput is bounded by bytes per token and tokens per cycle, not by how wide the read window is.
