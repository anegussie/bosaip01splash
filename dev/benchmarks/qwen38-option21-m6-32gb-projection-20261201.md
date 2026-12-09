# Option 21 M6 Mac mini 32 GB Projection (2026-12-01)

## Scope

Estimate Option 21 on an Apple M6 Mac mini with 32 GB unified memory, using the current live Option 21 server on an M5 MacBook Air as the baseline. The M6 result is a projection, not a measurement on that machine. It assumes the same Q2_0 target, BF16 DFlash2 draft, 98,289-token context, 2,048-token prefill chunks, one request at a time, and a memory profile tuned to use the 32 GB machine.

## Live measured baseline

Captured from `GET /status` on 2026-12-01 18:34 local time. The server was serving one request at a 30,465-token prompt, with 200 output tokens generated when sampled. These are server-wide accumulated metrics, not measurements for that individual request.

| Metric | Current M5 Air | Evidence |
| --- | ---: | --- |
| Host | M5 MacBook Air, 16 GB, 8-core GPU | `system_profiler` |
| Model | `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:Q2_0` + BF16 DFlash2 | `/status`, process arguments |
| Context / prefill chunk | 98,289 tokens / 2,048 tokens | `/status` |
| Prefill | 281.6 tokens/s | Server-wide accumulated metric |
| Decode | 16.56 tokens/s | Server-wide accumulated metric |
| Expert cache | 3,356 slots, 5.13 GB cap, 60.1% decode hit rate | `/status` |
| Host conditions | Warning memory pressure, fair thermals | `/status` |

The captured status is saved at [live-status-anchor.json](qwen38-option21-m6-32gb-projection-20261201-raw/live-status-anchor.json). The running binary was `build/splash` at commit `c04bf718` (SHA-256 `c606b9b5171b79a9ed1915e3dd99e5fb023b684d7048dacba5f3f28e04ed7ea7`). Its figures describe this loaded, memory-pressured run and should not be treated as an idle benchmark.

## M6 projection

Apple lists the 32 GB M6 Mac mini with a 12-core GPU and 170 GB/s memory bandwidth. The current M5 Air has an 8-core GPU and 153 GB/s bandwidth. These hardware differences should improve compute-bound prefill, while the additional unified memory can hold a larger routed-expert cache and reduce SSD misses during decode. [Apple Mac mini specifications](https://www.apple.com/mac-mini/specs/) · [Apple MacBook Air specifications](https://www.apple.com/macbook-air/specs/)

| Metric | Current live M5 | Estimated M6 mini, 32 GB | Change vs current |
| --- | ---: | ---: | ---: |
| Prefill | 281.6 tok/s | **450–550 tok/s** | **+60% to +95%** |
| Decode | 16.56 tok/s | **35–45 tok/s** | **+111% to +172%** |

These ranges are low-confidence estimates, and the comparison is not a controlled same-prompt A/B: the current M5 figures are server-wide aggregates across mixed requests, while the prior scaling study used controlled cold prompts. The earlier [RAM scaling study](qwen38-option21-ram-scaling-estimates-20261127.md) projected 420–470 tok/s prefill and 33–41 tok/s decode for 32 GB while holding the 8-core M5 GPU and SSD fixed. The M6-specific range applies a cautious uplift for its 12-core GPU and higher bandwidth, while retaining uncertainty about long-context Q2_0 expert-read behavior. Its modeled 32 GB expert cache was about 12,200–12,600 slots with an estimated 84–92% decode hit rate; neither that cache size nor hit rate has been measured on an M6 mini.

## Memory-profile caveat

The current launcher does not automatically spend all 32 GB on Option 21. Its shared default Metal cap is 10G (10.8G only for the detected 16 GB profile), and the Q2 expert-memory default is 4,896M. Leaving those settings in place will limit the larger cache that drives the decode estimate. The projection assumes a larger, valid Metal budget and expert-memory allocation, with enough host headroom for macOS and prefill workspace. Validate startup admission, actual resident expert slots, host pressure, and cold/cached long-context performance on the target machine before treating the estimate as achieved.

## Conclusion

For planning, use **about 500 tok/s prefill and 40 tok/s decode** as central estimates for a properly tuned M6 32 GB system. The live run was slower under memory pressure, and no direct M6 Option 21 benchmark has verified this projection.
