# Option 28 checkpoint and tool planning review

December 12, 2026, M5 MacBook Air, 16 GiB. The live server kept serving
the user's session throughout this work. No model requests were injected.
The changes to Pi take effect after an idle reload or a fresh start.

## Adaptive planning and compaction update

The first 560 completed requests comprised 545 ordinary requests and
15 summary calls covering 11 checkpoints. Summary calls and the first
request after each checkpoint consumed 627,130 of 793,216 uncached
input tokens (79.1%). The median estimated time to resume was 121.6 s
for seven ordinary checkpoints and 192.6 s for four split checkpoints.
These are baseline measurements using the timing method below.

The installed Pi SDK replayed 33 saved checkpoints against a scripted
provider. Both arms kept 20,000 recent tokens and the 40,960-token reserve.

| Measure | Previous extensions | Updated extensions |
| --- | ---: | ---: |
| Summary requests | 46 | 34 |
| Split checkpoints combined | 0 of 13 | 12 of 13 |
| Original first-kept entry preserved | 33 of 33 | 33 of 33 |
| Modified file lists preserved | 33 of 33 | 33 of 33 |

For a combined request, the hook allows one token per UTF-8 byte of
serialized conversation, previous summary and user instructions, plus
8,192 tokens of overhead and 4,096 output tokens. The largest input
used the separate path. A missing turn section triggered one revised
attempt in fault injection. Repeated failure preserved the history.

A separate loopback test through the Pi HTTP client checked 11 requests,
including the 1,024 to 512 transition and restoration to 2,048 after a
failed tool. A synthetic split conversation retained six tool pairs.
The client replayed one earlier reasoning block with pruning enabled
and six with it disabled. Both sessions kept all 14 original reasoning
records. The next prompt extended the same message prefix and retained
the tool definitions. These tests do not establish model recall, cache
hits or a wall-time improvement.

Both launcher copies passed six Option 28 tests each. Both extensions
passed strict type checking and 20 tests. The live watcher renewed
the two macOS assertions for server PID 52955 without restarting it.
It releases on battery or after about two idle minutes. See the
[usage and opt-outs](../../docs/qwen4-option28.md#pi-on-this-mac).
The previous launcher and Pi files are in
`build/validation/option28-20261212/adaptive/before/`.

## Earlier trials before adaptive planning

| Change | Decision | Evidence |
| --- | --- | --- |
| Sleep protection | Enabled for two hours on AC starts of Option 28 | Verified both assertions on the running server and timeout with a short probe. Battery starts and opt-out passed launcher tests. |
| Simple extraction and formatting | Keep the existing `[routine]` opt-in | The first text request had thinking off. Ordinary turns kept low effort. |
| Routine tool planning | Added the Pi-only `[bounded]` opt-in | Pi sent 512 reasoning tokens as the budget for the initial and successful follow-up requests. A failed read restored 2,048. The output limit stayed at 8,192. |
| Checkpoint prompt | Installed a shorter target for Option 28 | Under 800 words, or 400 per split part. One retry asks for 500 or 250 words respectively. The hard limit remains 4,096 tokens per call. |
| Recent history | Retain 20,000 tokens | The 16,000-token trial transferred one user message to the summary input. Total resume latency and model recall remain unmeasured for both new candidates. |
| Expert cache | Keep the current serving build | Added opt-in counters only in the experimental checkout. No new eviction, prefetch or verification policy is active. |

## Baseline before the Pi changes

The first 428 requests on the December 12 server comprised 417 ordinary
low-thinking calls and 11 summary calls. Input, output and cache counts
matched the Pi records for all 417 calls. These generated 223,191 tokens,
including 121,136 reasoning tokens (54.3%). Of those calls, 74 used more
than 512 reasoning tokens. This does not establish which would have been
safe to shorten. Coding and debugging keep the existing low setting.

All eight checkpoints came from the hook. Three had two calls. All
11 calls had thinking off and the largest generated 3,407 tokens. Each
checkpoint was followed by a low-effort request. The original summary
text had a median of 1,159 whitespace-separated words, including Pi's
appended sections.

Across the eight events, summary processing took approximately 866.4 s
and the next request's time to first token added 340.6 s. The median
combined time was 152.0 s. These estimates use each summary's server
TTFT plus output tokens divided by reported TPS, then the next TTFT.
They exclude sleep and client overhead. They do not measure time to
the first useful answer. Use 110 s as an investigation target only.

## Independent replay

The installed Pi SDK reconstructed the parent chain and projected
messages at each saved checkpoint. The control reproduced all 30 recorded
first-kept entries. Provider responses were simulated. This verifies
message selection, request settings and assembly, without measuring
generation quality or speed.

| Arm | Recent window | Prompt target per call | Checkpoints | Splits | Requests |
| --- | ---: | --- | ---: | ---: | ---: |
| Previous hook | 20,000 | 1,200 words | 30 | 12 | 42 |
| Shorter prompt only | 20,000 | 800 words, 400 if split | 30 | 12 | 42 |
| Window only | 16,000 | 1,200 words | 30 | 12 | 42 |

At 16K, 290 messages moved from the verbatim tail into the summary input.
All 290 were accounted for, including one user message. The median shift
was 3,797 SDK-estimated tokens per checkpoint, ranging from 0 to 6,089.
On the eight December 12 checkpoints alone the median shift was 4,041.
That moves work between requests. The actual cost depends on prefix
reuse, summary length and the frequency of later compactions.

A separate loopback HTTP test used the real Pi client and a scripted
streaming provider. Six requests covered a successful read and continuation,
an ordinary prompt, a routine prompt and a failed read with recovery. A
budget of 2,048 is indistinguishable from Pi's default at the provider
hook. Only explicitly marked tasks may replace it.

## Native investigation

The serving checkout stayed at `2ce75847`, build `src-33fe77001297` (prefix).
At 13:05 Toronto time the server had 476 completed requests and one in
flight, fair thermals and warning memory pressure. With Qwen4 GSQ IQ2_S,
vision, INT8 KV, 3,930 MiB experts, 160 MiB PLE, a 10.5 GiB cap and
8 GiB persistent cache, its cumulative metrics were 524.48 input tokens/s,
38.24 decode tokens/s, 75.80% decode expert hits and 71.48% draft
acceptance. This is an operating snapshot before Pi reload.

The existing slot recycler uses adaptive replacement and protects reused
experts from prefill scans. Automatic draft verification already fits
acceptance using up to 4,096 recent labels. Recomputing request deltas from
the [previous trial](qwen4-option28-performance-20261211.md#expert-reads-and-text-only-mode)
shows why acceptance alone is insufficient.

| Workload | Prefetch | Decode tokens | Aggregate TPS | Acceptance | Expert hits | Host work ms/token | Waits/token |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lists | Observe | 1,440 | 90.11 | 98.8% | 84.0% | 3.93 | 3.65 |
| Lists | Adaptive | 1,440 | 93.76 | 99.0% | 84.2% | 3.87 | 3.78 |
| Python | Observe | 236 | 47.24 | 60.5% | 62.3% | 10.84 | 12.72 |
| Python | Adaptive | 236 | 44.39 | 62.2% | 61.7% | 12.34 | 12.88 |

Host work includes staging and other work. The old wait counter records
events without durations. The server's SSD gap category can also include
spilled KV. None isolates time the GPU was idle.

In `~/splash/qwen4-option28-perf` based on `ba1f5f72`, the experimental
`SPLASH_EXPERT_PREFETCH=observe` mode now exposes cumulative counters at
`streamed_experts.decode_prediction.blocks` in streamed block order.
Subtract snapshots around each request. Use `read / routed` for miss
fraction when routes are nonzero. `demand_wait_ms` measures host waits on
routed in-flight predictions. `demand_read_ms` measures synchronous reads
of remaining pieces. Both exclude system sleep. These intervals can
overlap GPU work. A Metal trace is still needed to attribute GPU stalls.

## Earlier validation and rollback

- Both launchers passed syntax, listing and five Option 28 tests each.
  Both Pi extensions passed strict type checking and 16 tests. The serving
  source passed 39 reasoning and budget tests with the development Python
  environment. The isolated native status and expert-store tests built,
  and the runtime status test passed.
- Defer Metal tests and live inference comparisons while the existing
  session is active. Run the expert-store test with prefetch off and in
  observe mode before profiling. The [plan](../../docs/qwen4-option28-performance-plan.md#remaining-validation)
  lists the remaining recall and performance checks.
- To skip sleep protection set `SPLASH_QWEN4_GSQ_KEEP_AWAKE=0` before
  launch. Local copies from before the earlier changes are in
  `build/validation/option28-20261212/before/`. Restore the
  relevant Pi extension to `~/.pi/agent/extensions/` and reload when idle
  to revert its behavior. No server restart is needed for Pi changes.
