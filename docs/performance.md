# Performance

[Back to Splash](../README.md#performance)

## Option 28 Qwen4 on a 16 GiB M5

The December 11-12, 2026 tests used Qwen4-35B-A3B GSQ-RCO IQ2_S with the
incoai DFlash2 draft, INT8 KV and one request at a time on build
`src-33fe77001297`. **Keep vision enabled for general use.** The default
10.5 GiB Metal cap fits 3,930 MiB of experts, a 160 MiB n-gram row cache
and 73,713 resident KV tokens. The persistent cache has an 8 GiB disk quota.

| Workload | Control | Alternative | Decision |
| --- | ---: | ---: | --- |
| Three Python tasks, median decode tokens/s, text-only | 50.82 at 3,930M | 60.21 at 4,646M | Use the larger expert pool when images are unnecessary |
| Ten extensions at 73K and 76K, median time to first token | 4.222 s at 160M | 4.428 s at 144M | Keep the 160M n-gram cache |
| Five restarts, 40 probes per quota, median time to first token | 480.5 ms at 8G | 469 ms at 12G | Keep 8G unless restoring more branches matters |

The text-only comparison isolates the expert allocation. Both runs had
vision disabled. The 144M cache raised the resident limit to 81,905 tokens,
but repeated branches read 7.3% more spill data. The 12G disk cache restored
more than 5,300 tokens on 40 of 40 probes, compared with 31 of 40 at 8G.

On this Mac, the Pi `[routine]` prefix reduced median completion time on
five paired JSON extractions from 1.545 s to 0.561 s and five paired
formatting edits from 1.520 s to 0.260 s. All 20 replies matched the
expected answers. Normal coding keeps low thinking. The compaction hook
limits retries. With the usual 20,000-token retention setting, one paired
test took 46.13 s without the hook and 47.00 s with it.

[Option 28 setup](qwen4-option28.md) ·
[Plan and decisions](qwen4-option28-performance-plan.md) ·
[Detailed measurements](../dev/benchmarks/qwen4-option28-performance-20261211.md) ·
[785 requests (CSV)](../dev/benchmarks/qwen4-option28-performance-20261211.csv)

## Option 27 Qwen4 on a 16 GiB Mac

The December 4, 2026 comparison used Qwen4-35B-A3B UD-IQ3_XXS, its matching
DFlash2 draft, a 9 GiB Metal cap, a 3 GiB persistent SSD cache quota, INT8 KV,
BF16 activations, and one request at a time. All profiles kept the n-gram row
cache at 198.5 MiB (`208,142,336` bytes). Following memory reclamation (~469 MiB
freed across Qwen4 scratch phases, Q8_0 DFlash2 selector codebooks, and
GDN/attention/context arena aliasing), `ExpertStore`/`SlotRecycler` streaming
optimizations, and vectorized Qwen4Exp GPU kernels, the default expert budget
increased from `2368M` (1,387 slots) to `2880M` (1,752 slots) while preserving
**139,249 resident KV tokens**:

| Coding workload | Prefill tok/s, prior (`2368M`) → optimized (`2880M`) | Decode tok/s, prior (`2368M`) → optimized (`2880M`) | Expert MB/output token, prior → optimized |
| --- | ---: | ---: | ---: |
| 29,956 tokens, cold | 674.2 → **867.1** (+28.6%) | 31.4 → **36.8** (+17.2%) | 174.3 → **142.2** (-18.4%) |
| 59,921 tokens, follow-up | 471.2 → **493.4** (+4.7%) | 29.8 → **30.3** (+1.7%) | 174.2 → **155.8** (-10.6%) |

The follow-up reused 29,920 tokens on both profiles, and its prefill rate
covers the newly processed 30,001-token suffix. Earlier baseline (`1,302`
slots, auto-sized PLE) was `523.7` / `473.1` PP and `28.6` / `29.8` TPS.
Each row is one matched comparison with thinking off. Expert read counts
include read-ahead and repeated reads.

[Option 27 setup](qwen4-option27.md) ·
[Dec 4 optimization report](../dev/benchmarks/qwen4-option27-perf-20261204.md) ·
[Fixed-PLE trace notes](../dev/benchmarks/qwen4-option27-fixed-ple-20261204.md)

A second December 4 pass addressed three bottlenecks observed across a 2-hour,
93-request live coding session (`88.1%` decode wall time, `53.3%` of decode
spent in streamed-expert host steps at a `65.3%` hit rate, `88/93` turns
stopping prefix reuse at `kv_without_state` for `58,272` re-prefilled tokens,
and `44.9%` n-gram row-cache utilization with `0` evictions). Enabling Qwen4
decode state folding (`foldsState() == true`), allowing rolling reply
checkpoints under `warning` memory pressure, and shifting `92` MiB from PLE +
unused KV headroom into `--expert-memory` (`2880M` → `3456M`, `2,165` slots)
improved a 4-turn coding conversation benchmark (`reasoning_effort=none`,
`max_tokens=384`) as follows:

| Profile (`9G` cap, `3G` SSD quota) | `ckpt_pub` / `kv_without_state` | `dedup_kv` | Turn 2–4 TTFT (s) | Prefill tok/s | Decode tok/s | Decode expert hit rate | Host `work` / `resume` ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `2880M / 198.5M` (reply folding blocked) | `0` / `3` | `1,024` | 2.47 / 3.41 / 3.31 | 466.3 | 21.70 | 66.62% | 29,575 / 5,191 |
| `2880M / 198.5M` (reply folding active) | **47** / **0** | **0** | 2.18 / 2.96 / 2.64 | 497.4 | 20.69 | 68.23% | 29,689 / 5,620 |
| **`3456M / 106.5M` (2,165 slots + reply folding)** | **47** / **0** | **0** | **1.98 / 2.04 / 2.00** | **628.6** (+34.8%) | **29.74** (+37.1%) | **72.92%** | **23,757** (-20%) / **2,979** (-47%) |

A 56-request post-deploy live coding session on `3456M / 106.5M` confirmed **25.6 tok/s** decode (**71.6%** decode expert hit rate), **97.4%** prompt cache reuse, and only **2 / 56** `kv_without_state` stops. Lifetime prefill averaged **415.1 tok/s** (`~220–266 tok/s` across 5-minute intervals on short cached suffixes due to the `~1.9–2.4 s` / `8–11 GiB` per-chunk SSD expert streaming floor, and **606.5–608.9 tok/s** on ~27K-token prefills under `warning` memory pressure and `fair` thermal throttling). Following a fix in `Engine::checkpointReclaimable` / `Engine::reserveCaptures` (`qwen4-option27` commit `2c5a05b3`) so `HostPressure` on mid-command disposable checkpoints no longer bisects 8,192-token prefill groups (and raising the SSD quota to `8G`), isolated validation under `warning` pressure and `nominal` thermals measured **1,026.1 tok/s** PP on `15,918` tokens (`80` loads / `0` `capture_cuts`), and the full 5-workload benchmark (`311,234` context) reached **997.5 tok/s** PP / **29.5 tok/s** decode on **30K cold** (`29,825` tok, `30.11 s` TTFT, `160` loads, `0` `capture_cuts`), **861.7 tok/s** PP / **30.6 tok/s** decode on **60K follow-up** (`29,818` new after `29,792` cached, `34.72 s` TTFT, `74.6%` draft acceptance, `1` `capture_cut`), and **0.76 s** TTFT / **27.5 tok/s** decode on a **60K warm turn** (`60,096 / 60,144` reused, `0` `kv_without_state`).

## Option 20 Mac performance

Updated November 5, 2026 from saved option-20 measurements and planning
scenarios. PP is cold prefill around 30K prompt tokens; TPS is short-code
generation. All rates are tokens per second. Only the **16 GB Air IQ3_XXS**
row is measured. Other rows are conditional estimates, including every Q2_0
value. The 64 GB mini assumes a 16-core GPU and the Studio a 40-core GPU.

| Mac | IQ3_XXS PP | IQ3_XXS TPS | Q2_0 PP | Q2_0 TPS |
| --- | ---: | ---: | ---: | ---: |
| M5 Air 16 GB, 8-core GPU | **241** | **8.81-8.92** | 260-330 | 10-13 |
| M5 Air 32 GB | 250-360 | 11-16 | 320-500 | 14-22 |
| M6 mini 32 GB | 250-360 | 11-16 | 320-500 | 14-22 |
| M5 Pro mini 48 GB, 16-core GPU | 290-530 | 15-25 | 410-770 | 22-40 |
| M5 Pro mini 64 GB, 16-core GPU | 600-900 | 35-60 | 850-1,150 | 65-90 |
| M5 Max Studio 128 GB, 40-core GPU | 1,200-1,800 | 70-110 | 1,600-2,300 | 100-150 |

The measured artifact is
`ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF:IQ3_XXS`, with matching
DFlash2, INT8 KV, BF16 recurrent state and one active request. The entire
26.82 GiB n-gram table remains SSD-backed with an approximately 64 MiB RAM
row cache. The alternative estimates use the same repository's `Q2_0`;
option 20 still selects IQ3_XXS.

The 241 PP figure is the mean of two 28,589-token cold requests at a 10G cap
with 2,048-token chunks (234.57-247.43 tok/s). The TPS figures are means of
two separate short-code baseline blocks. Cold prefill uses repeated
repository-note filler, while generation uses separate short coding probes.
The current 16 GiB preset defaults to 10.8G, 2,048-token chunks and 131,072
served context. Its later 10.8G validation checked 4K processing and a
near-131K persisted replay, rather than repeating the cold 28.6K benchmark.

The estimates transfer the matched 28.6K prefill ratio of 1.4164 fully to
16 GB Q2/32 GB scenarios, partially to 48 GB, and leave resident scenarios
unchanged. These transfer fractions are planning assumptions. No generation
uplift is applied. Larger-Mac scenarios require explicit larger memory caps,
2,048-token chunks and one active request; their unmodified option-20 defaults
remain 10G, 1,024 chunks and two admitted requests. Requested caps may be
clamped, and expert residency must be checked on the actual device.

The 64 GB and Studio fast ranges assume near/full expert residency. For the
64 GB IQ3 mini, the cautious planning point remains approximately 500 PP and
30 TPS until residency is confirmed. None of these ranges establishes
filled-131K codebase performance, sustained generation or concurrency.

See the [option-20 guide](../dev/benchmarks/qwen38-option20.md),
[calculation and memory assumptions](../dev/benchmarks/qwen38-option20-mac-rebase-20261105.md),
[raw I/O-tuning measurements](../dev/benchmarks/qwen38-option20-io-tuning-20261105.json),
and [complete estimate history](../dev/benchmarks/qwen38-option20-mac-estimates-20261105.md).
This is separate from the release benchmark comparisons below.

## Splash 1.0 launch benchmarks

Measured for the Splash 1.0 release (September 2026) on an M5 Pro (16-core
GPU, 48 GB), serving the Qwen3.8-27B and Qwen3.6-35B-A3B Splash packages:
selected SPEED-Bench coding prompts over HTTP, a 1,024-token output limit,
reasoning on (medium for the 27B). The ratio in each cell is against the
next-fastest engine we measured. At the time, the MLX 4-bit models prepared to
the packages' target weights, byte for byte but for the 27B's 48 per-layer GDN
decay vectors, each within a float ULP, and decoded within 0.5% of them on this
M5 Pro ([upstream loading](../dev/benchmarks/upstream-loading.md)). MLX targets
now load into the weight layout of GGUF targets and run on the same kernels,
which [GGUF against llama.cpp](#gguf-against-llamacpp) measures.

| Metric | Qwen3.6-35B-A3B | Qwen3.8-27B |
| --- | ---: | ---: |
| Decode · short prompt | 210 tok/s (1.7×) | 74 tok/s (2.0×) |
| Prefill · 32K prompt | 2,011 tok/s (1.3×) | 363 tok/s (1.2×) |
| Cached time to first token · 32K replay | 123 ms (6.6×) | 282 ms (7.3×) |
| Aggregate decode · 4 concurrent short prompts | 357 tok/s (2.0×) | 170 tok/s (3.9×) |

Splash 1.0 led on every measure at every prompt length we tested, and the lead
grew with load: 3.8× at four concurrent 32K requests on the 35B. The
[launch post](https://inco.ai/blog/splash/) has the method and the full
comparison against oMLX, Lily, uzu, and Ollama.

For repeatable measurements on your Mac, see [local benchmarks](validate.md#local-benchmarks).

## GGUF against llama.cpp

We compared Splash with llama.cpp (e6ab7c1, Metal) on the same Unsloth
UD-Q4_K_M files. For accuracy, both read the same text, 16,384 positions of
prose, code and chat, and at each position we compared the tokens they rank
first:

| Same token ranked first | Qwen3.8-27B | Qwen3.6-35B-A3B |
| --- | ---: | ---: |
| Splash and llama.cpp | 99.30–99.45% | 97.83–98.14% |
| llama.cpp on the CPU and on Metal | 97.8% | 96.5–96.9% |
| llama.cpp one token at a time and batched | 99.65–99.75% | 97.95% |

The positions where they differ are near-ties: there, llama.cpp's two best
tokens are a median 0.03–0.10 nats apart, against 2.6–2.7 nats over all
positions. Splash's perplexity is 0.1–0.4% (27B) and 0.1–0.9% (35B) above
llama.cpp's; llama.cpp's CPU backend is 1.7–1.8% above its Metal on the 27B.
Splash's figures cover an M5 Pro and an M3 Max with `--kv-format bf16` and
`--disable-ane`; the INT8 cache with bf16 queries (`--activations bf16`)
gives 99.23–99.25% and 97.92–97.94% on the M5 Pro.

Speed uses the selected SPEED-Bench coding prompts described above, with
greedy sampling. llama-server runs with its default settings, which do not
speculate, and for the 27B also
with the MTP draft Unsloth ships:

| Decode tok/s | M5 Pro, 20-core GPU | M3 Max, 40-core GPU |
| --- | ---: | ---: |
| Qwen3.6-35B-A3B · Splash | 175 | 209 |
| Qwen3.6-35B-A3B · llama.cpp | 69 | 66 |
| Qwen3.8-27B · Splash | 74 | 92 |
| Qwen3.8-27B · llama.cpp | 16 | 17 |
| Qwen3.8-27B · llama.cpp with MTP | 27 | 20 |

Splash decodes 2.5–3.2× as fast as llama.cpp on the 35B and 4.5–5.3× on
the 27B (2.7–4.6× against its MTP); the ratios are of the unrounded rates.
Prefilling a 2,048-token chunk, it runs at 559 tok/s against 374 on the 27B
and 3,662 against 1,968 on the 35B on the M5 Pro, and at 245 against 193 and
1,814 against 1,575 on the M3 Max.

## Smaller GGUFs on 24 GB Macs

Measured on a 24 GB M6 (12-core GPU), with each model's DFlash2 draft:

| Unsloth GGUF | Code decode | Advertised context limit |
| --- | ---: | ---: |
| `Qwen3.8-27B-GGUF:UD-IQ3_XXS` | 43.5 tok/s | 53,241 tokens (81,913 with `--language-only`) |
| `Qwen3.6-35B-A3B-GGUF:UD-Q2_K_XL` | 145 tok/s | 256K tokens |
| `Inkling-2-Mini-GGUF:UD-IQ3_XXS` | 68–79 tok/s | 160,785 tokens (197,649 with `--language-only`) |

Inkling-2-Mini's row is four 256-token answers to a code prompt over two
starts, with its vision tower loaded and its experts, 10.2 GiB, all in memory;
prose answers decoded at 53 to 59 tokens a second, and a 2,890-token prompt
prefilled in 2.6 s.

`Qwen4-35B-A3B-GGUF:UD-Q4_K_M`, the desktop app's recommended model from 24 GB
Macs up, serves on them too: its routed experts and its 11.5 GB PLE table
stream from the SSD (`--expert-memory` and `--ple-memory` auto), so it decodes
more slowly than on a Mac of 36 GB or more.
It has no row above, as it has not been measured on a 24 GB Mac; measured under
a 24 GB Mac's memory budget on an M5 Max, it loaded and passed every check.

The context column reports capacity, not the prompt length of the decode
measurement. The SSD cache, on by default, sets its state staging aside within
this memory: on the M6 it costs the 27B 4,096 tokens of advertised context,
which `--max-cache-disk 0` gives back (57,337 tokens, 86,009 with
`--language-only`). Coding agents need about 100K tokens (Claude Code's own
prompt is about 33K, and at 64K it compacted repeatedly and stopped), so serve
the 27B with `--language-only` for them; with `--disable-ane` and
`--max-cache-disk 0` as well it advertises 102,393 tokens.

Splash grows into free memory only while macOS reports no memory pressure and
its spare memory, the free, file-backed and purgeable pages and half of what
compressing other applications would free, keeps a reserve of 7% of the Mac's
memory (2 to 7 GiB) and a 1 GiB margin, 3 GiB on these Macs. It gives cached
memory back when that spare memory runs short of the margin, not for macOS's
warning alone, but a request in service still takes the memory it needs within
`--max-memory`, so these models leave other applications little room. A request that cannot get memory waits for it,
and so do the requests of its priority or below that the scheduler would start
after it. While an earlier request is at work, as one prefilling a prompt near
the context limit can be for many minutes, they wait with no time limit; without
one, the request refused memory fails after 30 s with `resource_timeout`: close
memory-heavy applications, or serve with `--language-only`. To bound the wait,
give requests a `timeout`, or serve with `--request-timeout`, which bounds the
long request too. A streaming request receives a keepalive every 2 s while it
waits; a non-streaming one receives nothing until its answer, so a client's
read timeout may end it first.
Critical memory pressure can suspend a long request; the
[SSD cache](server.md#ssd-cache), on by default, keeps its progress and
cached prefixes, and writes whenever memory runs short: serving
Ternary-Bonsai-2-27B PQ2_0 to six clients' mixed traffic for 30 minutes, a
16 GiB SSD cache on the M6 wrote 26 GB, about 50 GB an hour, and read 36 GB.
`--max-cache-disk-writes` sets a write budget to spare the drive, such as
`25G` a day on a 256 GB Mac: once it is spent, the cache writes nothing and
keeps to memory until the budget refills.

See [the low-bit GGUF measurements](https://github.com/incoai/splash/pull/160)
for the workloads, memory pressure, SSD settings and limitations, and
[the Bonsai measurements](https://github.com/incoai/splash/pull/166) for PQ2_0.
