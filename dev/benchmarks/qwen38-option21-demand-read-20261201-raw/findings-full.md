# Options 21-23: demand-read staging, ahead governor, read parallelism

Hardware: Apple M5, 8 GPU cores, 17 GiB unified memory, Qwen3.8 Flash Next GSQ RCO GGUF `Q2_0` served on port 1235 (option 21 launcher profile: 98,289 context, 4,896 MiB expert memory, 2,048-token prefill chunks).

Reference SSD throughput measured directly on the 37.6 GB model blob: 3.98 GB/s single thread at 1.5 MB chunks, 5.42 GB/s at 8 threads, 6.19 GB/s at 8 threads with 256 KB chunks.

## Option 21: demand-read overlap (host-side staging)

Mechanism confirmed at the engine level (`SPLASH_EXPERT_STAGE_PROFILE=1`, cumulative counters per server instance):

| metric | production stock | demand-read candidate |
|---|---:|---:|
| stage calls | ~30k per session | ~28k |
| spins per call | 414 | 2.7 to 15 |
| join wait (cumulative) | 4,928 ms | 73 to 645 ms |
| overlap events | 0% of calls | 44 to 56% of calls |

The candidate removes the host spin/join stalls almost completely. Output parity holds: normalized FAIL sets are identical line-for-line between stock and candidate test builds (129 failures each, all pre-existing harness round-trip assertions).

Throughput effect is real but small. Paired runs inside a single machine session (three prompts plus long-context prompts per arm, retries until the window was clean):

| session | stock | overlap candidate | delta |
|---|---:|---:|---:|
| Round 2 (option 21, 4 arms x 6 probes) | 16.70 s mean wall | 16.44 s mean wall | +1.6%, t = 0.74 (not significant) |
| final paired (3 rounds each) | 15.5 / 15.6 / 15.1 | 16.4 / 15.9 / 15.8 | +0.63 tok/s, sd 0.31 |
| confirm paired (2 rounds each) | 15.2 / 15.6 | 16.1 / 16.1 | +0.68 tok/s |
| piece sweep (2 rounds each) | 16.1 / 15.4 | 17.2 / 16.2 | +0.95 tok/s |

Seven independent paired comparisons were positive; the magnitude is roughly 2 to 5 percent. The gain tracks the elimination of host waits, not any change in bytes read: expert traffic stays at 250 to 380 MB per token with 22 to 25 percent speculative waste in every arm.

## Option 22: ahead governor environment knobs

Knobs (`SPLASH_AHEAD_MASS_*`, `SPLASH_AHEAD_MIN_SHARE*`, `SPLASH_AHEAD_SKIP_FLOOR`, `SPLASH_AHEAD_NOISY_FLOOR`, `SPLASH_AHEAD_BYTE_PRECISION`) were swept. No configuration beat the defaults meaningfully:

| arm | mean tok/s | SSD GB/s | waste % |
|---|---:|---:|---:|
| stock | 14.93 | 3.74 | 23.5 |
| overlap defaults | 15.43 | 3.78 | 23.6 |
| no-ahead (skip floor 1.0) | 14.88 | 3.58 | 27.3 |
| tight (mass max 0.45) | 14.83 | 3.59 | 27.2 |
| byte precision | 14.70 | 3.51 | 25.3 |

Turning read-ahead off lowers throughput, so the speculative ahead read is doing useful work despite its waste. The governor is worth keeping only as an experimental surface, not as a tuning win.

## Option 23: read parallelism (readers and piece size)

Two decode-only knobs were added to the tuned build: `SPLASH_DECODE_AHEAD_READERS` (default 12, capped at 32) and `SPLASH_DECODE_AHEAD_PIECE_KB` (default 512). Sweeps:

| readers | piece KB | mean tok/s | SSD GB/s |
|---|---:|---:|---:|
| 8 | 512 | 15.0 | 3.80 |
| 12 (default) | 512 | 15.6 | 3.78 |
| 16 | 512 | 15.5 | 3.96 |
| 24 | 512 | 14.6 | 3.83 |
| 12 | 256 | 15.8 | 3.98 |
| 12 | 1024 | 16.0 to 16.1 (two paired runs) | 4.16 to 4.28 |
| 24 | 1024 | 15.6 to 16.1 | 4.02 to 4.28 |
| 12 | 2048 | 16.2 to 16.6 | 4.04 to 4.13 |

Reader count has no effect: 8, 12, 16 and 24 readers all land at 3.8 to 4.0 GB/s. Piece size moves throughput by less than the run-to-run noise (+/- 1 tok/s) and never lifts the achieved read rate above the 4.3 GB/s range.

Interpretation: the decode loop is not limited by how many concurrent reads it can issue. It is limited by what it needs to read and by when the routes are known. The GPU sits idle while the host waits for a dependency-resolved set of experts, and widening the issue window does not create more usable work.

## Decision

Nothing is merged into `runtime/model/ExpertStore.cpp`. The engine keeps its existing staging path and the served binary stays at `c606b9b5…`. All Option 21/22/23 code remains isolated under `build/validation/` for reference only.

Rationale: the measured throughput delta sits inside run-to-run noise (+/-1 tok/s between arms of the same build), the reader and piece-size knobs are flat, and the ahead-governor variants do not beat the defaults. The one durable finding is the host-side spin/join reduction, which is worth revisiting when there is a benchmark tight enough to resolve sub-percent differences - not before.


## Where the remaining headroom is

- Decode throughput is nearly flat between 4K and 40K context (16.7 s vs 16.5 s for 256 output tokens in Round 2) even though attention work grows tenfold. Expert reads, not GPU compute, decide the rate.
- 22 to 27 percent of ahead-read bytes are wasted (`ahead_read_bytes` versus `ahead_used_bytes`). Decode hit rate is 61.4 percent; the 4,896 MiB arena holds 3,356 of 24,576 experts (13 percent).
- The strongest next lever is routing prediction rather than scheduling: feed DFlash2 draft lane routes into `planAhead()` so ahead reads target the next cycle's experts instead of guessing from the previous step. Reducing bytes per token is the only lever left once the host stops stalling.
