# Option 21 headroom analysis: where the time actually goes (2026-11-30)

Snapshot basis: the live option 21 server (pid 71831, Qwen3.8-Flash-Next Q2_0 + DFlash2,
98,289 token ceiling, `--max-memory 11,596,411,699`, `--expert-memory 5,133,828,096`,
`--ple-memory 67,108,864`, `--prefill-chunk-tokens 2048`, one lane) after 222 real
requests: 719,490 prefill rows and 102,791 decode cycles. Cross-checked against
`dev/benchmarks/qwen38-option21-best-run-20261129-raw/`.

## 1. Decode is compute bound, not SSD bound

| measure | value |
|---|---|
| decode wall / GPU | 15,553 s / 15,516 s, a 0.24% gap |
| prefill wall / GPU | 2,483 s / 2,480 s, a 0.13% gap |
| expert bytes read per decode cycle | 542 MB (47 TB+ over the session) |
| sustained SSD -> DRAM rate implied | ~3.6 GB/s, about half of the measured 6-7 GB/s scatter ceiling |

The profiler run makes the same point from the other side: a B1 cycle costs 93.7 ms fused
with streaming versus 76.7 ms pure-GPU with loading switched off. The 17 ms difference is
GPU work spent moving 199 non-resident experts into place, not waiting on the drive. So
read-ahead scheduling is basically solved; extra residency buys kernel time that scales
with the number of non-resident routed experts, roughly 0.14 ms each.

Consequence: chasing reader counts, piece sizes or ordering will not move Option 21. Those
knobs sit at their measured ceiling already. The December 1 sweep confirmed it: 8 to 24 ahead readers and 256 KiB to 2 MiB decode pieces all landed between 3.8 and 4.3 GB/s achieved rate, and the throughput spread between two runs of the same build was larger than any knob's effect.

## 2. Tokens per cycle is the lever still open

Live aggregate: 184,153 output tokens in 102,791 cycles = **2.10 tokens per cycle**, with
136,545 drafted proposals (1.55 per cycle) and a 70.4% draft acceptance rate. Cycle time
runs 114-151 ms at these context lengths, so a token costs 50-72 ms of wall time.

The MoE verify kernels batch rows: gate_up ran 393 calls for a 16-row tree, so the marginal
cost of an extra verified row is well under the cost of a fresh cycle. If trees could carry
three accepted tokens instead of two at the current cycle time, decode TPS would rise by
roughly 40%. `VerifyBudget` refits every 64 cycles from a prior of slope 0.7 with position
intercepts `{0, -0.35, -0.8, -0.75, -0.75, -0.85, -0.45}`, and it caps a lane at
`SPLASH_TARGET_VERIFY_ROWS - 1 = 15` rows. The fit is Bayesian with a fairly tight prior
(`kSlopePrecision = 50`, `kInterceptPrecision = 4`), which keeps it close to the offline
prior early in a session and may hold draft depth down longer than the online data warrants.

What to measure before changing anything: an ABBA arm that runs the same probes with
`--verify-rows all` against `auto`, recording tokens per cycle and ms per cycle rather than
tokens per second alone. Also log chosen tree depth per cycle; without that number the
trade-off is invisible.

## 3. Memory slack is small but real

```
metal allocated   10.50 GiB     peak 10.98 GiB
hard cap          11.60 GiB     backend recommended working set 12.71 GiB
expert store      4.90 GiB, cap == floor, shrinks 0, regrows 0
resident experts  3,356 of 24,576 (13.7%), decode hit rate 63.3%
```

There is about 0.6 GiB unused inside the current cap and 1.1 GiB between the cap and the
backend's own recommendation. Raising residency by 1 GiB adds ~2,300 experts, about 10% more
coverage of what gets routed: order 1.5-2 ms per cycle, 1-2% of decode. Worth an arm, not a
headline, and it has to be watched for Jets events since the machine is 16 GiB total.

Cheaper residency comes from trimming what competes for it, not from raising the cap: the
context-ceiling arms (`context64k`) and `chunk1024` both buy expert places from scratch and
spill floors, and those arms already exist in `dev/benchmarks/option21_arms.py`.

## 4. Read-ahead precision leaks 31% of its bytes, and the leak costs places

Decode ahead reads 21.37 TB, of which only 14.67 TB were ever routed: 6.7 TB of bandwidth used
for experts that were never needed. Per block, precision is tracked as an EWMA (`aheadUsed /
aheadTotal`, optimistic 4/5 prior, probes once every 16 cycles below 0.35), and the mass
share kept is `clamp(0.35 + 0.52 * precision, 0.45, 0.74)`.

The cost is not just bandwidth. Every ahead read takes a slot and enters the ARC recency
lists, so a wrong prefetch evicts something that would have been hot. Tightening the clamp
top (0.74 -> 0.55 at precision below 0.8) is a one-line experiment measurable with the
existing counters: watch `hit_rate`, `ahead_used_bytes / ahead_read_bytes`, and cycle time
together. If hit rate falls while cycle time does not improve, revert.

## 5. Real traffic is prefill-dominated and far from the benchmark ceiling

Aggregate 291 prefill tokens/s across 222 requests against the documented 625-647 tok/s
ceiling. TTFT is p50 5.9 s, p95 57 s. Short-context incremental prefill costs about 1.7 ms
per token; at these prefix lengths it costs closer to 3.1 ms. That is an attention and state
cost, not a streaming cost: the wall/GPU gap during prefill is 0.13%.

The missing measurement is a kernel mix at long context. The profiler profiles 512, 2,048 and
4,096 token prompts only, so everything known about prefill kernel shares describes short
prompts. A 32k-64k profile arm should come before any prefill kernel work is prioritised.

## 6. Host-side staging and handoffs are the second largest line item

Per decode cycle the host does 48 expert block steps averaging 1.38 ms each (p95 8.2 ms, max
154 ms): 68 ms of CPU work per cycle, about 44% of the cycle duration, overlapping the GPU
well today but eating a core and DRAM bandwidth. Handoff accounting: `resume` totals 655 s
over 4.9M steps and `pickup` 138 s, roughly 5% of decode wall time in release/resume
round-trips across the 48 per-cycle dispatches. Fewer, larger staging rounds would cut both;
the earlier `kCycleRows = 64` attempt failed because it doubled the places needed, so any
retry has to reduce handoffs without widening staging.

## Ranked next steps

1. Draft-depth study (section 2). Largest potential gain, cheapest to measure. Needs a
   per-cycle tree-depth counter first.
2. Long-context prefill profile (section 5). Without it, prefill work is guesswork.
3. Ahead-read tightening (section 4). Closed on December 1: demand-read overlap, ahead-governor retuning and wider read parallelism were all measured against the live server without beating the defaults. Overlap removed almost all host spinning but changed throughput by only 2-5%, inside the noise between identical builds, and reader count or piece size left the achieved SSD rate at 3.8-4.3 GB/s. [December 1 results](qwen38-option21-demand-read-20261201.md).
4. Residency arms within the existing cap (section 3), plus one arm testing `--max-memory`
   near the 12.71 GiB recommendation, monitored for memory pressure and Jets events.
5. Handoff reduction (section 6) after 1-4 land, since it changes the same pipeline the other
   experiments measure.
