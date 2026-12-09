# Option 21 demand-read and read-parallelism validation, December 1, 2026

Decision: **nothing merged**. The shipped staging path in `runtime/model/ExpertStore.cpp` is unchanged, and the served binary stays at checksum `c606b9b5171b79a9ed1915e3dd99e5fb023b684d7048dacba5f3f28e04ed7ea7`. Three candidate experiments (demand-read overlap, an ahead-read governor, decode read parallelism) were built, measured against the live server and left in `build/validation/` as reference only.

Serving profile for every arm: `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0` with DFlash2, 98,289 token ceiling, `--expert-memory 5,133,828,096`, `--prefill-chunk-tokens 2048`, bf16 state, persistent cache on, one concurrent request, Apple M5, 16 GiB unified memory. Arms are launched through the normal launcher by swapping `build/splash` and restoring it afterwards; each arm runs the November 29 cold request bodies with a per-pass tag so nothing hits a warm cache. [Raw results](qwen38-option21-demand-read-20261201-raw/) · [full notes](qwen38-option21-demand-read-20261201-raw/findings-full.md)

## 1. Demand-read overlap removes host stalls, but not decode time

The option 21 candidate lets a stage call issue demand reads while read-ahead pieces are still in flight, instead of waiting for them. Engine counters from the profiled builds (`SPLASH_EXPERT_STAGE_PROFILE=1`, cumulative over four arms of six probes):

| arm | stage calls | overlap events | spins/call | join wait |
|---|---:|---:|---:|---:|
| stock-1 | 14,496 | 0 | 139.4 | 1,614 ms |
| candidate-1 | 13,728 | 6,235 (45%) | 4.1 | 39.5 ms |
| stock-2 | 14,784 | 0 | 122.5 | 937 ms |
| candidate-2 | 14,240 | 5,381 (38%) | 2.4 | 60.9 ms |

Host spinning drops by about 40x and join waiting by about 25x. That is real work removed, and parity holds: stock and candidate test builds fail exactly the same 129 assertions, normalized FAIL lists identical line for line.

It does not buy throughput. Decode wall time moved 16.70 s to 16.44 s for 256 tokens, a 1.6% delta with t = 0.74 across four arms. Bytes per token did not change.

Paired single-session repeats (three rounds, arms interleaved A/B/A/B/A/B inside one machine session so thermal drift cancels):

| session | stock | overlap candidate | delta |
|---|---:|---:|---:|
| paired, 3 rounds (6 probes each) | 15.48 / 15.56 / 15.12 | 16.36 / 15.86 / 15.82 | +0.63 tok/s, sd 0.31 |
| paired, 2 rounds (4 probes each) | 15.20 / 15.60 | 16.07 / 16.10 | +0.68 tok/s |
| piece sweep, 2 rounds (4 probes each) | 16.13 / 15.43 | 17.20 / 16.17 | +0.95 tok/s |

Every one of the seven paired comparisons is positive, but the effect is 2 to 5 percent and the noise between two identical builds is about 1 tok/s. The mechanism is worth keeping in mind; the number is not large enough to justify changing the shipping engine today.

## 2. Ahead-read governor knobs do not beat the defaults

`SPLASH_AHEAD_MASS_BASE`, `SPLASH_AHEAD_MASS_SLOPE`, `SPLASH_AHEAD_MASS_MIN`, `SPLASH_AHEAD_MASS_MAX`, `SPLASH_AHEAD_MIN_SHARE`, `SPLASH_AHEAD_MIN_SHARE_SCALE`, `SPLASH_AHEAD_SKIP_FLOOR`, `SPLASH_AHEAD_NOISY_FLOOR` and a byte-precision variant of the precision estimate were swept against the live server, four requests per arm:

| arm | mean tok/s | SSD GB/s | MB/token | ahead waste |
|---|---:|---:|---:|---:|
| stock | 14.93 | 3.74 | 257.3 | 23.5% |
| defaults | 15.43 | 3.78 | 273.1 | 23.6% |
| read-ahead off (`skip_floor 1.0`) | 14.88 | 3.58 | 266.1 | 27.3% |
| tight (mass max 0.45, min share 0.06) | 14.83 | 3.59 | 270.4 | 27.2% |
| byte precision | 14.70 | 3.51 | 281.8 | 25.3% |

Cutting speculation costs throughput, so the ahead read is earning its bytes. No retuning of the mass share or skip floor improved on the current defaults.

## 3. Read parallelism is flat: more readers and bigger pieces do nothing

Two decode-only knobs were added to a tuned build, `SPLASH_DECODE_AHEAD_READERS` (default 12, capped at 32) and `SPLASH_DECODE_AHEAD_PIECE_KB` (default 512), then swept:

| readers | piece KB | mean tok/s | SSD GB/s |
|---|---:|---:|---:|
| 8 | 512 | 15.00 | 3.80 |
| 12 (default) | 512 | 15.57 | 3.78 |
| 16 | 512 | 15.47 | 3.96 |
| 24 | 512 | 14.55 | 3.83 |
| 12 | 256 | 15.80 | 3.98 |
| 12 | 1024 | 16.07 to 16.10 | 4.16 to 4.28 |
| 24 | 1024 | 15.63 to 16.05 | 4.02 to 4.28 |
| 12 | 2048 | 16.20 to 16.62 | 4.04 to 4.42 |

Direct reads of the 37.6 GB model blob reach 3.98 GB/s on one thread, 5.42 GB/s on eight threads at 1.5 MB chunks and 6.19 GB/s on eight threads at 256 KB chunks. Decode never exceeds 4.3 GB/s no matter how wide the issue window is, which confirms the [November 30 headroom analysis](qwen38-option21-headroom-analysis-20261130.md): the loop is limited by what must be read and by when routes are known, not by how many reads can be in flight.

A representative profiled session from the last arm makes the same point in cycle terms: 157,376 stage calls, 66,638 overlapped (42%), 29 waits, 1,552,673 spins (9.9 per call), 242,070 ms of stage time of which 240,019 ms is the read issue itself, and only 818 ms of join waiting. Once joins are gone, stage time is the read, and widening the window does not shorten it.

## 4. What is still open

- Bytes per token, not scheduling. Decode TPS is nearly flat between 4K and 40K context (16.7 s vs 16.5 s for 256 output tokens) while attention work grows tenfold, so experts decide the rate. Decode hit rate is 61.4%, 3,356 of 24,576 experts are resident, and 22 to 27 percent of ahead-read bytes are wasted.
- Draft depth. Per the headroom analysis, 2.10 tokens per cycle at 70.4% acceptance is the larger lever, and verify-row marginal cost is well under a cycle cost.
- Prefill ahead waste is higher than decode waste (1,373 GB read versus 1,137 GB used in the live snapshot) and has never been tuned separately.

## Artifacts

- Candidate sources: `build/validation/option21-demand-read.k0xGQ2/candidate/ExpertStore.cpp`, `build/validation/option22-ahead-governor.k0xGQ2/tuned/ExpertStore.cpp`, `build/validation/option23-read-parallelism.k0xGQ2/tuned/ExpertStore.cpp`
- Patch for the overlap change: `build/validation/option21-demand-read.k0xGQ2/demand-read.patch`
- Orchestrators: `orchestrate_ab2.py`, `orchestrate_sweep2.py`, `orchestrate_par.py`, `orchestrate_final.py`, `orchestrate_confirm.py`, `orchestrate_piece.py`
- Stock checksums shared by both test builds: `splash.metallib` `33a269944f1aa653f958b2fd63e50db88c233c01a85ae992ab01aeece3474e77`, `host-step.metallib` `9f94af73a1a7ab440d381268281989cb80698b3921ebec95772e2b889fc54ffb`
