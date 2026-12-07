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
- [Interactive Tutorials Hub](slides/index.html): self-contained browser decks
  with live simulators:
  - [Metal Kernel Optimizations & Architecture Tutorial](slides/kernel-optimizations.html):
    54-slide deck & searchable 31-file codebase directory covering Splash's
    5-layer stack, Metal register/INT8/MoE/GDN/QSA kernels, Option 27 Passes 1–3,
    linear algebra callouts, and Mac hardware scaling.
  - [Write Your First Metal Kernel Workshop](slides/metal-kernel-workshop.html):
    12-slide practitioner walkthrough with Linear Algebra paired alongside ABI
    structs, Metal SIMD kernels, C++ `CommandGraph` ops, and TGM Occupancy Lab.
  - [Quantization Formats & In-Register Decode Tutorial](slides/quantization-and-roofline-tutorial.html):
    10-slide bit-level walkthrough of `quant_formats.h` + interactive Bit Block
    Inspector & Apple Silicon Bandwidth Roofline Calculator.
  - [DFlash2 Speculative Tree & ARC Memory Governor Tutorial](slides/speculative-and-memory-tutorial.html):
    14-slide walkthrough + interactive Tree Verify TPS Simulator & Live ARC
    `scan_` Cache Simulator.

Building from source needs Apple Silicon with macOS 26.4+, Xcode 26 or newer,
Python 3.12–3.14, and a Metal 4 compiler with `uint4b_format` tensor support.
The macOS 26.2 SDK can compile the host code, but Xcode 26.2's default Metal
component cannot compile the kernels; select a newer Metal toolchain when
using that SDK. Packaged users need none of these development tools.
