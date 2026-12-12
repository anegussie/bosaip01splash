#pragma once

#include <bit>
#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace splash::model {

// One predictor per streamed block. Observe all predicted nonresident
// experts, including the suffix we chose not to read. This provides feedback
// even when the depth has shrunk, without issuing trial reads.
class DecodeAhead final {
public:
  explicit DecodeAhead(uint32_t experts) : ranks_(experts) {}

  // Keep at least four candidates. Trim only a contiguous tail with at
  // least 32 observations at each rank and fewer than four uses in the
  // latest 32. A missed route immediately restores that rank for 32 loads.
  [[nodiscard]] size_t depth(size_t count) const noexcept {
    if ((loads_ & 31) == 0) return count;
    while (count > 4) {
      const Rank &rank = ranks_[count - 1];
      if (rank.samples < 32 || std::popcount(rank.hits) >= 4 || rank.restoreUntil > loads_) break;
      --count;
    }
    return count;
  }

  template <typename Routed>
  uint64_t observe(std::span<const uint32_t> experts, size_t kept, Routed routed) noexcept {
    ++loads_;
    uint64_t missed = 0;
    for (size_t i = 0; i < experts.size(); ++i) {
      Rank &rank = ranks_[i];
      const bool hit = routed(experts[i]);
      rank.hits = (rank.hits << 1) | uint32_t(hit);
      if (rank.samples < 32) ++rank.samples;
      if (hit && i >= kept) {
        rank.restoreUntil = loads_ + 32;
        ++missed;
      }
    }
    return missed;
  }

private:
  struct Rank final {
    uint32_t samples = 0, hits = 0;
    uint64_t restoreUntil = 0;
  };
  std::vector<Rank> ranks_;
  uint64_t loads_ = 0;
};

} // namespace splash::model
