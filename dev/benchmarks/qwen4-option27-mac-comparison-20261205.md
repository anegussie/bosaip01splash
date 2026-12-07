# Estimated Qwen4 Option 27 Performance Across M5/M6 Macs (2026-12-05)

> **Note:** Only the **16 GB M5 Air** column below is directly measured on
> Qwen4 Option 27 (`qwen4-option27` commit `2c5a05b3`, `3456M` expert / `106.5 MiB`
> PLE / `8G` SSD cache; see [the December 4–5 Option 27 report](qwen4-option27-perf-20261204.md)
> and [the 32 GB M5 Air estimate](qwen4-option27-m5-32gb-estimate-20261205.md)).
> All **32 GB** and **48 GB** columns are analytical estimates anchored to those
> live 16 GB measurements and Splash benchmarks across M5/M6 hardware in
> [the performance overview](../../docs/performance.md#option-27-qwen4-on-a-16-gib-mac).

Configuration evaluated: `unsloth/Qwen4-35B-A3B-GGUF:UD-IQ3_XXS`,
`RadixArk/Qwen4-35B-A3B-Dflash2` draft, `int8` KV cache, `bf16` activations,
and one active request. Nominal rows assume `thermal_state = nominal`;
sustained fanless `thermal = fair` on MacBook Air models typically lowers clocks
by ~15–25%.

## Side-by-Side Comparison

| Metric | Measured **M5 Air 16 GB** (8-core GPU) | Est. **M5 Air 32 GB** (8–10-core GPU) | Est. **M6 MacBook 32 GB** (12-core GPU) | Est. **M5 Pro MBP 48 GB** (16–20-core GPU) |
| --- | ---: | ---: | ---: | ---: |
| **Usable Metal cap** | `9 GiB` | `~21–23 GiB` | `~21–23 GiB` | `~34–36 GiB` |
| **Routed experts in RAM (`10,240`)** | 21.1% (`2,165` slots) | **100%** (`~14.5 GiB`) | **100%** (`~14.5 GiB`) | **100%** (`~14.5 GiB`) |
| **PLE n-gram table (`10.73 GiB`)** | SSD (`106.5 MiB` cache) | SSD (`~200 MiB` cache) | SSD (`~200 MiB` cache) | **100% in RAM** (or SSD) |
| **Resident INT8 KV capacity** | `90,112` tokens | `140K–200K+` tokens | `140K–200K+` tokens | **`500K+` tokens** |
| **Cooling / sustained clocks** | Fanless (throttles) | Fanless (throttles) | Fan (Pro) / Fanless (Air) | **Active dual fans (no throttle)** |
| **Decode TPS (`~2.6–3.0` tok/cycle, nominal)** | **27–32 tok/s** | **65–85 tok/s** | **85–115 tok/s** | **120–160 tok/s** |
| **Decode TPS (sustained load)** | 24–28 tok/s | 55–72 tok/s | 85–110 (Pro) / 70–95 (Air) | **120–160 tok/s** |
| **Short cached turn TTFT (`~500` new tok)** | **~2.0–2.2 s** (`~240 tok/s`) | **~0.35–0.65 s** (`~800–1,250`) | **~0.28–0.45 s** (`~1,100–1,700`) | **~0.18–0.28 s** (`~1,800–2,700`) |
| **30K cold PP (nominal)** | **997.5 tok/s** (`30.1 s`) | **1,080–1,400 tok/s** (`21–28 s`) | **1,500–1,850 tok/s** (`16–20 s`) | **2,000–2,750 tok/s** (`11–15 s`) |
| **60K follow-up PP (`+30K` new tok)** | **861.7 tok/s** (`34.7 s`) | **930–1,200 tok/s** (`25–32 s`) | **1,250–1,600 tok/s** (`19–24 s`) | **1,650–2,300 tok/s** (`13–18 s`) |

## Key Differences by Machine

1. **M5 Air 32 GB vs Measured M5 Air 16 GB:**
   - Moving from 16 GB to 32 GB holds **100% of all `10,240` routed experts**
     in RAM (`~14.5 GiB`), eliminating NVMe SSD expert streaming (`21.1%` →
     `100%` hit rate) and `memory_pressure = warning` swap contention.
   - Expected result: **~2.3–2.5× faster decode** (`65–85 tok/s` nominal) and
     **~3–5× lower cached-turn TTFT** (`~0.35–0.65 s` instead of `~2.1 s`),
     while 30K/60K cold prefills improve `+10–40%` depending on 8-core vs
     10-core GPU. Fanless throttling (~15–25% under sustained load) still
     applies.
2. **M6 MacBook 32 GB vs M5 Air 32 GB:**
   - Same 100% routed-expert residency with the `10.73 GiB` PLE n-gram table on
     SSD (`<0.5%` decode overhead).
   - Stepping up to a **12-core M6 GPU** lifts nominal decode to
     **~85–115 tok/s** and 30K cold PP to **~1,500–1,850 tok/s** (`~16–20 s`).
     Active cooling on a Pro-chassis M6 avoids the fanless Air's sustained
     thermal drop; a fanless Air-chassis M6 settles closer to `~70–95 tok/s`
     sustained.
3. **M5 Pro MacBook Pro 48 GB vs Both 32 GB Macs:**
   - Roughly **2× memory bandwidth** (`~307 GB/s` vs `~153 GB/s`), **16–20 GPU
     cores**, and **active dual-fan cooling** drive sustained **~120–160 tok/s**
     decode and **~2,000–2,750 tok/s** 30K cold prefill (`~11–15 s` TTFT) with
     sub-300 ms cached turns and zero thermal throttling.
   - **48 GB RAM headroom:** Holds the entire Qwen4 model *including* the
     `10.73 GiB` PLE n-gram table in RAM with `>500K` resident KV tokens, or
     supports stepping up to higher-precision quants (`UD-IQ4_XS` / `Q4_K_M`)
     fully RAM-resident (~`95–130 tok/s`).
