# Estimated Qwen4 Option 27 Performance on a 32 GB M5 MacBook Air (2026-12-05)

> **Note:** Only the 16 GB M5 Air column below is measured (on `qwen4-option27`
> commit `2c5a05b3` with `3456M` expert memory / `2,165` slots, `106.5 MiB` PLE,
> `9G` Metal cap, and `8G` SSD cache; see
> [the December 4–5 Option 27 report](qwen4-option27-perf-20261204.md) and
> [the performance overview](../../docs/performance.md)). The 32 GB M5 Air
> columns are analytical estimates derived from those live measurements and the
> 8-core M5 GPU kernel timings.

## 1. Memory Fit on 32 GB Unified Memory

Configuration: `unsloth/Qwen4-35B-A3B-GGUF:UD-IQ3_XXS`,
`RadixArk/Qwen4-35B-A3B-Dflash2` draft, `int8` KV cache, `bf16` activations,
one active request, and an `~21–23 GiB` Metal allocation cap (versus `9 GiB`
on 16 GB):

| Memory component | 16 GB M5 Air (`9G` cap, measured) | 32 GB M5 Air (`~21–23 GiB` cap, est.) |
| --- | ---: | ---: |
| Non-expert target + draft weights | ~2.63 GiB | ~2.63 GiB |
| Fixed runtime / scratch / staging | ~1.93 GiB | ~1.93 GiB |
| PLE n-gram row cache (10.73 GiB on SSD) | 106.5 MiB (`1,048,576` rows) | ~198.5 MiB (`2,097,152` rows) |
| Resident INT8 KV budget | ~0.93 GiB (`90,112` tok) | ~1.5–2.0 GiB (`140K–200K+` tok) |
| Routed experts (`10,240` total) | **3.37 GiB (`2,165` slots = `21.1%`)** | **~14.0–15.5 GiB (`10,240` slots = `100%`)** |
| SSD expert streaming needed | **~78–85% of routed experts** | **0% (100% RAM-resident)** |

Because all `10,240` routed experts fit inside the 32 GB Metal budget, Splash
avoids NVMe SSD expert streaming completely (`0` expert misses, `0` expert
disk-staging contention), eliminates `memory_pressure = warning` / swap pressure
during normal operation, and keeps only the `10.73 GiB` `per_layer_token_embd`
row table on SSD (`<0.5%` decode overhead with a ~2M-row RAM cache).

## 2. Measured 16 GB vs Estimated 32 GB M5 MacBook Air

*(Main rows assume `thermal_state = nominal`; sustained fanless
`thermal_state = fair` typically throttles M5 Air GPU clocks by ~15–25%.
Higher-memory 32 GB M5 Air models commonly pair with the **10-core GPU** vs the
measured **8-core GPU** baseline.)*

| Metric | Measured 16 GB M5 Air (8-core GPU, 21.1% experts) | Est. 32 GB M5 Air (8-core GPU, 100% experts) | Est. 32 GB M5 Air (10-core GPU, 100% experts) |
| --- | ---: | ---: | ---: |
| **Decode TPS (`~2.6–3.0` tok/cycle, coding)** | **27–32 tok/s** | **65–78 tok/s** (~2.3×) | **70–85 tok/s** (~2.5×) |
| **Decode TPS (sustained `thermal = fair`)** | 24–28 tok/s | **55–65 tok/s** | **60–72 tok/s** |
| **Short cached turn TTFT (`~500` new tok)** | **~2.0–2.2 s** (`~240 tok/s`) | **~0.45–0.65 s** (`~800–1,050 tok/s`) | **~0.35–0.55 s** (`~950–1,250 tok/s`) |
| **Tiny cached turn TTFT (`~50` new tok)** | **~0.75 s** (`~64 tok/s`) | **~0.12–0.20 s** | **~0.10–0.18 s** |
| **30K cold PP** | **997.5 tok/s** (`30.1 s` TTFT) | **1,080–1,150 tok/s** (`~26–28 s`) | **1,250–1,400 tok/s** (`~21–24 s`) |
| **60K follow-up PP (`+30K` new tok)** | **861.7 tok/s** (`34.7 s` TTFT) | **930–1,000 tok/s** (`~30–32 s`) | **1,050–1,200 tok/s** (`~25–29 s`) |
| **Resident INT8 KV capacity** | `90,112` tokens | **140K–200K+ tokens** | **140K–200K+ tokens** |

## 3. Derivation Notes

1. **Decode (~2.3–2.5× speedup):** On the 8-core M5 at 16 GB, `decode-profile`
   measured `77.11 ms` median (`85.14 ms` mean) fused wall time per `B1` verify
   cycle (`~2.62` accepted tok/cycle, `32.56 ms/tok` ≈ `30.7 tok/s`), while pure
   un-stalled GPU execution was `44.68 ms` including `6.51 ms` in
   `moe_expert_load`. Removing SSD expert read waits (`~32–40 ms/cycle`) and
   `moe_expert_load` (`6.51 ms`) lowers per-cycle latency to `~38–40 ms` on
   8 GPU cores (`~34–37 ms` on 10 GPU cores, primarily memory-bandwidth bound),
   yielding **~65–85 tok/s** at `2.6–3.0` tokens/cycle.
2. **Short cached turns (3–5× lower TTFT):** On 16 GB, a `~500`-token cached
   suffix pays a fixed `~2.0 s` floor to read `~11 GiB` of missing routed
   experts from SSD (`~220–280 tok/s` reported PP). Holding all experts in RAM
   removes that SSD read floor, cutting cached TTFT from `~2.1 s` to
   `~0.35–0.65 s` and raising effective short-turn PP to `~800–1,250 tok/s`.
3. **30K / 60K cold PP (+10–15% on 8-core, +25–40% on 10-core):** In the
   measured `29,825`-token cold run on 16 GB (`997.5 tok/s`), SSD expert reads
   were 99.5% overlapped with GPU compute (`150.3 ms` `prefill.host_steps.work_ms`
   over `29.9 s`). Consequently, 32 GB gains on long cold prefills come
   primarily from removing `moe_expert_load` (`7.7%` of 2,048-row GPU time) and
   from moving from 8 to 10 GPU cores on prefill compute.
4. **Thermals:** Because the M5 MacBook Air is fanless, sustained multi-minute
   inference can still step down to `thermal_state = fair` (~15–25% lower
   clocks). Eliminating `~145 MB/output token` of NVMe SSD traffic and OS swap
   reduces controller power/heat compared to 16 GB, extending `nominal`
   operation before throttling begins.
