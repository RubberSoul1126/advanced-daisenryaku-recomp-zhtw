/*
 * The 4x kernel below is adapted from Josep del Rio's xBRjs (Hyllian's xBR).
 * https://github.com/joseprio/xBRjs/tree/f8b3ab8ed6ec7d65524d96a4acc9b40f9aad7428
 *
 * Copyright 2020 Josep del Rio
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE.
 */
#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>

namespace {

struct XbrPixel {
    double y, u, v;
    uint32_t argb;
};

XbrPixel to_xbr_pixel(uint32_t argb)
{
    const double r = (argb >> 16) & 255, g = (argb >> 8) & 255, b = argb & 255;
    return {
        r * .299000 + g * .587000 + b * .114000,
        r * -.168736 + g * -.331264 + b * .500000,
        r * .500000 + g * -.418688 + b * -.081312,
        argb | 0xff000000u
    };
}

double distance(const XbrPixel &a, const XbrPixel &b)
{
    return 48 * std::abs(a.y - b.y) + 7 * std::abs(a.u - b.u) + 6 * std::abs(a.v - b.v);
}

bool similar(const XbrPixel &a, const XbrPixel &b)
{
    return std::abs(a.y - b.y) <= 48 && std::abs(a.u - b.u) <= 7 && std::abs(a.v - b.v) <= 6;
}

uint32_t blend(uint32_t base, uint32_t edge, unsigned edge_weight)
{
    const unsigned base_weight = 4 - edge_weight;
    const unsigned red = (((base >> 16) & 255) * base_weight + ((edge >> 16) & 255) * edge_weight) / 4;
    const unsigned green = (((base >> 8) & 255) * base_weight + ((edge >> 8) & 255) * edge_weight) / 4;
    const unsigned blue = ((base & 255) * base_weight + (edge & 255) * edge_weight) / 4;
    return 0xff000000u | (red << 16) | (green << 8) | blue;
}

/* Assess the bottom-right corner of a pixel. Each call gets one rotation of
 * the same 5-by-5 source neighborhood and destination block. */
void scale_corner(const XbrPixel &e, const XbrPixel &i, const XbrPixel &h, const XbrPixel &f,
                  const XbrPixel &g, const XbrPixel &c, const XbrPixel &d, const XbrPixel &b,
                  const XbrPixel &f4, const XbrPixel &i4, const XbrPixel &h5, const XbrPixel &i5,
                  uint32_t &n15, uint32_t &n14, uint32_t &n11, uint32_t &n3,
                  uint32_t &n7, uint32_t &n10, uint32_t &n13, uint32_t &n12)
{
    if (e.argb == h.argb || e.argb == f.argb)
        return;

    /* Keep the integer truncation of xBRjs's shifts before multiplying. */
    const double along = distance(e, c) + distance(e, g) + distance(i, h5) + distance(i, f4)
                         + 4 * static_cast<int>(distance(h, f));
    const double across = distance(h, d) + distance(h, i5) + distance(f, i4) + distance(f, b)
                          + 4 * static_cast<int>(distance(e, i));
    const uint32_t edge = distance(e, f) <= distance(e, h) ? f.argb : h.argb;
    const bool clear_edge = (!similar(f, b) && !similar(h, d))
                            || (similar(e, i) && !similar(f, i4) && !similar(h, i5))
                            || similar(e, g) || similar(e, c);
    if (along < across && clear_edge) {
        const double left_distance = distance(f, g);
        const double up_distance = distance(h, c);
        const bool left = 2 * static_cast<int>(left_distance) <= up_distance
                          && e.argb != g.argb && d.argb != g.argb;
        const bool up = left_distance >= 2 * static_cast<int>(up_distance)
                        && e.argb != c.argb && b.argb != c.argb;
        n15 = edge;
        if (left) {
            n14 = edge;
            n11 = blend(n11, edge, 3);
            n13 = blend(n13, edge, 3);
            n12 = blend(n12, edge, 1);
            n10 = blend(n10, edge, 1);
        }
        if (up) {
            n14 = blend(n14, edge, 3);
            n11 = edge;
            n3 = blend(n3, edge, 1);
            n7 = blend(n7, edge, 3);
            n10 = blend(n10, edge, 1);
        }
        if (!left && !up) {
            n14 = blend(n14, edge, 2);
            n11 = blend(n11, edge, 2);
        }
    } else if (along <= across) {
        n15 = blend(n15, edge, 2);
    }
}

void scale_rows(const XbrPixel *src, uint32_t *dst, int w, int h, int begin, int end)
{
    const int stride = 4 * w;
    for (int y = begin; y < end; ++y) {
        const XbrPixel *rows[5];
        for (int dy = -2; dy <= 2; ++dy)
            rows[dy + 2] = src + static_cast<size_t>(std::clamp(y + dy, 0, h - 1)) * w;
        for (int x = 0; x < w; ++x) {
            const int xm2 = std::max(0, x - 2), xm1 = std::max(0, x - 1);
            const int xp1 = std::min(w - 1, x + 1), xp2 = std::min(w - 1, x + 2);
            const auto &a1 = rows[0][xm1], &b1 = rows[0][x], &c1 = rows[0][xp1];
            const auto &a0 = rows[1][xm2], &a = rows[1][xm1], &b = rows[1][x], &c = rows[1][xp1], &c4 = rows[1][xp2];
            const auto &d0 = rows[2][xm2], &d = rows[2][xm1], &e = rows[2][x], &f = rows[2][xp1], &f4 = rows[2][xp2];
            const auto &g0 = rows[3][xm2], &g = rows[3][xm1], &p_h = rows[3][x], &i = rows[3][xp1], &i4 = rows[3][xp2];
            const auto &g5 = rows[4][xm1], &h5 = rows[4][x], &i5 = rows[4][xp1];

            uint32_t block[16];
            std::fill_n(block, 16, e.argb);
            scale_corner(e, i, p_h, f, g, c, d, b, f4, i4, h5, i5,
                         block[15], block[14], block[11], block[3], block[7], block[10], block[13], block[12]);
            scale_corner(e, c, f, b, i, a, p_h, d, b1, c1, f4, c4,
                         block[3], block[7], block[2], block[0], block[1], block[6], block[11], block[15]);
            scale_corner(e, a, b, d, c, g, f, p_h, d0, a0, b1, a1,
                         block[0], block[1], block[4], block[12], block[8], block[5], block[2], block[3]);
            scale_corner(e, g, d, p_h, a, i, b, f, h5, g5, d0, g0,
                         block[12], block[8], block[13], block[15], block[14], block[9], block[4], block[0]);
            uint32_t *pixel = dst + static_cast<size_t>(4 * y) * stride + 4 * x;
            for (int row = 0; row < 4; ++row)
                std::copy_n(block + row * 4, 4, pixel + row * stride);
        }
    }
}

struct XbrPool {
    int n_threads = 1;
    std::vector<std::thread> workers;
    std::mutex mtx;
    std::condition_variable cv_start;
    std::condition_variable cv_done;

    uint64_t generation = 0;
    int pending = 0;

    const XbrPixel *job_src = nullptr;
    uint32_t *job_dst = nullptr;
    int job_w = 0;
    int job_h = 0;
    std::vector<std::pair<int, int>> slices;

    XbrPool() {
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
                    const XbrPixel *s = job_src;
                    uint32_t *d = job_dst;
                    int w = job_w, h = job_h;
                    lk.unlock();

                    if (y0 < y1) {
                        scale_rows(s, d, w, h, y0, y1);
                    }

                    lk.lock();
                    if (--pending == 0) {
                        cv_done.notify_one();
                    }
                }
            });
        }
    }

    void run_range(const XbrPixel *src, uint32_t *dst, int w, int h, int yFirst, int yLast) {
        int rows = yLast - yFirst;
        if (rows <= 0) return;
        if (n_threads <= 1 || rows < 32) {
            scale_rows(src, dst, w, h, yFirst, yLast);
            return;
        }
        int active = (std::min)(n_threads, (std::max)(1, rows / 16));
        if (active <= 1) {
            scale_rows(src, dst, w, h, yFirst, yLast);
            return;
        }
        {
            std::lock_guard<std::mutex> lk(mtx);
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
            scale_rows(src, dst, w, h, m0, m1);
        }

        std::unique_lock<std::mutex> lk(mtx);
        cv_done.wait(lk, [&]() { return pending == 0; });
    }
};

XbrPool &pool() {
    /* Intentional process-lifetime singleton: avoids ExitProcess thread-join deadlock on Windows. */
    static XbrPool *p = new XbrPool();
    return *p;
}

std::vector<uint32_t> s_prev_src;
std::vector<XbrPixel> s_source;
uint32_t *s_prev_dst;
std::vector<uint8_t>  s_dirty;
int s_prev_w = 0;
int s_prev_h = 0;

} // namespace

extern "C" void ad_xbr_scale4x(const uint32_t *src, uint32_t *dst, int w, int h)
{
    if (!src || !dst || w <= 0 || h <= 0)
        return;

    const size_t row_bytes = static_cast<size_t>(w) * sizeof(uint32_t);
    const size_t total_px  = static_cast<size_t>(w) * static_cast<size_t>(h);

    if (w != s_prev_w || h != s_prev_h || dst != s_prev_dst || s_prev_src.size() != total_px) {
        s_prev_src.resize(total_px);
        s_dirty.resize(static_cast<size_t>(h));
        s_source.resize(total_px);
        std::transform(src, src + total_px, s_source.begin(), to_xbr_pixel);
        std::memcpy(s_prev_src.data(), src, total_px * sizeof(uint32_t));
        s_prev_w = w;
        s_prev_h = h;
        s_prev_dst = dst;
        pool().run_range(s_source.data(), dst, w, h, 0, h);
        return;
    }

    std::memset(s_dirty.data(), 0, static_cast<size_t>(h));
    int any_changed = 0;
    for (int y = 0; y < h; ++y) {
        const uint32_t *sr = src + static_cast<size_t>(y) * static_cast<size_t>(w);
        uint32_t *pr = s_prev_src.data() + static_cast<size_t>(y) * static_cast<size_t>(w);
        if (std::memcmp(sr, pr, row_bytes) != 0) {
            std::memcpy(pr, sr, row_bytes);
            std::transform(sr, sr + w, s_source.data() + static_cast<size_t>(y) * w, to_xbr_pixel);
            /* Expand by ±2 rows for xBR's 5x5 analysis neighborhood. */
            int lo = (y > 2) ? (y - 2) : 0;
            int hi = (y + 2 < h) ? (y + 2) : (h - 1);
            for (int k = lo; k <= hi; ++k) s_dirty[static_cast<size_t>(k)] = 1;
            any_changed = 1;
        }
    }
    if (!any_changed)
        return;

    /* Scale each contiguous dirty band (multithreaded automatically for wide bands). */
    XbrPool &p = pool();
    int y = 0;
    while (y < h) {
        while (y < h && !s_dirty[static_cast<size_t>(y)]) ++y;
        if (y >= h) break;
        int y0 = y;
        while (y < h && s_dirty[static_cast<size_t>(y)]) ++y;
        p.run_range(s_source.data(), dst, w, h, y0, y);
    }
}
