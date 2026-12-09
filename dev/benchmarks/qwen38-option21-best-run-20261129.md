# Option 21 best-run reproduction, November 29, 2026

Both benchmark revisions are on `option20-best-pp-20261106`. The historical profiler peaks of **646.6 PP** and **22.16 TPS** were recorded at `0994ad0e`. The HTTP and profiler reproductions below used engine build `src-e26a159d1147d955db0319beabb94aff9787d4971727caeb058f9ed63a004433`, built from `7a69a55c` plus local edits. Its last committed runtime change was `69bda626`. [Historical profiler evidence](qwen38-option21-perf-changes-30h-20261127.md) · [Binary checksums and telemetry](qwen38-option21-best-run-20261129-raw/results.json) · [Full revision IDs](qwen38-option21-retest-20261130.md#reproduction)

## Cold HTTP and cached replay

The 15:35 idle HTTP reference used 4,896 MiB expert memory, 3,356 resident slots, a 10.8 GiB Metal cap, a 98,289-token server context, 2,048-token chunks, one request at a time, INT8 KV, BF16 state, Q2_0 Flash-Next with DFlash2 and low reasoning. The current engine reused that configuration on port 1245 and sent the same prompt generator and token counts with its own cache salt and fixed seed. The historical request bodies were unavailable. The timed requests generated 256 tokens. The current runs reported nominal thermals and warning memory pressure.

| Cold HTTP case | 15:35 PP | Reproduction PP | 15:35 decode TPS | Reproduction decode TPS | Reproduction client TTFT |
|---|---:|---:|---:|---:|---:|
| 3,935 tokens | 575.2 | 610.5 | 17.8 | 16.4 | 6.456 s |
| 7,785 tokens | 519.4 | 560.3 | 17.7 | 17.8 | 13.905 s |

The 4K run exceeded the previous 599.9 PP HTTP result at 4,704 MiB. The previous 595.4 PP cold 8K run at 4,704 MiB remains faster. The new cached 8K run had 7,776 reused tokens, 0.382 s client TTFT and 18.0 TPS. No capture cuts, KV spills, failed requests, cancellations, or new system swap-outs occurred in the three tests.

[Historical HTTP reference](qwen38-option21-perf-changes-30h-20261127.md)

## Standalone profiler

Used 4,896 MiB expert memory, 64 MiB PLE cache, INT8 KV, BF16 state, single measured width and 16 measured decode cycles per full run. Per-dispatch attribution was disabled. A 512-token smoke passed before the full runs. The first sequence ran at fair thermals. The second ran the grouped case first after the system returned to nominal.

| Workload | Historical best | Current fair run | Current cooled run |
|---|---:|---:|---:|
| Grouped prefill, 4,096 tokens | 646.6 PP | 578.8 PP | 633.0 PP |
| Single-lane decode, 2,048-token prompt | 22.16 TPS | 21.77 TPS | 21.64 TPS |

Both 2K runs reproduced output digest `8b43f187f695db3d` and read about 339 MiB of experts per cycle, matching the earlier reported 339–343 MiB. Both 4K runs returned digest `6727b622d9854c5b`. Zero new macOS swap-outs occurred. The 646.6 PP and 22.16 TPS isolated peaks remain higher than the reproduced values.

[Historical profiler results](../../docs/option21-performance-architecture-20261128.md#12-confirmed-hardware-ceilings--remaining-opportunities) · [Profiler output](qwen38-option21-best-run-20261129-raw/profiler.txt)

## Earlier live traffic

The 02:43 and 05:04 monitor peaks of 474.3 PP and 20.33 TPS occurred on the same earlier instance and build `src-5b37a1320e4851681625851e640b39c60b45e780a28a2aeb76643de187d2cee1`. The startup log records 4,384 MiB expert memory, 2,968 slots, 131,072 server context, a 10.8 GiB cap, 2,048-token chunks, and medium reasoning. The workload was live traffic with a populated cache. The highest single live decode request found, 25.1 TPS, was a later Pi turn under the 4,896 MiB configuration with 29,824 of 30,665 prompt tokens reused and 890 tokens of output ending in a tool call. Those live rates do not provide a matched HTTP benchmark.

The current binary reached Ready at the full 131,072-token context with 2,968 slots. With medium reasoning the harness prompt rendered as 7,755 tokens. The first run completed but the harness rejected the old 7,785-token expectation. It is archived. After correcting the expected token count and using a fresh salt, cold prefill was 463.1 PP, decode was 16.1 TPS, and client TTFT was 16.753 s. The replay reused 7,744 tokens with 0.484 s client TTFT. Both ran under fair thermals and warning pressure, with no active KV spills or new OS swap-outs.

## Exact 40K HTTP prompt

The 4,896 MiB profile also ran two cold and cached pairs at exactly 40,960 rendered prompt tokens. The HTTP token-count endpoint verified the prompt length before inference. Both pairs used the same synthetic technical prompt and seed, with a fresh cache salt for each cold run and the matching salt for its replay. The server retained 98,289 tokens of configured capacity. Each request generated 256 tokens.

| Trial | Cache mode | Cached tokens | Cold prefill (tok/s) | Decode (tok/s) | Client TTFT (s) | Prefill expert reads (GB) |
|---|---|---:|---:|---:|---:|---:|
| 1 | Cold | 0 | 513.4 | 14.4 | 79.823 | 280.34 |
| 1 | Replay | 40,928 | | 15.7 | 0.783 | 4.95 |
| 2 | Cold | 0 | 349.3 | 15.1 | 117.334 | 281.10 |
| 2 | Replay | 40,928 | | 15.0 | 0.875 | 5.08 |

Both cold requests took ten prefill groups. Each replay processed only 32 new tokens. All four requests completed with zero capture cuts, active KV spills, queue wait, and new system swap-outs. The first cold run moved from nominal to fair thermals and the second ran entirely at fair. Memory pressure was warning in both. The spread in cold prefill occurred with less than 1 GB of difference in measured expert reads.

### Why the second cold run took longer

| Cold prefill metric | Trial 1 | Trial 2 |
|---|---:|---:|
| Own prefill time | 79.79 s | 117.26 s |
| Prefill execution passes (`prefill_units`) | 230 | 468 |
| Summed expert-loading host work | 10.44 s | 10.75 s |
| Summed time from expert host completion to GPU resume | 5.14 s | 10.99 s |

The scheduler sizes layer passes within a group from measured layer time against a 500 ms decode-gap target, even when a prefill runs alone. In the slower trial, the same ten groups ran in roughly twice as many passes. A slower measured pass can lead the scheduler to fit fewer layers in each subsequent pass. That adds execution boundaries where the GPU has to resume work. The summed host timings can overlap GPU work and do not partition elapsed prefill time. [Pass sizing](../../runtime/engine/Scheduler.cpp#L475) · [Recorded scheduler and host timings](qwen38-option21-best-run-20261129-raw/results.json)

The slower run started in fair thermal state. These trials did not record GPU frequency or time individual kernels, so the measurements cannot isolate the initial slowdown or quantify the overhead caused by the extra passes. To isolate the scheduler effect, compare a fixed pass size with adaptive sizing on the same prompt from matched thermal starting conditions, then check decode gaps with a competing request.

## Post-merge retest (2026-12-09)

After merging upstream `incoai/splash` (`90755113`) into `option20-best-pp-20261106`, restoring `PrefillArena` context-tensor aliasing in `RuntimeArenas.hpp`/`.cpp`, and passing `--weights auto` for Option 21 in `startllamacpp.sh` (saving `598.6 MiB` of target weights: `8,422.8 → 7,824.2 MiB`), Option 21 booted cleanly at its full default **`10.8G` / `4,896 MiB` (`3,356` slots) / `98,289`-token** profile (`build_id: src-6a745e6b...`, `0 B` active KV spill):

| Trial (awake, 256 gen tokens) | Prompt Tokens (Cached) | Prefill PP | Decode TPS | TTFT | Draft Acc | Thermal |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `short_decode_256` | 79 (0) | 36.5 tok/s | **20.0 tok/s** | 2,179 ms | 70.9% | nominal |
| `prefill_4k_decode_256` | 5,722 (0) | **494.7 tok/s** | **20.1 tok/s** | 11.63 s | 90.2% | nominal |
| `prefill_16k_decode_256` | 24,419 (0) | **493.8 tok/s** | **36.3 tok/s** | 49.53 s | 97.7% | fair |
| `prefix_hit_16k_decode_256` | 24,474 (24,384) | 40.7 tok/s | **18.3 tok/s** | **2,221 ms** | 74.4% | fair |
| **Overall** | — | **448.5 tok/s** | **21.6 tok/s** | — | **81.0%** (`64.7%` dec hit, `19.1%` PP hit) | — |
