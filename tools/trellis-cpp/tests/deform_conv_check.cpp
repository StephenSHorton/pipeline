// Compares two builds of trellis.cpp's deformable convolution on made-up numbers: the pinned commit's own file
// (namespace renamed to trellis_old) and the patched one. tests/test_trellis_patch.py builds and runs it.
//   deform_conv_check small|real
// One line per case: shape, how many values differ, the largest difference, the largest output value, both times.
// Exit 1 if any value differs in any bit.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

#define DECLARE(ns) namespace ns { void deform_conv2d_cpu(const float*, int, int, int, const float*, const float*, \
    const float*, const float*, int, int, float*, int); }
DECLARE(trellis)
DECLARE(trellis_old)

struct Case { int Cin, Cout, H, W, K; bool bias; };

static double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

static bool run(const Case& c, unsigned seed) {
    std::mt19937 rng(seed);
    std::normal_distribution<float> g(0.f, 1.f);
    const size_t HW = (size_t)c.H * c.W, K2 = (size_t)c.K * c.K;
    std::vector<float> x(c.Cin * HW), off(2 * K2 * HW), mask(K2 * HW), w((size_t)c.Cout * c.Cin * K2), bias(c.Cout);
    for (auto& v : x) v = g(rng);
    for (auto& v : w) v = 0.05f * g(rng);
    for (auto& v : bias) v = g(rng);
    for (auto& v : mask) v = 2.f / (1.f + std::exp(-g(rng)));
    // Most offsets land a few pixels away. One in eight is an edge case: exactly on or beside the limits -1, 0, H-1
    // and H (or W), or far outside on either side.
    for (size_t t = 0; t < 2 * K2; ++t) for (size_t i = 0; i < HW; ++i) {
        const bool row = t % 2 == 0;
        const int size = row ? c.H : c.W, kp = (int)(t / 2);
        const float base = (float)((row ? (int)(i / c.W) + kp / c.K : (int)(i % c.W) + kp % c.K) - c.K / 2);
        float& o = off[t * HW + i];
        o = 3.f * g(rng);
        if (rng() % 8 == 0) {
            const float at[] = {-1.f, -0.999f, -0.5f, 0.f, size - 1.f, size - 0.5f, (float)size, -1e6f, 1e6f, 3e10f, -3e10f};
            o = at[rng() % 11] - base;
        }
    }
    std::vector<float> a(c.Cout * HW, 7.f), b(c.Cout * HW, -7.f);   // different fill: an unwritten value shows
    const float* bp = c.bias ? bias.data() : nullptr;
    const double t0 = now();
    trellis_old::deform_conv2d_cpu(x.data(), c.Cin, c.H, c.W, off.data(), mask.data(), w.data(), bp, c.Cout, c.K, a.data(), 0);
    const double t1 = now();
    trellis::deform_conv2d_cpu(x.data(), c.Cin, c.H, c.W, off.data(), mask.data(), w.data(), bp, c.Cout, c.K, b.data(), 0);
    const double t2 = now();
    double diff = 0, top = 0; bool finite = true; size_t unlike = 0;
    for (size_t i = 0; i < a.size(); ++i) {
        finite = finite && std::isfinite(a[i]) && std::isfinite(b[i]);
        unlike += std::memcmp(&a[i], &b[i], sizeof(float)) != 0;
        diff = std::max(diff, std::fabs((double)a[i] - b[i]));
        top = std::max(top, std::fabs((double)a[i]));
    }
    const bool ok = finite && unlike == 0;
    printf("%s Cin=%d Cout=%d H=%d W=%d K=%d bias=%d unlike=%zu max_diff=%.3g max_value=%.3g old_ms=%.1f new_ms=%.1f\n",
           ok ? "ok" : "DIFFERS", c.Cin, c.Cout, c.H, c.W, c.K, (int)c.bias, unlike, diff, top, 1e3 * (t1 - t0), 1e3 * (t2 - t1));
    fflush(stdout);
    return ok;
}

int main(int argc, char** argv) {
    std::vector<Case> cases = {{1, 1, 1, 1, 1, true}, {3, 5, 7, 11, 3, true}, {5, 2, 13, 4, 7, false},
                               {64, 256, 32, 32, 1, false}, {64, 256, 32, 32, 3, false}, {64, 256, 32, 32, 7, true}};
    // BiRefNet's own shapes: Cin 64, Cout 256, K 1, 3 and 7, at 32, 64, 128 and 256 pixels square.
    if (argc > 1 && !strcmp(argv[1], "real"))
        cases = {{64, 256, 64, 64, 7, false}, {64, 256, 128, 128, 7, false}, {64, 256, 256, 256, 1, false},
                 {64, 256, 256, 256, 3, false}, {64, 256, 256, 256, 7, false}};
    bool ok = true;
    for (size_t i = 0; i < cases.size(); ++i) ok = run(cases[i], 100 + (unsigned)i) && ok;
    return ok ? 0 : 1;
}
