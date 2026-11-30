# Option 21 Pi and Metal measurements, November 30, 2026

## Pi compaction

Pi reproduced the 78,401-token compaction point and the same retained-history
boundary on a copy of a recorded session. The experimental instruction asked
for a concise summary retaining the goal, exact identifiers, decisions,
blockers, and first unfinished task.

| Summary request | Prompt tokens | Output tokens | Reasoning tokens | Elapsed |
|---|---:|---:|---:|---:|
| Recorded | 26,249 | 5,576 | 1,410 | About 481 s |
| Concise | 26,320 | 1,855 | 672 | 162.7 s |

Generated tokens fell by 66.7%. The elapsed times came from separate runs.
A read-only continuation recovered both file names, a prior decision, and the
pending validation. Its first response reached the 320-token limit. With a
640-token limit, it finished in 302 tokens and passed all five checks. The
retry reused 31,520 of 31,536 prompt tokens. The summary instruction was used
only in the copied-session experiment.

## Shell output preview

The [Pi extension](../tools/pi/option21-shell-preview.ts) is opt-in. It keeps
the tail of oversized successful shell results for the Splash-local Option 21
model and records the full output in an owner-only temporary file or reuses
Pi's existing archive. The Pi subprocess test verified that both archive
paths preserve the full output and that short and failed results retain their
normal contents.

| Model-visible result | Disabled | Enabled |
|---|---:|---:|
| Oversized shell output | 4,752 bytes | 3,202 bytes |
| Output already truncated by Pi | 51,329 bytes | 3,179 bytes |

[Installation and activation](../../docs/option-21-pi-truncation.md#optional-shell-output-preview)

## Cold HTTP prefill with normal Metal batching

The Apple M5 used the archived November 29 Qwen3.8 Flash-Next Q2_0 Option 21
binary. Settings were 98,289 maximum context, INT8 KV, BF16 state, 2,048-token
chunks, 4,896 MiB expert memory, 64 MiB PLE, a 10.8 GiB Metal budget, and
automatic verify rows. The timed requests used normal Metal batching with
host-step tracing enabled. Both produced 256 output tokens with zero cache
reuse, capture cuts, KV spills, and request failures.

| Rendered prompt | Prefill groups | Prefill | Prefill tok/s | Client TTFT | Decode tok/s | Thermals and pressure |
|---:|---:|---:|---:|---:|---:|---|
| 3,935 | 1 | 6.59 s | 596.9 | 6.60 s | 16.2 | Nominal, warning |
| 40,960 | 10 | 92.83 s | 441.3 | 92.89 s | 15.3 | Nominal to fair, warning |

| Prefill interval | 3,935 tokens | 40,960 tokens |
|---|---:|---:|
| Work-bearing GPU buffer intervals | 6,452 ms | 92,001 ms |
| GPU keep-awake intervals outside work | 81 ms | 528 ms |
| Gaps between traced GPU buffers | 13 ms | 109 ms |
| Host staging, total | 1,112 ms | 10,869 ms |
| Host staging outside work-bearing buffers | 83 ms (1.26%) | 529 ms (0.57%) |

The GPU rows combine overlapping intervals within each command. Host staging
overlaps GPU work. The percentages use request prefill elapsed time. These
intervals can include stalls and cannot identify individual kernel costs.

The [saved 40K peak](qwen38-option21-best-run-20261129.md#exact-40k-http-prompt)
was 513.4 tok/s on the same binary and request body with a fresh cache salt.
The traced retry was 14.0% below the peak. Both had ten prefill groups and
about 262 GiB of expert reads. The retry used 316 adaptive passes versus 230,
reached fair thermals around 19 s versus 52 s, and recorded 6,800 system
swapouts versus zero. Metal command-buffer timing accounted for about 13 s
of the difference. The runs do not isolate the contributions of thermal
conditions, swapping, extra passes, or tracing.

A full Instruments capture exhausted temporary disk space. The HTTP profiles
were completed separately. A bounded 12-second Instruments probe captured
934 encoder records and zero shader timing samples or intervals. The M5
reported encoder-stage counter sampling and no dispatch-boundary counter
sampling, so per-pipeline time remains unresolved.

[Selected metrics and build checksum](qwen38-option21-pi-and-metal-20261130-results.json)
