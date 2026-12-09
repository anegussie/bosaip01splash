# Qwen4 launcher option 27

Option 27 serves `unsloth/Qwen4-35B-A3B-GGUF:UD-IQ3_XXS` in text mode with
the `RadixArk/Qwen4-35B-A3B-Dflash2` draft. The launcher pins both revisions.
Splash downloads the two target shards and the draft when they are absent
from its model cache.

## Start the server

```bash
~/startllamacpp.sh --direct 27
```

The launcher expects the Qwen4-capable binary at
`~/splash/qwen4-option27/splash`. Set `SPLASH_QWEN4_BIN` if you installed it
elsewhere. The default API is `http://127.0.0.1:1235/v1` and the served model
alias is `qwen4-35b-a3b-iq3-xxs-splash`. Wait for `Ready` before connecting a
client.

## Memory and context

| Setting | Default profile |
| --- | --- |
| Metal allocation cap | 10.5 GiB |
| Persistent KV and prefix cache on SSD | 8 GiB |
| KV quantization | Symmetric INT8 |
| Weight loading | `--weights auto` |
| Active requests | 1 |
| Prefill chunks | 2,048 tokens |
| Draft verification | `auto` |
| Expert store | Requested `4,850 MiB` (`3,315 / 10,240` slots = `32.4%`), including `214 MiB` lean staging |
| N-gram table | 10.73 GiB on SSD, with a 106.5 MiB (`111,673,344` B, `1,041,944`-row) row cache |
| Server context | `auto` (`98,289` resident KV tokens, `450,833` spilled KV tokens on SSD) |

On the measured 16 GiB Mac (`qwen4-option27`, branch `option27-perf-20261204`,
`2ce75847` fixing the `4cfe51b6` `hyper_connection_combine` threadgroup mismatch),
the updated memory plan (`10.5 GiB` cap, `4,850 MiB` experts,
`--weights auto`) has **3,315 expert slots** (`32.4%`, up from 2,165 on Dec 7,
**+53.1%**), **98,289 resident KV tokens** (above Pi's 73,728 compaction
threshold, with SSD KV spill above that), **1,041,944 cached n-gram rows**
(exceeding the 940,597 rows used across a 2-hour live coding session with zero
evictions), and **zero deficit** under the `10.5 GiB` Metal cap with the
default 8 GiB SSD quota (up to `450,833` spilled-KV context when 8 GiB is free
above the 10.0 GiB volume reserve, scaling down automatically if volume free
space is tighter).
The resident figure is a planner limit. Qwen4 also folds rolling decode reply
checkpoints (`foldsState() == true`, permitted under `warning` memory pressure),
eliminating `kv_without_state` re-prefills across multi-turn replies.
Check `/status` for the current limits and the KV mode of active requests.
The persistent cache is stored under
`~/Library/Caches/Splash/qwen4-option27-iq3-xxs`.

The tuned expert and n-gram split applies to the default `10.5G` Metal cap, 8G
SSD quota, and automatic context when both store sizes are unset. Use
`SPLASH_QWEN4_EXPERT_MEMORY=auto SPLASH_QWEN4_PLE_MEMORY=auto` to reproduce
the baseline allocation. Memory, SSD quota, and context overrides use
`SPLASH_QWEN4_MAX_MEMORY`, `SPLASH_QWEN4_MAX_CACHE_DISK`, and
`SPLASH_QWEN4_MAX_CONTEXT`, respectively.

## Pi and OpenCode

| Client | Model | Configured context | Reasoning |
| --- | --- | ---: | --- |
| Pi | `splash-local/qwen4-35b-a3b-iq3-xxs-splash` | 114,688 | `low` |
| OpenCode | `local-llama/qwen4-35b-a3b-iq3-xxs-splash` | 114,688 | `none` by default. Choose the `thinking` variant for `low`. |

Both clients are configured for up to 8,192 output tokens. OpenCode reserves
those tokens by setting its input limit to 106,496. Pi stores its model and
thinking defaults in `~/.pi/agent/models.json` and `~/.pi/agent/settings.json`.
Use Pi's `--thinking off` to reproduce the benchmark setting. OpenCode's
profile lives in the global `~/.config/opencode/opencode.json`.

Pi's option 27 compacts around 73,728 tokens on the configured 114,688-token
context. It keeps approximately 20,000 recent tokens and adds a checkpoint
summary. Normal turns use low thinking. The checkpoint uses thinking off
and a 4,096-token output cap. An incomplete checkpoint leaves the original
history available. Restart or reload Pi to pick up local settings changes.

Append follow-ups as new turns to preserve the rendered prefix. Editing an
earlier message can move the matching prefix before its saved checkpoint and
force more prefill.

## Logs and performance

With `~/monitorsplash.sh` installed, option 27 starts it automatically. The
monitor samples every 60 seconds and writes a `[PERF]` report every five
minutes, starting five minutes after its first ready sample. Each `[PERF]`
line reports both the five-minute interval average (`interval average PP=...
TPS=...`, or `idle` when no tokens were processed/generated) and the
cumulative average since engine startup (`average since engine start PP=...
TPS=...`), along with lifetime and interval token/request counts.

On short cached follow-up turns (`~100–800` uncached tokens), reported PP
typically reads `~100–350 tok/s` even when TTFT stays around `~2 s`: with
`2,165 / 10,240` experts resident (`21.1%`), each prefill chunk still streams
`~8–11 GiB` of missing experts from SSD (`~1.9–2.4 s` floor), whereas
multi-thousand-token prefills amortize that SSD cost and reach `~600+ tok/s`.

### Live M5 compute & ANE breakdown (2026-12-07)

Measured live runs on Apple M5 (8-core GPU, Apple GPU family 10, 16 GiB RAM,
macOS 27.2.1): `100%` of neural compute runs on the M5 Metal GPU (including
on-GPU Apple10 `matmul2d` Neural Accelerators), while ANE compute is **`0%`**
(`ane_ffn_bytes = 0`). The ANE co-processor is reserved exclusively for
all-dense SwiGLU FFN prefill chunks (`M >= 512`).

| Run (2026-12-07) | Reqs | Uncached PP | Decode | ANE Compute | M5 Metal GPU Wall Time | NVMe/CPU `ExpertStore` Host-Step Wall Time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Option 27** (`Qwen4-35B-A3B UD-IQ3_XXS`, `15:19:54–17:06:16`) | 99 | `114,738` (`433.8 tok/s`) | `54,252` (`27.8 tok/s`) | **`0%`** (`0.0 s`) | **`49.8%`** (`~1,103.8 s`) | **`50.2%`** (`1,111.2 s`, `8.86 TB` read, `22.7%` PP / `72.8%` dec hit) |
| **Option 21** (`Qwen3.8-Flash-Next Q2_0`, `11:44:53–11:52:20`) | 18 | `20,361` (`219.4 tok/s`) | `4,470` (`17.0 tok/s`) | **`0%`** (`0.0 s`) | **`44.1%`** (`156.7 s`) | **`55.9%`** (`199.0 s`, `1.68 TB` read, `18.0%` PP / `61.6%` dec hit) |
| **Option 21** (`Qwen3.8-Flash-Next Q2_0`, `Dec 6 15:25–Dec 7 11:13`) | 184 | `369,683` (`263.3 tok/s`) | `113,564` (`14.6 tok/s`) | **`0%`** (`0.0 s`) | **`47.6%`** (`4,379.5 s`) | **`52.4%`** (`4,821.4 s`, `38.62 TB` read, `14.8%` PP / `55.7%` dec hit) |

### Controlled 5-trial HTTP benchmark (2026-12-09, lean staging)

With single-request lean staging (`214 MiB` staging on `qwen4-option27`), Option 27's resident expert pool increased from `2,165` to **`2,317 / 10,240` slots (`22.6%`)** under the same `9 GiB` Metal cap and `3,456 MiB` expert budget (`thermal: nominal`, `0 B` active KV spill):

| Trial | Prompt Tokens (Cached) | Prefill PP | Decode TPS | TTFT | Draft Acc |
| --- | ---: | ---: | ---: | ---: | ---: |
| `short_decode_256` | 64 (0) | 60.3 tok/s | 32.7 tok/s | 1,068 ms | 61.3% |
| `prefill_4k_decode_256` | 6,052 (0) | **952.4 tok/s** | 34.8 tok/s | 6.43 s | 77.4% |
| `prefill_16k_decode_256` | 25,817 (0) | **872.9 tok/s** | 32.1 tok/s | 29.64 s | 62.4% |
| `prefix_hit_16k_decode_256` | 25,870 (25,792) | 80.9 tok/s | **36.4 tok/s** | **974 ms** | 77.6% |
| **Overall** | — | **819.5 tok/s** | **33.7 tok/s** | — | **69.3%** (`78.8%` dec hit, `work_ms` p50 `0.512 ms`, `resume_ms` max `1.09 ms`) |

### Controlled 5-trial HTTP benchmark (2026-12-09, `4cfe51b6`, `10.5G` + `--weights auto` + `4,850M` experts)

Raising Option 27's cap to `10.5 GiB` with `--weights auto` and `4,850 MiB` experts on `4cfe51b6` (+ upstream `90755113`) added **+998 resident expert slots** (`2,317 → 3,315` = `32.4%`), raised resident KV to `98,289` tokens (`450,833` spilled), and lifted decode hit rate to **`85.6%`** (`45.0%` prefill hit rate, `thermal: nominal`, `0 B` active KV spill):

| Trial | Prompt Tokens (Cached) | Prefill PP | Decode TPS | TTFT | Draft Acc |
| --- | ---: | ---: | ---: | ---: | ---: |
| `warmup` | 58 (0) | 59.8 tok/s | 37.9 tok/s | 989 ms | 76.5% |
| `short_decode_256` | 65 (0) | 75.8 tok/s | 39.1 tok/s | 864 ms | 55.5% |
| `prefill_4k_decode_256` | 6,168 (0) | **1,122.1 tok/s** | 36.2 tok/s | 5.55 s | 40.4% |
| `prefill_16k_decode_256` | 26,289 (0) | **1,042.9 tok/s** | 37.7 tok/s | 25.28 s | 63.8% |
| `prefix_hit_16k_decode_256` | 26,342 (26,272) | 101.5 tok/s | **46.8 tok/s** | **699 ms** | 76.8% |
| **Overall** | — | **982.8 tok/s** | **39.5 tok/s** | — | **58.3%** (`85.6%` dec hit, `45.0%` PP hit, `work_ms` p50 `0.512 ms`, `resume_ms` max `1.10 ms`) |

```bash
rg -F '[PERF]' ~/.local/state/llama-server/qwen4-35b-a3b-iq3-xxs-splash-latest.log
```

The structured records are in
`~/.local/state/llama-server/splash-performance.jsonl`. See the
[telemetry guide](../dev/benchmarks/telemetry.md) for calculation and reset
details, the [performance comparison](performance.md#option-27-qwen4-on-a-16-gib-mac)
for the 30K and 60K coding results, and the
[December 4 optimization report](../dev/benchmarks/qwen4-option27-perf-20261204.md)
for the engine and kernel benchmark breakdown.
