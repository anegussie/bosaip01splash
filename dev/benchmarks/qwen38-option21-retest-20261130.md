# Option 21 performance retest, November 30, 2026

On the 16 GiB Apple M5, the same build reached 647.3 tok/s for standalone 4K prefill and 18.3 tok/s for one 40K HTTP decode. Its best cold 40K prefill was within 1.0% of the previous day's peak. The 4K and 8K HTTP prefill and 2K profiler decode peaks remain higher in the November 29 results. [November 29 baseline](qwen38-option21-best-run-20261129.md) · [November 30 measurements and checksums](qwen38-option21-retest-20261130-raw/results.json)

| Workload | Nov 29 best | Nov 30 best |
|---|---:|---:|
| 4,096-token grouped prefill, profiler | 646.6 tok/s | 647.3 tok/s |
| 2,048-token prompt, B1 profiler decode | 22.16 tok/s | 21.68 tok/s |
| 3,935-token cold HTTP prefill | 610.5 tok/s | 565.2 tok/s |
| 7,785-token cold HTTP prefill, 4,704 MiB expert budget | 595.4 tok/s | 560.9 tok/s |
| 40,960-token cold HTTP prefill | 513.4 tok/s | 508.1 tok/s |
| 40,960-token cold HTTP decode | 15.1 tok/s | 18.3 tok/s |

The binaries and main Metal library match the November 29 checksums. The serving profile uses Q2_0 Flash-Next with DFlash2, INT8 KV, BF16 state, a 98,289-token context ceiling, 2,048-token chunks, a 10.8 GiB Metal budget, a 64 MiB PLE cache, and one active request. HTTP trials used low reasoning, 256 generated tokens, and `--verify-rows auto`. The expert budget was 4,896 MiB except for the 8K cold and cached pair, which used 4,704 MiB to match the earlier 8K peak.

## Verification policy

A 512-token smoke passed in both modes. The B1 profiler then ran 16 cycles per case at a 2,048-token prompt in auto, all, all, auto order. All four runs began and ended at nominal thermals with normal system memory pressure. Each policy reproduced its own output digest across both runs.

| Verify policy | Decode (tok/s) | Output tokens per cycle | Expert reads (MiB/cycle) |
|---|---:|---:|---:|
| `auto` | 21.52–21.68 | 2.06 | 342.60–342.95 |
| `all` | 17.36–17.42 | 3.06 | 793.74 |

`all` increased output per cycle and more than doubled expert read volume per cycle. It reduced end-to-end decode throughput by about 20% in this probe.

## Exact 40K HTTP results

Both cold runs replayed the November 29 request body with fresh cache salts. Memory pressure was at warning level in both runs.

| Cold thermal state | Cold prefill (tok/s) | Cold decode (tok/s) | Cold TTFT | Prefill passes | Replay decode (tok/s) | Replay TTFT |
|---|---:|---:|---:|---:|---:|---:|
| Fair throughout | 476.6 | 18.3 | 85.981 s | 242 | 17.3 | 0.781 s |
| Nominal to fair | 508.1 | 15.5 | 80.655 s | 230 | 16.5 | 0.787 s |

Both replays reused 40,928 of 40,960 prompt tokens. The 8K replay reused 7,776 of 7,785 tokens with 0.406 s to first token. All HTTP requests completed with zero capture cuts and active KV spills. macOS recorded system swap-outs during both 40K pairs. The 40K responses passed the benchmark's content checks, with different generated text across trials. The 18.3 tok/s result is an observed peak on the same build.

The 8K cold retest used the same build, 38 prefill passes, and 56.743 GB of expert reads as the 595.4 tok/s reference. The two 40K retests used ten groups and 230–242 passes. The November 29 fair trial took 468 passes with nearly the same expert-read volume. Comparing bounded and adaptive pass sizes at matched thermal starting conditions would help quantify the cost of those boundaries. [40K baseline timing breakdown](qwen38-option21-best-run-20261129.md#why-the-second-cold-run-took-longer)

## Reproduction

The source branch is `option20-best-pp-20261106`. Its last runtime commit for this profile is `69bda626`. The measured working-tree build was based on `7a69a55c` plus local edits. The exact binary identity and shader hashes are in the raw results. On the benchmark host, the binaries are archived under `build/validation/option21-beat-best-20261130.0E8doV/nov29-binaries/`.
