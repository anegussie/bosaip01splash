# Splash documentation

These documents run from using Splash to working on it:

- [Server](server.md): building and running Splash, its server's options, where
  models are kept, API model aliases, reasoning and thinking settings, agent
  launchers, and upgrading.
- [API](api.md): the endpoints, request fields and limits, sampling, streaming,
  tool calls, structured output, images and PDFs, status and errors.
- [Models](models.md): the model formats Splash loads, drafts, vision, chat
  templates, local model files and Splash packages.
- [Internals](internals.md): the code's boundaries, installation, weight
  loading, kernels, sparse attention, Neural Engine prefill, host steps,
  residency, admission and eviction, sliding windows, the disk tier, the native
  protocol, and failures.
- [Validate](validate.md): the checks, the release check and local benchmarks.
- [Package](package.md): the release archive and bottle, the desktop app, its
  updates and releases, and private test releases.
- [Performance](performance.md): measurements, option-20 Mac planning
  estimates with prefill and generation TPS, and how they were derived.
- [Qwen4 launcher option 27](qwen4-option27.md): setup on a 16 GiB Mac, the
  expert and KV memory split, Pi and OpenCode defaults, and performance logs.
- [Qwen4 launcher option 28](qwen4-option28.md) covers GSQ-RCO IQ2_S with
  Q8_0 n-grams, vision and text-only settings, expert memory, and local Pi usage.
  See the [M5 results](performance.md#option-28-qwen4-on-a-16-gib-m5),
  [benchmark report](../dev/benchmarks/qwen4-option28-performance-20261211.md)
  and [remaining validation](qwen4-option28-performance-plan.md#remaining-validation).
- [All-in-One Course Reader](slides/all.html) &amp; [Interactive Tutorials Hub](slides/index.html):
  open **every deck (11 decks, 172 slides), interactive lab, and `docs/*.md` guide from a single page** (`slides/all.html`), or browse the Hub (`slides/index.html`) with a complete 172-slide sitemap, aggregate Course Mastery &amp; Continue bar, searchable 44-term engineering glossary, automatic slide &amp; micro-quiz progress tracking, interactive 9-hop **Trace One Prompt** call stack, 6 role-based playlists, uniform `Hide Code (C)` + `?` shortcuts + print-to-PDF support, and an offline verifier (`python3 docs/slides/check_slides.py --update-index`):
  - [Math Behind Splash: SWE Primer, Proofs &amp; Eq &harr; Code](slides/math-foundations-tutorial.html):
    16-slide math-first starting point for software engineers: symbol-to-array
    primer, Qwen4 tensor-shape ledger, per-topic systems analogies &amp; failure modes,
    Roofline/GDN/RoPE/Split-KV/MoE/rejection/wave derivations + 4 labs (2&times;2 &amp;
    bf16 router-flip stepper, live Equation &harr; Metal Code synchronizer,
    Roofline/Coupon, Split-KV/GDN stability).
  - [Metal Kernel Optimizations &amp; Architecture Tutorial](slides/kernel-optimizations.html):
    54-slide deck &amp; searchable 31-file codebase directory covering Splash's
    5-layer stack, Metal register/INT8/MoE/GDN/QSA kernels, Option 27 Passes 1–3,
    math-first symbol maps, and Mac hardware scaling.
  - [Quantization Formats &amp; In-Register Decode Tutorial](slides/quantization-and-roofline-tutorial.html):
    10-slide bit-level walkthrough of `quant_formats.h`, ABI/image contracts
    (`QuantFormat.h`, `GgufImage.hpp`), interactive Bit Block Inspector, Bandwidth
    Roofline &amp; Weight Footprint Calculator.
  - [Write Your First Metal Kernel Workshop](slides/metal-kernel-workshop.html):
    14-slide practitioner walkthrough with Linear Algebra paired alongside ABI
    structs, interactive GDN Equation &harr; Code highlighting, C++ `CommandGraph` ops,
    and 3 GPU labs (TGM Occupancy, 32-Lane SIMD Butterfly &amp; Memory Ladder,
    and Spot the Real Kernel Bug).
  - [DFlash2 Speculative Tree &amp; ARC Memory Governor Tutorial](slides/speculative-and-memory-tutorial.html):
    14-slide walkthrough + interactive Tree Verify TPS Simulator, Live ARC
    `scan_` Cache Simulator, and verbatim `VerifyTree.h`/`MemoryGovernor.hpp`/`SlotRecycler.hpp`
    contracts.
  - [ANE Hybrid Prefill &amp; Mid-Command Host Steps](slides/ane-and-host-steps-tutorial.html):
    10-slide deep dive into Walsh-Hadamard `H(Dx)` outlier dispersion, zero-copy
    `IOSurface` packing, `SharedEvent` handoffs, and `coherent(system)` CPU host
    steps + 2 interactive labs.
  - [Serving Stack, Native Protocol &amp; Tree Constraints](slides/serving-and-constraints-tutorial.html):
    10-slide walkthrough of Splash's 4 HTTP dialects (`openai`, `anthropic`,
    `responses`, `scoring`), `SPLH` v16 binary Unix-socket wire framing, forward-only
    `TokenConstraint` tree grammar masks, `ThinkingCodec` Fernet signatures, crash
    supervision, and 11-stage telemetry + 2 interactive labs.
  - [Beyond Dense Transformers: Vision, Looped &amp; Hybrid Models](slides/vision-looped-and-hybrid-models-tutorial.html):
    10-slide walkthrough of Splash's shared engine across `Inkling2Loop` looped
    depth (`24L -> 48x`), `Flint` sliding/NoPE windows &amp; sinks, `Qwen3_6Moe`,
    `MDFV0001` vision repacking, `SparseRowStore` SSD tables, and immutable
    `WeightSource` identity + 2 interactive labs.
  - [Software Engineer's Implementation Playbook](slides/swe-implementation-playbook.html):
    10-slide practical engineering guide covering `check_architecture.py` CI
    guardrails (`AwakeClock`, `setTableReach`, `PageStorage`), process/thread
    ownership, `FdTransport`/`NativeRuntime`, `ReclaimClass`/`MemoryLedger`,
    `CommandWatchdog`, C++ move-only/lifetime idioms, an interactive Call-Flow
    Stepper, and "How Do I Change X?" PR recipes.
  - [Model Architecture Math: Residuals, Mixers &amp; MoE](slides/model-math-architecture-tutorial.html):
    12-slide mathematical reference comparing all 5 Splash architectures
    (`Qwen3_8`, `Qwen3_6Moe`, `Qwen4Exp`, `Flint`, `Inkling2Loop`), 4-stream
    `HyperConnection` weights, `BlockResidualMix` depth softmax, rank-64
    `MessageGate`, Qwen4 PLE 3-gram convs, 5 attention variants (GDN, GQA, QSA,
    NoPE+Sinks, `RelativeAttention`), 3 compiled MoE routings, `LogitFinish`
    softcaps, and 2 interactive labs.
  - [Common GPU Kernel Optimization Techniques](slides/kernel-optimization-techniques-tutorial.html):
    12-slide field guide to the 12 core GPU kernel optimizations with a CUDA/Triton
    &harr; Metal Rosetta Stone, SoA plane splitting, epilogue fusion, double
    buffering (including the -27% loop-duplication counter-example), `sgmatrix.h`
    register promotion, `+1` SRAM bank padding, `simd_shuffle_xor`, INT8 2&times;
    factoring, golden-ratio swizzle, and 2 interactive labs.

Building from source needs Apple Silicon with macOS 26.4+, Xcode 26 or newer,
Python 3.12–3.14, and a Metal 4 compiler with `uint4b_format` tensor support.
The macOS 26.2 SDK can compile the host code, but Xcode 26.2's default Metal
component cannot compile the kernels; select a newer Metal toolchain when
using that SDK. Packaged users need none of these development tools.
