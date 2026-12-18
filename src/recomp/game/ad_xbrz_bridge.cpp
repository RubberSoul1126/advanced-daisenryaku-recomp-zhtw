#include "xbrz.h"
#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>

namespace {

struct XbrzPool {
    int n_threads = 1;
    std::vector<std::thread> workers;
    std::mutex mtx;
    std::condition_variable cv_start;
    std::condition_variable cv_done;

    uint64_t generation = 0;
    int pending = 0;

    int job_factor = 4;
    const uint32_t *job_src = nullptr;
    uint32_t *job_dst = nullptr;
    int job_w = 0;
    int job_h = 0;
    std::vector<std::pair<int, int>> slices;

    XbrzPool() {
        unsigned hc = std::thread::hardware_concurrency();
        n_threads = (hc >= 2) ? static_cast<int>((std::min)(hc, 8u)) : 1;
        slices.resize(static_cast<size_t>(n_threads));
        for (int idx = 1; idx < n_threads; ++idx) {
            workers.emplace_back([this, idx]() {
                uint64_t my_gen = 0;
                for (;;) {
                    std::unique_lock<std::mutex> lk(mtx);
                    cv_start.wait(lk, [&]() { return generation != my_gen; });
                    my_gen = generation;
                    auto [y0, y1] = slices[static_cast<size_t>(idx)];
                    int f = job_factor;
                    const uint32_t *s = job_src;
                    uint32_t *d = job_dst;
                    int w = job_w, h = job_h;
                    lk.unlock();

                    if (y0 < y1) {
                        xbrz::scale(static_cast<size_t>(f), s, d, w, h,
                                    xbrz::ColorFormat::RGB, xbrz::ScalerCfg(), y0, y1);
                    }

                    lk.lock();
                    if (--pending == 0) {
                        cv_done.notify_one();
                    }
                }
            });
        }
    }

    void run_range(int factor, const uint32_t *src, uint32_t *dst, int w, int h, int yFirst, int yLast) {
        int rows = yLast - yFirst;
        if (rows <= 0) return;
        if (n_threads <= 1 || rows < 32) {
            xbrz::scale(static_cast<size_t>(factor), src, dst, w, h,
                        xbrz::ColorFormat::RGB, xbrz::ScalerCfg(), yFirst, yLast);
            return;
        }
        int active = (std::min)(n_threads, (std::max)(1, rows / 16));
        if (active <= 1) {
            xbrz::scale(static_cast<size_t>(factor), src, dst, w, h,
                        xbrz::ColorFormat::RGB, xbrz::ScalerCfg(), yFirst, yLast);
            return;
        }
        {
            std::lock_guard<std::mutex> lk(mtx);
            job_factor = factor;
            job_src = src;
            job_dst = dst;
            job_w = w;
            job_h = h;
            for (int i = 0; i < n_threads; ++i) {
                if (i < active) {
                    int s0 = yFirst + (rows * i) / active;
                    int s1 = yFirst + (rows * (i + 1)) / active;
                    slices[static_cast<size_t>(i)] = {s0, s1};
                } else {
                    slices[static_cast<size_t>(i)] = {0, 0};
                }
            }
            pending = n_threads - 1;
            ++generation;
        }
        cv_start.notify_all();

        auto [m0, m1] = slices[0];
        if (m0 < m1) {
            xbrz::scale(static_cast<size_t>(factor), src, dst, w, h,
                        xbrz::ColorFormat::RGB, xbrz::ScalerCfg(), m0, m1);
        }

        std::unique_lock<std::mutex> lk(mtx);
        cv_done.wait(lk, [&]() { return pending == 0; });
    }
};

XbrzPool &pool() {
    /* Intentional process-lifetime singleton: avoids ExitProcess thread-join deadlock on Windows. */
    static XbrzPool *p = new XbrzPool();
    return *p;
}

std::vector<uint32_t> s_prev_src;
std::vector<uint8_t>  s_dirty;
int s_prev_w = 0;
int s_prev_h = 0;
int s_prev_factor = 0;

} // namespace

extern "C" void ad_xbrz_scale(int factor, const uint32_t *src, uint32_t *dst, int w, int h)
{
    if (factor < 2 || factor > 6 || !src || !dst || w <= 0 || h <= 0)
        return;

    const size_t row_bytes = static_cast<size_t>(w) * sizeof(uint32_t);
    const size_t total_px  = static_cast<size_t>(w) * static_cast<size_t>(h);

    if (w != s_prev_w || h != s_prev_h || factor != s_prev_factor || s_prev_src.size() != total_px) {
        s_prev_src.resize(total_px);
        s_dirty.resize(static_cast<size_t>(h));
        std::memcpy(s_prev_src.data(), src, total_px * sizeof(uint32_t));
        s_prev_w = w;
        s_prev_h = h;
        s_prev_factor = factor;
        pool().run_range(factor, src, dst, w, h, 0, h);
        return;
    }

    std::memset(s_dirty.data(), 0, static_cast<size_t>(h));
    int any_changed = 0;
    for (int y = 0; y < h; ++y) {
        const uint32_t *sr = src + static_cast<size_t>(y) * static_cast<size_t>(w);
        uint32_t *pr = s_prev_src.data() + static_cast<size_t>(y) * static_cast<size_t>(w);
        if (std::memcmp(sr, pr, row_bytes) != 0) {
            std::memcpy(pr, sr, row_bytes);
            /* Expand by ±2 rows for xBRZ's 5x5 analysis neighborhood (see xbrz.h). */
            int lo = (y > 2) ? (y - 2) : 0;
            int hi = (y + 2 < h) ? (y + 2) : (h - 1);
            for (int k = lo; k <= hi; ++k) s_dirty[static_cast<size_t>(k)] = 1;
            any_changed = 1;
        }
    }
    if (!any_changed)
        return;

    /* Scale each contiguous dirty band (multithreaded automatically for wide bands). */
    XbrzPool &p = pool();
    int y = 0;
    while (y < h) {
        while (y < h && !s_dirty[static_cast<size_t>(y)]) ++y;
        if (y >= h) break;
        int y0 = y;
        while (y < h && s_dirty[static_cast<size_t>(y)]) ++y;
        p.run_range(factor, src, dst, w, h, y0, y);
    }
}
