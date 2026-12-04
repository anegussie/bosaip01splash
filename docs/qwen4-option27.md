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
| Metal allocation cap | 9 GiB |
| Persistent KV and prefix cache on SSD | 3 GiB |
| KV quantization | Symmetric INT8 |
| Active requests | 1 |
| Prefill chunks | 2,048 tokens |
| Draft verification | `auto` |
| Expert store | Requested 2,880 MiB, including staging |
| N-gram table | 10.73 GiB on SSD, with a 198.5 MiB row cache |
| Server context | `auto` |

On the measured 16 GiB Mac (`qwen4-option27`, branch `option27-perf-20261204`,
commit `3e2815cd`), the memory plan had **1,752 expert slots**,
**139,249 resident KV tokens**, and **up to 284,128 tokens of advertised server
context** with a full 3 GiB SSD quota (227,936 when only 2.4 GiB was available
above the 10.0 GiB volume reserve). The resident figure is a planner limit.
Check `/status` for the current limits and the KV mode of active requests.
The persistent cache is stored under
`~/Library/Caches/Splash/qwen4-option27-iq3-xxs`.

The tuned expert and n-gram split applies to the default 9G Metal cap, 3G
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
minutes, starting five minutes after its first ready sample. PP is prefill
throughput and TPS is decode throughput. Both are cumulative since engine
startup, with separate interval token and request counts.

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
