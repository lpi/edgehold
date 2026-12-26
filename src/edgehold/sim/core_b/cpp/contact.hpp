#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <vector>

namespace core_b {

constexpr double kPi = 3.14159265358979323846;
constexpr double kV0 = 0.05;
constexpr double kFlatTol = 1e-4;

struct SnowParams {
    double H = 0.16e9;
    double S0 = 0.086e6;
    double S90 = 45e3;
    double rate_exp = 0.47;
    double Ku = 15e9;
    double mu = 0.054;
    double sidewall = 0.012;
    int join_mode = 0; // 0: max, 1: sum, 2: scale
    int n_tilt = 5;
    double tilt_x_rad[16] = {0.0, 15.0 * kPi / 180.0, 45.0 * kPi / 180.0, 63.0 * kPi / 180.0, 90.0 * kPi / 180.0};
    double tilt_y_rad[16] = {3.0 * kPi / 180.0, 9.0 * kPi / 180.0, 6.0 * kPi / 180.0, 0.0, 0.0};

    double K_unload() const {
        return std::max(Ku, 10.0 * H);
    }

    double delta_rad(double a) const {
        double d_mu = std::atan(mu);
        if (n_tilt <= 0) return d_mu;
        double d_tab = tilt_y_rad[0];
        if (a <= tilt_x_rad[0]) {
            d_tab = tilt_y_rad[0];
        } else if (a >= tilt_x_rad[n_tilt - 1]) {
            d_tab = tilt_y_rad[n_tilt - 1];
        } else {
            for (int i = 0; i < n_tilt - 1; ++i) {
                if (a <= tilt_x_rad[i + 1]) {
                    double t = (a - tilt_x_rad[i]) / (tilt_x_rad[i + 1] - tilt_x_rad[i]);
                    d_tab = tilt_y_rad[i] + t * (tilt_y_rad[i + 1] - tilt_y_rad[i]);
                    break;
                }
            }
        }
        return std::max(d_mu, d_tab);
    }

    double strength(double a, double vc) const {
        if (vc <= 0.0 || a <= kFlatTol) {
            return S0;
        }
        double ta = std::tan(a);
        if (ta <= 1e-12) {
            return S0;
        }
        double d = delta_rad(a);
        double R = S90 * (1.0 + 0.5 * kPi - a) * std::pow(vc, rate_exp) / (1.0 + std::tan(d) / ta);
        if (join_mode == 1) {
            return S0 + R;
        } else if (join_mode == 2) {
            return std::max(S0, R * (S0 / 86e3));
        }
        return std::max(S0, R);
    }
};

struct FreshBaseResult {
    double Fb = 0.0;
    double Mb = 0.0;     // moment about edge: int r * p(r) dr
    double cop = 0.0;    // Mb / Fb
    double wetted = 0.0; // wetted length along base
};

inline FreshBaseResult fresh_base(double e, double a, double W, double H, double S) {
    FreshBaseResult res;
    if (e <= 0.0 || W <= 0.0) return res;
    double sa = std::sin(a);
    if (a < kFlatTol || sa < 1e-12) {
        double p = std::min(H * e, S);
        res.Fb = p * W;
        res.Mb = 0.5 * p * W * W;
        res.cop = 0.5 * W;
        res.wetted = W;
        return res;
    }
    double w = std::min(W, e / sa);
    double zs = (H > 0.0) ? (S / H) : 1e30;
    double rs = std::clamp((e - zs) / sa, 0.0, w);
    double F1 = S * rs;
    double M1 = 0.5 * S * rs * rs;
    double dr = w - rs;
    double pa = H * (e - rs * sa);
    double pb = H * std::max(0.0, e - w * sa);
    double F2 = 0.5 * (pa + pb) * dr;
    double M2 = (dr / 6.0) * (pa * (2.0 * rs + w) + pb * (rs + 2.0 * w));
    res.Fb = F1 + F2;
    res.Mb = M1 + M2;
    res.cop = (res.Fb > 0.0) ? (res.Mb / res.Fb) : 0.0;
    res.wetted = w;
    return res;
}

struct FreshWallResult {
    double Fw = 0.0;
    double Mw = 0.0;     // moment about edge along sidewall: int r * p(r) dr
    double cop = 0.0;
    double wetted = 0.0;
};

inline FreshWallResult fresh_wall_nb(double e, double n_dot_nb, double sidewall, double H, double S0) {
    FreshWallResult res;
    if (e <= 0.0 || sidewall <= 0.0) return res;
    if (n_dot_nb < kFlatTol) {
        double p = std::min(H * e, S0);
        res.Fw = p * sidewall;
        res.Mw = 0.5 * p * sidewall * sidewall;
        res.cop = 0.5 * sidewall;
        res.wetted = sidewall;
        return res;
    }
    double l = std::min(sidewall, e / n_dot_nb);
    double zs = (H > 0.0) ? (S0 / H) : 1e30;
    double rs = std::clamp((e - zs) / n_dot_nb, 0.0, l);
    double F1 = S0 * rs;
    double M1 = 0.5 * S0 * rs * rs;
    double dr = l - rs;
    double pa = H * (e - rs * n_dot_nb);
    double pb = H * std::max(0.0, e - l * n_dot_nb);
    double F2 = 0.5 * (pa + pb) * dr;
    double M2 = (dr / 6.0) * (pa * (2.0 * rs + l) + pb * (rs + 2.0 * l));
    res.Fw = F1 + F2;
    res.Mw = M1 + M2;
    res.cop = (res.Fw > 0.0) ? (res.Mw / res.Fw) : 0.0;
    res.wetted = l;
    return res;
}

inline FreshWallResult fresh_wall(double e, double a, double sidewall, double H, double S0) {
    return fresh_wall_nb(e, std::cos(a), sidewall, H, S0);
}

inline double cutting_speed(double v_out, double v_sink, double a) {
    if (a <= kFlatTol) return 0.0;
    double ta = std::tan(a);
    double v_term = (v_sink < 0.0) ? (v_sink / ta) : 0.0;
    return std::max(0.0, v_out + v_term);
}

inline double traction_force(double Fb, double a, double v_t, double v_c, const SnowParams& snow) {
    if (Fb <= 0.0) return 0.0;
    double d = snow.delta_rad(a);
    double td = std::tan(d);
    double v_cut = std::min(v_c, std::max(0.0, v_t));
    return Fb * (snow.mu * std::tanh(v_t / kV0) + (td - snow.mu) * std::tanh(v_cut / kV0));
}

// Solve fresh-snow strip equilibrium (base only, wall unloaded): SPEC 4.2 + strip.json
inline void solve_strip(double edge_rad, double load_per_m, double v_cross, double width,
                        const SnowParams& snow, double& out_depth, double& out_side) {
    if (load_per_m <= 0.0) {
        out_depth = 0.0;
        out_side = 0.0;
        return;
    }
    double s = (edge_rad >= 0.0) ? 1.0 : -1.0;
    double a = std::abs(edge_rad);
    double vc = (v_cross > 0.0) ? v_cross : 0.0;
    double S = snow.strength(a, vc);
    double d = snow.delta_rad(a);
    double tfac = 0.0;
    if (vc > 0.0) {
        // Steady horizontal cutting: side = N tan(a + delta)
        tfac = std::tan(d);
    }
    double ca = std::cos(a);
    double sa = std::sin(a);
    double denom = ca - tfac * sa;
    if (denom <= 1e-12) {
        out_depth = 0.0;
        out_side = 0.0;
        return;
    }
    double Fb_req = load_per_m / denom;
    // Upper bound for bisection
    double lo = 0.0;
    double hi = std::max(1e-4, Fb_req / std::max(1.0, snow.S0 * width) * 2.0 + 0.01);
    while (fresh_base(hi, a, width, snow.H, S).Fb < Fb_req && hi < 1e4) {
        hi *= 2.0;
    }
    // Check if even at full plateau Fb_max < Fb_req (should not happen in physical range)
    for (int it = 0; it < 90; ++it) {
        double mid = 0.5 * (lo + hi);
        if (fresh_base(mid, a, width, snow.H, S).Fb < Fb_req) {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    out_depth = 0.5 * (lo + hi);
    double Fb = fresh_base(out_depth, a, width, snow.H, S).Fb;
    out_side = s * Fb * (sa + tfac * ca);
}

// Exact piecewise-linear 1-D trench profile z_max(y) supporting vertical jumps.
// Segments are disjoint, sorted by y0 < y1, with z >= 0. Outside segments z_max = 0.
struct LinearSeg {
    double y0;
    double y1;
    double z0;
    double z1;

    double eval(double y) const {
        double t = (y - y0) / (y1 - y0);
        return z0 + t * (z1 - z0);
    }
};

struct TrenchProfile1D {
    static constexpr int kCap = 12;
    LinearSeg segs[kCap];
    int n_segs = 0;

    TrenchProfile1D() : n_segs(0) {}

    double eval(double y) const {
        for (int i = 0; i < n_segs; ++i) {
            const auto& sg = segs[i];
            if (y < sg.y0) return 0.0;
            if (y <= sg.y1) return sg.eval(y);
        }
        return 0.0;
    }

    // Evaluate maximum z_max right around y (handles boundary jumps cleanly)
    double eval_edge(double y, double s) const {
        double yp = y + s * 1e-11;
        return eval(yp);
    }

    void clear() {
        n_segs = 0;
    }

    bool has_pressed_in(double a0, double a1) const {
        if (a1 <= a0 + 1e-15) return false;
        for (int i = 0; i < n_segs; ++i) {
            const auto& sg = segs[i];
            if (sg.y1 <= a0 + 1e-15) continue;
            if (sg.y0 >= a1 - 1e-15) break;
            if (sg.z0 > 1e-15 || sg.z1 > 1e-15) return true;
        }
        return false;
    }

    // Merge a linear segment [a0, a1] with depth z(a0)=za0, z(a1)=za1 into z_max = max(z_max, z_new).
    void stamp_segment(double a0, double a1, double za0, double za1) {
        if (a1 <= a0 + 1e-15) return;
        if (za0 <= 0.0 && za1 <= 0.0) return;

        // Clip segment to positive z portion
        if (za0 < 0.0) {
            double t = -za0 / (za1 - za0);
            a0 = a0 + t * (a1 - a0);
            za0 = 0.0;
        } else if (za1 < 0.0) {
            double t = za0 / (za0 - za1);
            a1 = a0 + t * (a1 - a0);
            za1 = 0.0;
        }
        if (a1 <= a0 + 1e-15) return;

        // Ultra-fast empty-profile path (zero scratch buffer overhead!)
        if (n_segs == 0) {
            segs[0] = {a0, a1, za0, za1};
            n_segs = 1;
            return;
        }

        auto z_new = [&](double y) {
            return za0 + (y - a0) * (za1 - za0) / (a1 - a0);
        };

        // Stack-allocated scratch buffers (zero heap allocations!)
        LinearSeg out[48];
        int n_out = 0;
        LinearSeg mid_old[20];
        int n_mid = 0;

        // 1. Copy segments strictly before a0
        int idx = 0;
        while (idx < n_segs && segs[idx].y1 <= a0 + 1e-15) {
            out[n_out++] = segs[idx++];
        }

        // 2. If the next segment starts before a0, split off its left part [y0, a0]
        while (idx < n_segs && segs[idx].y0 < a1 - 1e-15) {
            LinearSeg sg = segs[idx++];
            if (sg.y0 < a0 - 1e-15) {
                out[n_out++] = {sg.y0, a0, sg.z0, sg.eval(a0)};
                sg.z0 = sg.eval(a0);
                sg.y0 = a0;
            }
            if (sg.y1 > a1 + 1e-15) {
                LinearSeg right_part = {a1, sg.y1, sg.eval(a1), sg.z1};
                sg.z1 = sg.eval(a1);
                sg.y1 = a1;
                mid_old[n_mid++] = sg;
                segs[idx - 1] = right_part;
                --idx;
                break;
            }
            mid_old[n_mid++] = sg;
        }

        // 3. Process [a0, a1] against mid_old
        double cur = a0;
        auto push_piece = [&](double u, double v, double zu, double zv) {
            if (v <= u + 1e-12) return;
            if (zu <= 0.0 && zv <= 0.0) return;
            if (n_out > 0) {
                auto& prev = out[n_out - 1];
                if (std::abs(prev.y1 - u) <= 1e-11 && std::abs(prev.z1 - zu) <= 1e-9) {
                    double s1 = (prev.z1 - prev.z0) / (prev.y1 - prev.y0);
                    double s2 = (zv - zu) / (v - u);
                    double mid_err = std::abs(s1 - s2) * std::min(prev.y1 - prev.y0, v - u);
                    if (std::abs(s1 - s2) <= 1e-5 * (1.0 + std::abs(s1)) || mid_err < 1e-8) {
                        prev.y1 = v;
                        prev.z1 = zv;
                        return;
                    }
                }
            }
            if (n_out < 48) {
                out[n_out++] = {u, v, zu, zv};
            }
        };

        for (int mi = 0; mi < n_mid; ++mi) {
            const auto& sg = mid_old[mi];
            if (sg.y0 > cur + 1e-15) {
                push_piece(cur, sg.y0, z_new(cur), z_new(sg.y0));
                cur = sg.y0;
            }
            double u = sg.y0;
            double v = sg.y1;
            double d0 = z_new(u) - sg.z0;
            double d1 = z_new(v) - sg.z1;
            if ((d0 >= 0.0 && d1 >= 0.0)) {
                push_piece(u, v, z_new(u), z_new(v));
            } else if (d0 <= 0.0 && d1 <= 0.0) {
                push_piece(u, v, sg.z0, sg.z1);
            } else {
                double t = d0 / (d0 - d1);
                double yc = u + t * (v - u);
                double zc = z_new(yc);
                if (d0 > 0.0) {
                    push_piece(u, yc, z_new(u), zc);
                    push_piece(yc, v, zc, sg.z1);
                } else {
                    push_piece(u, yc, sg.z0, zc);
                    push_piece(yc, v, zc, z_new(v));
                }
            }
            cur = v;
        }
        if (a1 > cur + 1e-15) {
            push_piece(cur, a1, z_new(cur), z_new(a1));
        }

        // 4. Copy remaining segments after a1
        while (idx < n_segs) {
            const auto& sg = segs[idx++];
            push_piece(sg.y0, sg.y1, sg.z0, sg.z1);
        }
        // Keep segment count <= kCap by merging adjacent pairs with smallest area perturbation
        while (n_out > kCap) {
            int best_k = 0;
            double best_cost = 1e30;
            for (int k = 0; k + 1 < n_out; ++k) {
                const auto& a = out[k];
                const auto& b = out[k + 1];
                double gap = b.y0 - a.y1;
                if (gap > 1e-6) continue;
                double len = b.y1 - a.y0;
                double t_mid = (a.y1 - a.y0) / std::max(1e-15, len);
                double z_lin = a.z0 + t_mid * (b.z1 - a.z0);
                double err = (std::abs(a.z1 - z_lin) + std::abs(b.z0 - z_lin)) * len;
                if (err < best_cost) {
                    best_cost = err;
                    best_k = k;
                }
            }
            if (best_cost >= 1e29) {
                // Disjoint segments > kCap: merge smallest-length segment into neighbor
                best_k = 0;
                double min_len = 1e30;
                for (int k = 0; k + 1 < n_out; ++k) {
                    double len = out[k + 1].y1 - out[k].y0;
                    if (len < min_len) { min_len = len; best_k = k; }
                }
            }
            auto& a = out[best_k];
            const auto& b = out[best_k + 1];
            a.y1 = b.y1;
            a.z1 = b.z1;
            for (int k = best_k + 1; k + 1 < n_out; ++k) out[k] = out[k + 1];
            --n_out;
        }
        n_segs = n_out;
        for (int i = 0; i < n_out; ++i) segs[i] = out[i];
    }

    // Integrate base force & moment over [a0, a1] where base depth is linear (za0 -> za1)
    // and base distance from edge is linear (r0 -> r1), with dr/dy = inv_cos.
    // Also computes compaction work / fresh fraction if needed.
    void integrate_base(double a0, double a1, double za0, double za1,
                        double r0, double r1, double inv_cos,
                        double H, double S, double S0, double K,
                        double& out_F, double& out_M) const {
        out_F = 0.0;
        out_M = 0.0;
        if (a1 <= a0 + 1e-15) return;

        auto z_base = [&](double y) { return za0 + (y - a0) * (za1 - za0) / (a1 - a0); };
        auto r_base = [&](double y) { return r0 + (y - a0) * (r1 - r0) / (a1 - a0); };

        auto add_linear_p = [&](double u, double v, double pu, double pv) {
            double len = (v - u) * inv_cos;
            if (len <= 0.0) return;
            double ru = r_base(u);
            double rv = r_base(v);
            out_F += 0.5 * (pu + pv) * len;
            out_M += (len / 6.0) * (pu * (2.0 * ru + rv) + pv * (ru + 2.0 * rv));
        };

        auto eval_loading = [&](double u, double v, double zu, double zv) {
            if (v <= u + 1e-15) return;
            if (zu <= 0.0 && zv <= 0.0) return;
            if (zu < 0.0) {
                double t = -zu / (zv - zu);
                u = u + t * (v - u);
                zu = 0.0;
            } else if (zv < 0.0) {
                double t = zu / (zu - zv);
                v = u + t * (v - u);
                zv = 0.0;
            }
            double zs = (H > 0.0) ? (S / H) : 1e30;
            if (zu >= zs && zv >= zs) {
                add_linear_p(u, v, S, S);
            } else if (zu <= zs && zv <= zs) {
                add_linear_p(u, v, H * zu, H * zv);
            } else {
                double t = (zs - zu) / (zv - zu);
                double yc = u + t * (v - u);
                if (zu > zs) {
                    add_linear_p(u, yc, S, S);
                    add_linear_p(yc, v, S, H * zv);
                } else {
                    add_linear_p(u, yc, H * zu, S);
                    add_linear_p(yc, v, S, S);
                }
            }
        };

        auto eval_unloading_linear = [&](double u, double v, double qu, double qv) {
            if (v <= u + 1e-15) return;
            if (qu <= 0.0 && qv <= 0.0) return;
            if (qu >= 0.0 && qv >= 0.0) {
                add_linear_p(u, v, qu, qv);
            } else {
                double t = qu / (qu - qv);
                double yc = u + t * (v - u);
                if (qu > 0.0) {
                    add_linear_p(u, yc, qu, 0.0);
                } else {
                    add_linear_p(yc, v, 0.0, qv);
                }
            }
        };

        auto eval_unloading = [&](double u, double v, double zu, double zv, double mu, double mv) {
            if (v <= u + 1e-15) return;
            if (zu <= 0.0 && zv <= 0.0) return;
            if (zu < 0.0) {
                double t = -zu / (zv - zu);
                double yc = u + t * (v - u);
                mu = mu + t * (mv - mu);
                u = yc;
                zu = 0.0;
            } else if (zv < 0.0) {
                double t = zu / (zu - zv);
                double yc = u + t * (v - u);
                mv = mu + t * (mv - mu);
                v = yc;
                zv = 0.0;
            }
            double zs0 = (H > 0.0) ? (S0 / H) : 1e30;
            if (mu >= zs0 && mv >= zs0) {
                eval_unloading_linear(u, v, S0 - K * (mu - zu), S0 - K * (mv - zv));
            } else if (mu <= zs0 && mv <= zs0) {
                eval_unloading_linear(u, v, H * mu - K * (mu - zu), H * mv - K * (mv - zv));
            } else {
                double t = (zs0 - mu) / (mv - mu);
                double yc = u + t * (v - u);
                double zc = zu + t * (zv - zu);
                if (mu > zs0) {
                    eval_unloading_linear(u, yc, S0 - K * (mu - zu), S0 - K * (zs0 - zc));
                    eval_unloading_linear(yc, v, S0 - K * (zs0 - zc), H * mv - K * (mv - zv));
                } else {
                    eval_unloading_linear(u, yc, H * mu - K * (mu - zu), S0 - K * (zs0 - zc));
                    eval_unloading_linear(yc, v, S0 - K * (zs0 - zc), S0 - K * (mv - zv));
                }
            }
        };

        // Walk existing segments overlapping [a0, a1]
        double cur = a0;
        for (int si = 0; si < n_segs; ++si) {
            const auto& sg = segs[si];
            if (sg.y1 <= a0 + 1e-15) continue;
            if (sg.y0 >= a1 - 1e-15) break;
            double u = std::max(a0, sg.y0);
            double v = std::min(a1, sg.y1);
            if (u > cur + 1e-15) {
                eval_loading(cur, u, z_base(cur), z_base(u));
            }
            double zu = z_base(u), zv = z_base(v);
            double mu = sg.eval(u), mv = sg.eval(v);
            double d0 = zu - mu;
            double d1 = zv - mv;
            constexpr double kEps = -1e-14;
            if (d0 >= kEps && d1 >= kEps) {
                eval_loading(u, v, zu, zv);
            } else if (d0 <= 0.0 && d1 <= 0.0) {
                eval_unloading(u, v, zu, zv, mu, mv);
            } else {
                double t = d0 / (d0 - d1);
                double yc = u + t * (v - u);
                double zc = zu + t * (zv - zu);
                if (d0 > 0.0) {
                    eval_loading(u, yc, zu, zc);
                    eval_unloading(yc, v, zc, zv, zc, mv);
                } else {
                    eval_unloading(u, yc, zu, zc, mu, zc);
                    eval_loading(yc, v, zc, zv);
                }
            }
            cur = v;
        }
        if (a1 > cur + 1e-15) {
            eval_loading(cur, a1, z_base(cur), z_base(a1));
        }
    }
};

// Integrate base normal force and moment over a single sub-interval [ra, rb]
// where base depth z(r) is linear (za -> zb) and remembered trench depth z_max(r) is linear (ma -> mb).
inline void integrate_piece_r(double ra, double rb, double za, double zb, double ma, double mb,
                              double H, double S, double S0, double K,
                              double& out_F, double& out_M) {
    if (rb <= ra + 1e-15) return;
    auto add_lin = [&](double u, double v, double pu, double pv) {
        double len = v - u;
        if (len <= 0.0) return;
        out_F += 0.5 * (pu + pv) * len;
        out_M += (len / 6.0) * (pu * (2.0 * u + v) + pv * (u + 2.0 * v));
    };
    auto eval_load = [&](double u, double v, double zu, double zv) {
        if (v <= u + 1e-15 || (zu <= 0.0 && zv <= 0.0)) return;
        if (zu < 0.0) {
            double t = -zu / (zv - zu);
            u += t * (v - u);
            zu = 0.0;
        } else if (zv < 0.0) {
            double t = zu / (zu - zv);
            v = u + t * (v - u);
            zv = 0.0;
        }
        double zs = (H > 0.0) ? (S / H) : 1e30;
        if (zu >= zs && zv >= zs) {
            add_lin(u, v, S, S);
        } else if (zu <= zs && zv <= zs) {
            add_lin(u, v, H * zu, H * zv);
        } else {
            double t = (zs - zu) / (zv - zu);
            double rc = u + t * (v - u);
            if (zu > zs) {
                add_lin(u, rc, S, S);
                add_lin(rc, v, S, H * zv);
            } else {
                add_lin(u, rc, H * zu, S);
                add_lin(rc, v, S, S);
            }
        }
    };
    auto eval_un_lin = [&](double u, double v, double qu, double qv) {
        if (v <= u + 1e-15 || (qu <= 0.0 && qv <= 0.0)) return;
        if (qu >= 0.0 && qv >= 0.0) {
            add_lin(u, v, qu, qv);
        } else {
            double t = qu / (qu - qv);
            double rc = u + t * (v - u);
            if (qu > 0.0) add_lin(u, rc, qu, 0.0);
            else add_lin(rc, v, 0.0, qv);
        }
    };
    auto eval_un = [&](double u, double v, double zu, double zv, double mu, double mv) {
        if (v <= u + 1e-15 || (zu <= 0.0 && zv <= 0.0)) return;
        if (zu < 0.0) {
            double t = -zu / (zv - zu);
            mu += t * (mv - mu);
            u += t * (v - u);
            zu = 0.0;
        } else if (zv < 0.0) {
            double t = zu / (zu - zv);
            mv = mu + t * (mv - mu);
            v = u + t * (v - u);
            zv = 0.0;
        }
        double zs0 = (H > 0.0) ? (S0 / H) : 1e30;
        if (mu >= zs0 && mv >= zs0) {
            eval_un_lin(u, v, S0 - K * (mu - zu), S0 - K * (mv - zv));
        } else if (mu <= zs0 && mv <= zs0) {
            eval_un_lin(u, v, H * mu - K * (mu - zu), H * mv - K * (mv - zv));
        } else {
            double t = (zs0 - mu) / (mv - mu);
            double rc = u + t * (v - u);
            double zc = zu + t * (zv - zu);
            if (mu > zs0) {
                eval_un_lin(u, rc, S0 - K * (mu - zu), S0 - K * (zs0 - zc));
                eval_un_lin(rc, v, S0 - K * (zs0 - zc), H * mv - K * (mv - zv));
            } else {
                eval_un_lin(u, rc, H * mu - K * (mu - zu), S0 - K * (zs0 - zc));
                eval_un_lin(rc, v, S0 - K * (zs0 - zc), S0 - K * (mv - zv));
            }
        }
    };

    if (ma <= 0.0 && mb <= 0.0) {
        eval_load(ra, rb, za, zb);
        return;
    }
    double d0 = za - ma;
    double d1 = zb - mb;
    constexpr double kEps = -1e-14;
    if (d0 >= kEps && d1 >= kEps) {
        eval_load(ra, rb, za, zb);
    } else if (d0 <= 0.0 && d1 <= 0.0) {
        eval_un(ra, rb, za, zb, ma, mb);
    } else {
        double t = d0 / (d0 - d1);
        double rc = ra + t * (rb - ra);
        double zc = za + t * (zb - za);
        if (d0 > 0.0) {
            eval_load(ra, rc, za, zc);
            eval_un(rc, rb, zc, zb, zc, mb);
        } else {
            eval_un(ra, rc, za, zc, ma, zc);
            eval_load(rc, rb, zc, zb);
        }
    }
}

struct WallMemory {
    bool active = false;
    bool in_air = false;
    double Y_out = 0.0;
    double e = 0.0;
};

// Exact (untruncated) 1-D piecewise-linear trench profile for strip_path and steady-state sweeps.
struct ExactTrench1D {
    std::vector<LinearSeg> segs;

    double eval(double y) const {
        for (const auto& sg : segs) {
            if (y < sg.y0) return 0.0;
            if (y <= sg.y1) return sg.eval(y);
        }
        return 0.0;
    }

    double eval_edge(double y, double s) const {
        return eval(y + s * 1e-11);
    }

    bool has_pressed_in(double a0, double a1) const {
        if (a1 <= a0 + 1e-15) return false;
        for (const auto& sg : segs) {
            if (sg.y1 <= a0 + 1e-15) continue;
            if (sg.y0 >= a1 - 1e-15) break;
            if (sg.z0 > 1e-15 || sg.z1 > 1e-15) return true;
        }
        return false;
    }

    void clear() { segs.clear(); }

    void stamp_segment(double a0, double a1, double za0, double za1) {
        if (a1 <= a0 + 1e-15) return;
        if (za0 <= 0.0 && za1 <= 0.0) return;
        if (za0 < 0.0) {
            double t = -za0 / (za1 - za0);
            a0 = a0 + t * (a1 - a0);
            za0 = 0.0;
        } else if (za1 < 0.0) {
            double t = za0 / (za0 - za1);
            a1 = a0 + t * (a1 - a0);
            za1 = 0.0;
        }
        if (a1 <= a0 + 1e-15) return;

        auto z_new = [&](double y) {
            return za0 + (y - a0) * (za1 - za0) / (a1 - a0);
        };

        // Fast stack-buffered path avoids heap allocations on every strip!
        if (segs.size() < 96) {
            LinearSeg out[256];
            int n_out = 0;
            LinearSeg mid_old[128];
            int n_mid = 0;
            size_t idx = 0;
            while (idx < segs.size() && segs[idx].y1 <= a0 + 1e-15) {
                out[n_out++] = segs[idx++];
            }
            while (idx < segs.size() && segs[idx].y0 < a1 - 1e-15) {
                LinearSeg sg = segs[idx++];
                if (sg.y0 < a0 - 1e-15) {
                    out[n_out++] = {sg.y0, a0, sg.z0, sg.eval(a0)};
                    sg.z0 = sg.eval(a0);
                    sg.y0 = a0;
                }
                if (sg.y1 > a1 + 1e-15) {
                    LinearSeg right_part = {a1, sg.y1, sg.eval(a1), sg.z1};
                    sg.z1 = sg.eval(a1);
                    sg.y1 = a1;
                    mid_old[n_mid++] = sg;
                    segs[idx - 1] = right_part;
                    --idx;
                    break;
                }
                mid_old[n_mid++] = sg;
            }
            double cur = a0;
            auto push_p = [&](double u, double v, double zu, double zv) {
                if (v <= u + 1e-13) return;
                if (zu <= 0.0 && zv <= 0.0) return;
                if (n_out > 0) {
                    auto& prev = out[n_out - 1];
                    if (std::abs(prev.y1 - u) <= 1e-12 && std::abs(prev.z1 - zu) <= 1e-11) {
                        double s1 = (prev.z1 - prev.z0) / (prev.y1 - prev.y0);
                        double s2 = (zv - zu) / (v - u);
                        if (std::abs(s1 - s2) <= 1e-7 * (1.0 + std::abs(s1))) {
                            prev.y1 = v;
                            prev.z1 = zv;
                            return;
                        }
                    }
                }
                if (n_out < 256) out[n_out++] = {u, v, zu, zv};
            };
            for (int mi = 0; mi < n_mid; ++mi) {
                const auto& sg = mid_old[mi];
                if (sg.y0 > cur + 1e-15) {
                    push_p(cur, sg.y0, z_new(cur), z_new(sg.y0));
                    cur = sg.y0;
                }
                double u = sg.y0, v = sg.y1;
                double d0 = z_new(u) - sg.z0, d1 = z_new(v) - sg.z1;
                if (d0 >= 0.0 && d1 >= 0.0) push_p(u, v, z_new(u), z_new(v));
                else if (d0 <= 0.0 && d1 <= 0.0) push_p(u, v, sg.z0, sg.z1);
                else {
                    double t = d0 / (d0 - d1);
                    double yc = u + t * (v - u), zc = z_new(yc);
                    if (d0 > 0.0) { push_p(u, yc, z_new(u), zc); push_p(yc, v, zc, sg.z1); }
                    else { push_p(u, yc, sg.z0, zc); push_p(yc, v, zc, z_new(v)); }
                }
                cur = v;
            }
            if (a1 > cur + 1e-15) push_p(cur, a1, z_new(cur), z_new(a1));
            while (idx < segs.size()) {
                const auto& sg = segs[idx++];
                push_p(sg.y0, sg.y1, sg.z0, sg.z1);
            }
            segs.assign(out, out + n_out);
            return;
        }

        std::vector<LinearSeg> out;
        out.reserve(segs.size() + 4);
        std::vector<LinearSeg> mid_old;

        size_t idx = 0;
        while (idx < segs.size() && segs[idx].y1 <= a0 + 1e-15) {
            out.push_back(segs[idx++]);
        }
        while (idx < segs.size() && segs[idx].y0 < a1 - 1e-15) {
            LinearSeg sg = segs[idx++];
            if (sg.y0 < a0 - 1e-15) {
                out.push_back({sg.y0, a0, sg.z0, sg.eval(a0)});
                sg.z0 = sg.eval(a0);
                sg.y0 = a0;
            }
            if (sg.y1 > a1 + 1e-15) {
                LinearSeg right_part = {a1, sg.y1, sg.eval(a1), sg.z1};
                sg.z1 = sg.eval(a1);
                sg.y1 = a1;
                mid_old.push_back(sg);
                segs[idx - 1] = right_part;
                --idx;
                break;
            }
            mid_old.push_back(sg);
        }

        double cur = a0;
        auto push_piece = [&](double u, double v, double zu, double zv) {
            if (v <= u + 1e-13) return;
            if (zu <= 0.0 && zv <= 0.0) return;
            if (!out.empty()) {
                auto& prev = out.back();
                if (std::abs(prev.y1 - u) <= 1e-12 && std::abs(prev.z1 - zu) <= 1e-11) {
                    double s1 = (prev.z1 - prev.z0) / (prev.y1 - prev.y0);
                    double s2 = (zv - zu) / (v - u);
                    if (std::abs(s1 - s2) <= 1e-7 * (1.0 + std::abs(s1))) {
                        prev.y1 = v;
                        prev.z1 = zv;
                        return;
                    }
                }
            }
            out.push_back({u, v, zu, zv});
        };

        for (const auto& sg : mid_old) {
            if (sg.y0 > cur + 1e-15) {
                push_piece(cur, sg.y0, z_new(cur), z_new(sg.y0));
                cur = sg.y0;
            }
            double u = sg.y0, v = sg.y1;
            double d0 = z_new(u) - sg.z0, d1 = z_new(v) - sg.z1;
            if (d0 >= 0.0 && d1 >= 0.0) {
                push_piece(u, v, z_new(u), z_new(v));
            } else if (d0 <= 0.0 && d1 <= 0.0) {
                push_piece(u, v, sg.z0, sg.z1);
            } else {
                double t = d0 / (d0 - d1);
                double yc = u + t * (v - u);
                double zc = z_new(yc);
                if (d0 > 0.0) {
                    push_piece(u, yc, z_new(u), zc);
                    push_piece(yc, v, zc, sg.z1);
                } else {
                    push_piece(u, yc, sg.z0, zc);
                    push_piece(yc, v, zc, z_new(v));
                }
            }
            cur = v;
        }
        if (a1 > cur + 1e-15) push_piece(cur, a1, z_new(cur), z_new(a1));
        while (idx < segs.size()) {
            const auto& sg = segs[idx++];
            push_piece(sg.y0, sg.y1, sg.z0, sg.z1);
        }
        segs.swap(out);
    }

    void integrate_base(double a0, double a1, double za0, double za1,
                        double r0, double r1, double inv_cos,
                        double H, double S, double S0, double K,
                        double& out_F, double& out_M) const {
        out_F = 0.0;
        out_M = 0.0;
        if (a1 <= a0 + 1e-15) return;

        auto z_base = [&](double y) { return za0 + (y - a0) * (za1 - za0) / (a1 - a0); };
        auto r_base = [&](double y) { return r0 + (y - a0) * (r1 - r0) / (a1 - a0); };
        auto add_linear_p = [&](double u, double v, double pu, double pv) {
            double len = (v - u) * inv_cos;
            if (len <= 0.0) return;
            double ru = r_base(u), rv = r_base(v);
            out_F += 0.5 * (pu + pv) * len;
            out_M += (len / 6.0) * (pu * (2.0 * ru + rv) + pv * (ru + 2.0 * rv));
        };
        auto eval_loading = [&](double u, double v, double zu, double zv) {
            if (v <= u + 1e-15 || (zu <= 0.0 && zv <= 0.0)) return;
            if (zu < 0.0) { double t = -zu / (zv - zu); u += t * (v - u); zu = 0.0; }
            else if (zv < 0.0) { double t = zu / (zu - zv); v = u + t * (v - u); zv = 0.0; }
            double zs = (H > 0.0) ? (S / H) : 1e30;
            if (zu >= zs && zv >= zs) add_linear_p(u, v, S, S);
            else if (zu <= zs && zv <= zs) add_linear_p(u, v, H * zu, H * zv);
            else {
                double t = (zs - zu) / (zv - zu);
                double yc = u + t * (v - u);
                if (zu > zs) { add_linear_p(u, yc, S, S); add_linear_p(yc, v, S, H * zv); }
                else { add_linear_p(u, yc, H * zu, S); add_linear_p(yc, v, S, S); }
            }
        };
        auto eval_unloading_linear = [&](double u, double v, double qu, double qv) {
            if (v <= u + 1e-15 || (qu <= 0.0 && qv <= 0.0)) return;
            if (qu >= 0.0 && qv >= 0.0) add_linear_p(u, v, qu, qv);
            else {
                double t = qu / (qu - qv);
                double yc = u + t * (v - u);
                if (qu > 0.0) add_linear_p(u, yc, qu, 0.0);
                else add_linear_p(yc, v, 0.0, qv);
            }
        };
        auto eval_unloading = [&](double u, double v, double zu, double zv, double mu, double mv) {
            if (v <= u + 1e-15 || (zu <= 0.0 && zv <= 0.0)) return;
            if (zu < 0.0) { double t = -zu / (zv - zu); mu += t * (mv - mu); u += t * (v - u); zu = 0.0; }
            else if (zv < 0.0) { double t = zu / (zu - zv); mv = mu + t * (mv - mu); v = u + t * (v - u); zv = 0.0; }
            double zs0 = (H > 0.0) ? (S0 / H) : 1e30;
            if (mu >= zs0 && mv >= zs0) eval_unloading_linear(u, v, S0 - K * (mu - zu), S0 - K * (mv - zv));
            else if (mu <= zs0 && mv <= zs0) eval_unloading_linear(u, v, H * mu - K * (mu - zu), H * mv - K * (mv - zv));
            else {
                double t = (zs0 - mu) / (mv - mu);
                double yc = u + t * (v - u), zc = zu + t * (zv - zu);
                if (mu > zs0) {
                    eval_unloading_linear(u, yc, S0 - K * (mu - zu), S0 - K * (zs0 - zc));
                    eval_unloading_linear(yc, v, S0 - K * (zs0 - zc), H * mv - K * (mv - zv));
                } else {
                    eval_unloading_linear(u, yc, H * mu - K * (mu - zu), S0 - K * (zs0 - zc));
                    eval_unloading_linear(yc, v, S0 - K * (zs0 - zc), S0 - K * (mv - zv));
                }
            }
        };

        double cur = a0;
        for (const auto& sg : segs) {
            if (sg.y1 <= a0 + 1e-15) continue;
            if (sg.y0 >= a1 - 1e-15) break;
            double u = std::max(a0, sg.y0), v = std::min(a1, sg.y1);
            if (u > cur + 1e-15) eval_loading(cur, u, z_base(cur), z_base(u));
            double zu = z_base(u), zv = z_base(v), mu = sg.eval(u), mv = sg.eval(v);
            double d0 = zu - mu, d1 = zv - mv;
            constexpr double kEps = -1e-14;
            if (d0 >= kEps && d1 >= kEps) eval_loading(u, v, zu, zv);
            else if (d0 <= 0.0 && d1 <= 0.0) eval_unloading(u, v, zu, zv, mu, mv);
            else {
                double t = d0 / (d0 - d1);
                double yc = u + t * (v - u), zc = zu + t * (zv - zu);
                if (d0 > 0.0) { eval_loading(u, yc, zu, zc); eval_unloading(yc, v, zc, zv, zc, mv); }
                else { eval_unloading(u, yc, zu, zc, mu, zc); eval_loading(yc, v, zc, zv); }
            }
            cur = v;
        }
        if (a1 > cur + 1e-15) eval_loading(cur, a1, z_base(cur), z_base(a1));
    }
};

// ============================================================================
// Per-depth Wall Memory y_in(z) (SPEC 4.3, Snow Law 2.3)
// Stores disjoint sorted depth intervals [z0, z1] (0 <= z0 < z1) with linear
// minimum outward coordinate y_in(z) from y0 to y1. Outside stored intervals,
// the snow has never been touched by this wall (fresh snow: gap = 0).
// ============================================================================
struct WallSeg {
    double z0;
    double z1;
    double y0;
    double y1;

    double eval(double z) const {
        double t = (z - z0) / (z1 - z0);
        return y0 + t * (y1 - y0);
    }
};

// Integrate wall pressure p(z) over depth sub-interval [za, zb] (0 <= za < zb <= e)
// where wall position y(z) is linear (ya -> yb) and remembered y_in(z) is linear (ma -> mb)
// (set has_mem=false for fresh snow). Returns force int p dr and moment int r p dr
// with r(z) = (e - z) / n_dot_nb, dr = dz / n_dot_nb.
inline void integrate_wall_piece_z(double za, double zb, double e, double inv_nb,
                                   double ya, double yb, bool has_mem, double ma, double mb,
                                   double cos_a, double H, double S0, double K,
                                   double& out_F, double& out_M) {
    if (zb <= za + 1e-15) return;
    auto add_lin_p = [&](double u, double v, double pu, double pv) {
        double len = (v - u) * inv_nb;
        if (len <= 0.0) return;
        double ru = (e - u) * inv_nb;
        double rv = (e - v) * inv_nb;
        out_F += 0.5 * (pu + pv) * len;
        out_M += (len / 6.0) * (pu * (2.0 * ru + rv) + pv * (ru + 2.0 * rv));
    };
    auto eval_fresh = [&](double u, double v) {
        if (v <= u + 1e-15) return;
        double zs = (H > 0.0) ? (S0 / H) : 1e30;
        if (u >= zs) {
            add_lin_p(u, v, S0, S0);
        } else if (v <= zs) {
            add_lin_p(u, v, H * u, H * v);
        } else {
            add_lin_p(u, zs, H * u, S0);
            add_lin_p(zs, v, S0, S0);
        }
    };
    auto eval_un_lin = [&](double u, double v, double qu, double qv) {
        if (v <= u + 1e-15 || (qu <= 0.0 && qv <= 0.0)) return;
        if (qu >= 0.0 && qv >= 0.0) {
            add_lin_p(u, v, qu, qv);
        } else {
            double t = qu / (qu - qv);
            double zc = u + t * (v - u);
            if (qu > 0.0) add_lin_p(u, zc, qu, 0.0);
            else add_lin_p(zc, v, 0.0, qv);
        }
    };
    auto eval_gap = [&](double u, double v, double gu, double gv) {
        if (v <= u + 1e-15) return;
        double zs = (H > 0.0) ? (S0 / H) : 1e30;
        if (u >= zs) {
            eval_un_lin(u, v, S0 - K * gu, S0 - K * gv);
        } else if (v <= zs) {
            eval_un_lin(u, v, H * u - K * gu, H * v - K * gv);
        } else {
            double t = (zs - u) / (v - u);
            double gc = gu + t * (gv - gu);
            eval_un_lin(u, zs, H * u - K * gu, S0 - K * gc);
            eval_un_lin(zs, v, S0 - K * gc, S0 - K * gv);
        }
    };

    if (!has_mem) {
        eval_fresh(za, zb);
        return;
    }
    double d0 = ya - ma;
    double d1 = yb - mb;
    constexpr double kEps = 1e-14;
    if (d0 <= kEps && d1 <= kEps) {
        eval_fresh(za, zb);
    } else if (d0 >= 0.0 && d1 >= 0.0) {
        eval_gap(za, zb, d0 * cos_a, d1 * cos_a);
    } else {
        double t = d0 / (d0 - d1);
        double zc = za + t * (zb - za);
        if (d0 <= 0.0) {
            eval_fresh(za, zc);
            eval_gap(zc, zb, 0.0, d1 * cos_a);
        } else {
            eval_gap(za, zc, d0 * cos_a, 0.0);
            eval_fresh(zc, zb);
        }
    }
}

// Fixed-capacity stack-allocated per-depth wall profile y_in(z) for WorldTrench nodes.
struct WallProfile1D {
    static constexpr int kCap = 12;
    WallSeg segs[kCap];
    int n_segs = 0;

    WallProfile1D() : n_segs(0) {}

    void clear() { n_segs = 0; }
    bool empty() const { return n_segs == 0; }

    bool eval(double z, double& y_out) const {
        for (int i = 0; i < n_segs; ++i) {
            const auto& sg = segs[i];
            if (z < sg.z0) return false;
            if (z <= sg.z1) { y_out = sg.eval(z); return true; }
        }
        return false;
    }

    // Stamp segment (za, ya) -> (zb, yb) into y_in(z) = min(y_in(z), y_new(z)) for z >= 0.
    void stamp_segment(double za, double zb, double ya, double yb) {
        if (za > zb) { std::swap(za, zb); std::swap(ya, yb); }
        if (zb <= 1e-15) return;
        if (za < 0.0) {
            double t = -za / (zb - za);
            ya = ya + t * (yb - ya);
            za = 0.0;
        }
        if (zb <= za + 1e-15) return;

        // Ultra-fast empty-profile path (zero scratch buffer overhead!)
        if (n_segs == 0) {
            segs[0] = {za, zb, ya, yb};
            n_segs = 1;
            return;
        }

        auto y_new = [&](double z) { return ya + (z - za) * (yb - ya) / (zb - za); };

        WallSeg out[48];
        int n_out = 0;
        WallSeg mid_old[20];
        int n_mid = 0;

        int idx = 0;
        while (idx < n_segs && segs[idx].z1 <= za + 1e-15) {
            out[n_out++] = segs[idx++];
        }
        while (idx < n_segs && segs[idx].z0 < zb - 1e-15) {
            WallSeg sg = segs[idx++];
            if (sg.z0 < za - 1e-15) {
                out[n_out++] = {sg.z0, za, sg.y0, sg.eval(za)};
                sg.y0 = sg.eval(za);
                sg.z0 = za;
            }
            if (sg.z1 > zb + 1e-15) {
                WallSeg right_part = {zb, sg.z1, sg.eval(zb), sg.y1};
                sg.y1 = sg.eval(zb);
                sg.z1 = zb;
                mid_old[n_mid++] = sg;
                segs[idx - 1] = right_part;
                --idx;
                break;
            }
            mid_old[n_mid++] = sg;
        }

        double cur = za;
        auto push_piece = [&](double u, double v, double yu, double yv) {
            if (v <= u + 1e-12) return;
            if (n_out > 0) {
                auto& prev = out[n_out - 1];
                if (std::abs(prev.z1 - u) <= 1e-11 && std::abs(prev.y1 - yu) <= 1e-9) {
                    double s1 = (prev.y1 - prev.y0) / (prev.z1 - prev.z0);
                    double s2 = (yv - yu) / (v - u);
                    double mid_err = std::abs(s1 - s2) * std::min(prev.z1 - prev.z0, v - u);
                    if (std::abs(s1 - s2) <= 1e-5 * (1.0 + std::abs(s1)) || mid_err < 1e-8) {
                        prev.z1 = v;
                        prev.y1 = yv;
                        return;
                    }
                }
            }
            if (n_out < 48) out[n_out++] = {u, v, yu, yv};
        };

        for (int mi = 0; mi < n_mid; ++mi) {
            const auto& sg = mid_old[mi];
            if (sg.z0 > cur + 1e-15) {
                push_piece(cur, sg.z0, y_new(cur), y_new(sg.z0));
                cur = sg.z0;
            }
            double u = sg.z0, v = sg.z1;
            // Taking MINIMUM y_in(z)
            double d0 = y_new(u) - sg.y0;
            double d1 = y_new(v) - sg.y1;
            if (d0 <= 0.0 && d1 <= 0.0) {
                push_piece(u, v, y_new(u), y_new(v));
            } else if (d0 >= 0.0 && d1 >= 0.0) {
                push_piece(u, v, sg.y0, sg.y1);
            } else {
                double t = d0 / (d0 - d1);
                double zc = u + t * (v - u);
                double yc = y_new(zc);
                if (d0 < 0.0) {
                    push_piece(u, zc, y_new(u), yc);
                    push_piece(zc, v, yc, sg.y1);
                } else {
                    push_piece(u, zc, sg.y0, yc);
                    push_piece(zc, v, yc, y_new(v));
                }
            }
            cur = v;
        }
        if (zb > cur + 1e-15) {
            push_piece(cur, zb, y_new(cur), y_new(zb));
        }
        while (idx < n_segs) {
            const auto& sg = segs[idx++];
            push_piece(sg.z0, sg.z1, sg.y0, sg.y1);
        }
        while (n_out > kCap) {
            int best_k = 0;
            double best_cost = 1e30;
            for (int k = 0; k + 1 < n_out; ++k) {
                const auto& a = out[k];
                const auto& b = out[k + 1];
                if (b.z0 - a.z1 > 1e-6) continue;
                double len = b.z1 - a.z0;
                double t_mid = (a.z1 - a.z0) / std::max(1e-15, len);
                double y_lin = a.y0 + t_mid * (b.y1 - a.y0);
                double err = (std::abs(a.y1 - y_lin) + std::abs(b.y0 - y_lin)) * len;
                if (err < best_cost) { best_cost = err; best_k = k; }
            }
            if (best_cost >= 1e29) {
                best_k = 0;
                double min_len = 1e30;
                for (int k = 0; k + 1 < n_out; ++k) {
                    double len = out[k + 1].z1 - out[k].z0;
                    if (len < min_len) { min_len = len; best_k = k; }
                }
            }
            out[best_k].z1 = out[best_k + 1].z1;
            out[best_k].y1 = out[best_k + 1].y1;
            for (int k = best_k + 1; k + 1 < n_out; ++k) out[k] = out[k + 1];
            --n_out;
        }
        n_segs = n_out;
        for (int i = 0; i < n_out; ++i) segs[i] = out[i];
    }

    void integrate_wall(double e, double n_dot_nb, double sidewall, double Y_out,
                        double tan_eff, double cos_a, double H, double S0, double K,
                        double& out_F, double& out_M) const {
        out_F = 0.0;
        out_M = 0.0;
        if (e <= 0.0 || sidewall <= 0.0) return;
        if (n_dot_nb < kFlatTol) {
            double ym = 0.0;
            double p = std::min(H * e, S0);
            if (eval(e, ym) && Y_out > ym) {
                p = std::max(0.0, p - K * (Y_out - ym) * cos_a);
            }
            out_F = p * sidewall;
            out_M = 0.5 * p * sidewall * sidewall;
            return;
        }
        double inv_nb = 1.0 / n_dot_nb;
        double l = std::min(sidewall, e * inv_nb);
        double z_top = std::max(0.0, e - l * n_dot_nb);
        auto y_wall = [&](double z) { return Y_out - (e - z) * tan_eff; };

        double cur = z_top;
        for (int si = 0; si < n_segs; ++si) {
            const auto& sg = segs[si];
            if (sg.z1 <= z_top + 1e-15) continue;
            if (sg.z0 >= e - 1e-15) break;
            double u = std::max(z_top, sg.z0);
            double v = std::min(e, sg.z1);
            if (u > cur + 1e-15) {
                integrate_wall_piece_z(cur, u, e, inv_nb, y_wall(cur), y_wall(u), false, 0.0, 0.0,
                                       cos_a, H, S0, K, out_F, out_M);
            }
            integrate_wall_piece_z(u, v, e, inv_nb, y_wall(u), y_wall(v), true, sg.eval(u), sg.eval(v),
                                   cos_a, H, S0, K, out_F, out_M);
            cur = v;
        }
        if (e > cur + 1e-15) {
            integrate_wall_piece_z(cur, e, e, inv_nb, y_wall(cur), y_wall(e), false, 0.0, 0.0,
                                   cos_a, H, S0, K, out_F, out_M);
        }
    }
};

// Untruncated exact per-depth wall profile y_in(z) for StripTrench1D and steady-state sweeps.
struct ExactWall1D {
    std::vector<WallSeg> segs;
    bool in_air = false;

    void clear() { segs.clear(); }
    bool empty() const { return segs.empty(); }

    bool eval(double z, double& y_out) const {
        for (const auto& sg : segs) {
            if (z < sg.z0) return false;
            if (z <= sg.z1) { y_out = sg.eval(z); return true; }
        }
        return false;
    }

    void stamp_segment(double za, double zb, double ya, double yb) {
        if (za > zb) { std::swap(za, zb); std::swap(ya, yb); }
        if (zb <= 1e-15) return;
        if (za < 0.0) {
            double t = -za / (zb - za);
            ya = ya + t * (yb - ya);
            za = 0.0;
        }
        if (zb <= za + 1e-15) return;

        auto y_new = [&](double z) { return ya + (z - za) * (yb - ya) / (zb - za); };

        if (segs.size() < 96) {
            WallSeg out[256];
            int n_out = 0;
            WallSeg mid_old[128];
            int n_mid = 0;
            size_t idx = 0;
            while (idx < segs.size() && segs[idx].z1 <= za + 1e-15) out[n_out++] = segs[idx++];
            while (idx < segs.size() && segs[idx].z0 < zb - 1e-15) {
                WallSeg sg = segs[idx++];
                if (sg.z0 < za - 1e-15) {
                    out[n_out++] = {sg.z0, za, sg.y0, sg.eval(za)};
                    sg.y0 = sg.eval(za);
                    sg.z0 = za;
                }
                if (sg.z1 > zb + 1e-15) {
                    WallSeg right_part = {zb, sg.z1, sg.eval(zb), sg.y1};
                    sg.y1 = sg.eval(zb);
                    sg.z1 = zb;
                    mid_old[n_mid++] = sg;
                    segs[idx - 1] = right_part;
                    --idx;
                    break;
                }
                mid_old[n_mid++] = sg;
            }
            double cur = za;
            auto push_p = [&](double u, double v, double yu, double yv) {
                if (v <= u + 1e-13) return;
                if (n_out > 0) {
                    auto& prev = out[n_out - 1];
                    if (std::abs(prev.z1 - u) <= 1e-12 && std::abs(prev.y1 - yu) <= 1e-11) {
                        double s1 = (prev.y1 - prev.y0) / (prev.z1 - prev.z0);
                        double s2 = (yv - yu) / (v - u);
                        if (std::abs(s1 - s2) <= 1e-7 * (1.0 + std::abs(s1))) {
                            prev.z1 = v;
                            prev.y1 = yv;
                            return;
                        }
                    }
                }
                if (n_out < 256) out[n_out++] = {u, v, yu, yv};
            };
            for (int mi = 0; mi < n_mid; ++mi) {
                const auto& sg = mid_old[mi];
                if (sg.z0 > cur + 1e-15) { push_p(cur, sg.z0, y_new(cur), y_new(sg.z0)); cur = sg.z0; }
                double u = sg.z0, v = sg.z1;
                double d0 = y_new(u) - sg.y0, d1 = y_new(v) - sg.y1;
                if (d0 <= 0.0 && d1 <= 0.0) push_p(u, v, y_new(u), y_new(v));
                else if (d0 >= 0.0 && d1 >= 0.0) push_p(u, v, sg.y0, sg.y1);
                else {
                    double t = d0 / (d0 - d1);
                    double zc = u + t * (v - u), yc = y_new(zc);
                    if (d0 < 0.0) { push_p(u, zc, y_new(u), yc); push_p(zc, v, yc, sg.y1); }
                    else { push_p(u, zc, sg.y0, yc); push_p(zc, v, yc, y_new(v)); }
                }
                cur = v;
            }
            if (zb > cur + 1e-15) push_p(cur, zb, y_new(cur), y_new(zb));
            while (idx < segs.size()) { const auto& sg = segs[idx++]; push_p(sg.z0, sg.z1, sg.y0, sg.y1); }
            segs.assign(out, out + n_out);
            return;
        }

        std::vector<WallSeg> out;
        out.reserve(segs.size() + 4);
        std::vector<WallSeg> mid_old;
        size_t idx = 0;
        while (idx < segs.size() && segs[idx].z1 <= za + 1e-15) out.push_back(segs[idx++]);
        while (idx < segs.size() && segs[idx].z0 < zb - 1e-15) {
            WallSeg sg = segs[idx++];
            if (sg.z0 < za - 1e-15) {
                out.push_back({sg.z0, za, sg.y0, sg.eval(za)});
                sg.y0 = sg.eval(za);
                sg.z0 = za;
            }
            if (sg.z1 > zb + 1e-15) {
                WallSeg right_part = {zb, sg.z1, sg.eval(zb), sg.y1};
                sg.y1 = sg.eval(zb);
                sg.z1 = zb;
                mid_old.push_back(sg);
                segs[idx - 1] = right_part;
                --idx;
                break;
            }
            mid_old.push_back(sg);
        }
        double cur = za;
        auto push_piece = [&](double u, double v, double yu, double yv) {
            if (v <= u + 1e-13) return;
            if (!out.empty()) {
                auto& prev = out.back();
                if (std::abs(prev.z1 - u) <= 1e-12 && std::abs(prev.y1 - yu) <= 1e-11) {
                    double s1 = (prev.y1 - prev.y0) / (prev.z1 - prev.z0);
                    double s2 = (yv - yu) / (v - u);
                    if (std::abs(s1 - s2) <= 1e-7 * (1.0 + std::abs(s1))) {
                        prev.z1 = v;
                        prev.y1 = yv;
                        return;
                    }
                }
            }
            out.push_back({u, v, yu, yv});
        };
        for (const auto& sg : mid_old) {
            if (sg.z0 > cur + 1e-15) { push_piece(cur, sg.z0, y_new(cur), y_new(sg.z0)); cur = sg.z0; }
            double u = sg.z0, v = sg.z1;
            double d0 = y_new(u) - sg.y0, d1 = y_new(v) - sg.y1;
            if (d0 <= 0.0 && d1 <= 0.0) push_piece(u, v, y_new(u), y_new(v));
            else if (d0 >= 0.0 && d1 >= 0.0) push_piece(u, v, sg.y0, sg.y1);
            else {
                double t = d0 / (d0 - d1);
                double zc = u + t * (v - u), yc = y_new(zc);
                if (d0 < 0.0) { push_piece(u, zc, y_new(u), yc); push_piece(zc, v, yc, sg.y1); }
                else { push_piece(u, zc, sg.y0, yc); push_piece(zc, v, yc, y_new(v)); }
            }
            cur = v;
        }
        if (zb > cur + 1e-15) push_piece(cur, zb, y_new(cur), y_new(zb));
        while (idx < segs.size()) { const auto& sg = segs[idx++]; push_piece(sg.z0, sg.z1, sg.y0, sg.y1); }
        segs.swap(out);
    }

    void integrate_wall(double e, double n_dot_nb, double sidewall, double Y_out,
                        double tan_eff, double cos_a, double H, double S0, double K,
                        double& out_F, double& out_M) const {
        out_F = 0.0;
        out_M = 0.0;
        if (e <= 0.0 || sidewall <= 0.0) return;
        if (n_dot_nb < kFlatTol) {
            double ym = 0.0;
            double p = std::min(H * e, S0);
            if (eval(e, ym) && Y_out > ym) {
                p = std::max(0.0, p - K * (Y_out - ym) * cos_a);
            }
            out_F = p * sidewall;
            out_M = 0.5 * p * sidewall * sidewall;
            return;
        }
        double inv_nb = 1.0 / n_dot_nb;
        double l = std::min(sidewall, e * inv_nb);
        double z_top = std::max(0.0, e - l * n_dot_nb);
        auto y_wall = [&](double z) { return Y_out - (e - z) * tan_eff; };

        double cur = z_top;
        for (const auto& sg : segs) {
            if (sg.z1 <= z_top + 1e-15) continue;
            if (sg.z0 >= e - 1e-15) break;
            double u = std::max(z_top, sg.z0);
            double v = std::min(e, sg.z1);
            if (u > cur + 1e-15) {
                integrate_wall_piece_z(cur, u, e, inv_nb, y_wall(cur), y_wall(u), false, 0.0, 0.0,
                                       cos_a, H, S0, K, out_F, out_M);
            }
            integrate_wall_piece_z(u, v, e, inv_nb, y_wall(u), y_wall(v), true, sg.eval(u), sg.eval(v),
                                   cos_a, H, S0, K, out_F, out_M);
            cur = v;
        }
        if (e > cur + 1e-15) {
            integrate_wall_piece_z(cur, e, e, inv_nb, y_wall(cur), y_wall(e), false, 0.0, 0.0,
                                   cos_a, H, S0, K, out_F, out_M);
        }
    }
};

// Stamp swept base quad between bottom corners (yR0,zR0)-(yL0,zL0) and (yR1,zR1)-(yL1,zL1).
template <typename ProfileT>
inline void stamp_swept_base_2d(ProfileT& prof,
                                double yR0, double zR0, double yL0, double zL0,
                                double yR1, double zR1, double yL1, double zL1,
                                bool rotating, bool stamp_end = false) {
    auto stamp_ord = [&](double ya, double za, double yb, double zb) {
        if (ya <= yb) prof.stamp_segment(ya, yb, za, zb);
        else prof.stamp_segment(yb, ya, zb, za);
    };
    stamp_ord(yR0, zR0, yR1, zR1);
    stamp_ord(yL0, zL0, yL1, zL1);
    if (rotating) {
        for (int k = 1; k < 8; ++k) {
            double t = k * 0.125;
            double yRt = yR0 + t * (yR1 - yR0), zRt = zR0 + t * (zR1 - zR0);
            double yLt = yL0 + t * (yL1 - yL0), zLt = zL0 + t * (zL1 - zL0);
            stamp_ord(yRt, zRt, yLt, zLt);
        }
    }
    if (stamp_end) {
        stamp_ord(yR1, zR1, yL1, zL1);
    }
}

// Stamp swept wall quad between (e0, y_out0, z_top0, y_top0) and (e1, y_out1, z_top1, y_top1)
// into wall profile y_in(z).
template <typename WallProfT>
inline void stamp_swept_wall_2d(WallProfT& wp,
                                double e0, double y0, double zt0, double yt0,
                                double e1, double y1, double zt1, double yt1,
                                bool rotating, bool stamp_end = false) {
    if (e0 <= 0.0 && e1 <= 0.0) return;
    // Edge trajectory (clipped to z >= 0 inside stamp_segment)
    wp.stamp_segment(e0, e1, y0, y1);
    // Top-of-sidewall trajectory
    if (zt0 > 0.0 || zt1 > 0.0) {
        wp.stamp_segment(zt0, zt1, yt0, yt1);
    }
    if (rotating) {
        double t0 = 0.0, t1 = 1.0;
        if (e0 < 0.0 && e1 > 0.0) t0 = -e0 / (e1 - e0);
        else if (e0 > 0.0 && e1 < 0.0) t1 = e0 / (e0 - e1);
        for (int k = 1; k < 8; ++k) {
            double t = t0 + (k * 0.125) * (t1 - t0);
            double et = e0 + t * (e1 - e0);
            if (et <= 0.0) continue;
            double y_et = y0 + t * (y1 - y0);
            double zt_t = zt0 + t * (zt1 - zt0);
            double yt_t = yt0 + t * (yt1 - yt0);
            if (zt_t < 0.0) {
                double f = -zt_t / std::max(1e-15, et - zt_t);
                yt_t = yt_t + f * (y_et - yt_t);
                zt_t = 0.0;
            }
            wp.stamp_segment(zt_t, et, yt_t, y_et);
        }
    }
    if (stamp_end && e1 > 0.0) {
        double zt = zt1, yt = yt1;
        if (zt < 0.0) {
            double f = -zt / std::max(1e-15, e1 - zt);
            yt = yt + f * (y1 - yt);
            zt = 0.0;
        }
        wp.stamp_segment(zt, e1, yt, y1);
    }
}

struct StripTrench1D {
    ExactTrench1D base_profile;
    ExactWall1D wall_r;
    ExactWall1D wall_l;
    bool has_prev = false;
    double prev_yR = 0.0, prev_zR = 0.0, prev_yL = 0.0, prev_zL = 0.0;
    double prev_edge = 0.0;

    // Evaluate one step of strip_path (no cutting, no friction, at rest) with Law 2.3
    // swept path inside the step + per-depth wall memory, and commit.
    void step_rest(double edge_rad, double depth, double y_left, double width,
                   const SnowParams& snow, double& out_Fb, double& out_Fw, double& out_Mb) {
        double s = (edge_rad >= 0.0) ? 1.0 : -1.0;
        double a = std::abs(edge_rad);
        double ca = std::cos(a);
        double sa = std::sin(a);
        double K = snow.K_unload();

        // Bottom corners (R = right corner, L = left corner) in left-positive y coordinate
        double yR, zR, yL, zL;
        if (s > 0.0) {
            yR = y_left;
            zR = depth;
            yL = y_left + width * ca;
            zL = depth - width * sa;
        } else {
            yL = y_left;
            zL = depth;
            yR = y_left - width * ca;
            zR = depth - width * sa;
        }

        // Helper for wall geometry on side s_side (+1=right, -1=left) from corners (yR, zR, yL, zL)
        // Outward-positive coordinate is y_out = s_side * y_left_coord.
        auto wall_geom = [&](double s_side, double yr, double zr, double yl, double zl,
                             double& e_w, double& y_w, double& zt_w, double& yt_w) {
            double dx = yl - yr, dz = zr - zl; // vector R -> L has (dx = W cos a, dz = W sin a for right edge)
            double len = std::hypot(dx, dz);
            double c_a = (len > 1e-15) ? std::abs(dx) / len : 1.0;
            double s_a = (len > 1e-15) ? std::abs(dz) / len : 0.0;
            if (s_side > 0.0) {
                e_w = zr;
                y_w = yr;
                double sw_z = snow.sidewall * c_a;
                zt_w = e_w - sw_z;
                yt_w = y_w - snow.sidewall * s_a;
            } else {
                e_w = zl;
                y_w = -yl;
                double sw_z = snow.sidewall * c_a;
                zt_w = e_w - sw_z;
                yt_w = y_w - snow.sidewall * s_a;
            }
        };

        // Check wall restart rule BEFORE stamping the new step's swept path into base_profile
        double w_wet = (depth > 0.0) ? ((a < kFlatTol || sa < 1e-12) ? width : std::min(width, depth / sa)) : 0.0;
        double a0 = 0.0, a1 = 0.0, za0 = 0.0, za1 = 0.0, r0 = 0.0, r1 = 0.0;
        if (depth > 0.0) {
            double dy = w_wet * ca;
            if (s > 0.0) {
                a0 = y_left; a1 = y_left + dy;
                za0 = depth; za1 = std::max(0.0, depth - w_wet * sa);
                r0 = 0.0; r1 = w_wet;
            } else {
                a0 = y_left - dy; a1 = y_left;
                za0 = std::max(0.0, depth - w_wet * sa); za1 = depth;
                r0 = w_wet; r1 = 0.0;
            }
            ExactWall1D& wm_cur = (s > 0.0) ? wall_r : wall_l;
            if (wm_cur.in_air && !base_profile.has_pressed_in(a0, a1)) {
                wm_cur.clear();
            }
            wm_cur.in_air = false;
        }

        // Stamp swept path inside the step BEFORE evaluating forces (SPEC 4.3, Law 2.3)
        if (has_prev) {
            bool rot = (std::abs(edge_rad - prev_edge) > 1e-5);
            stamp_swept_base_2d(base_profile, prev_yR, prev_zR, prev_yL, prev_zL,
                                yR, zR, yL, zL, rot, false);

            double prev_s = (prev_edge >= 0.0) ? 1.0 : -1.0;
            if (prev_s == s) {
                double e0, y0, zt0, yt0, e1, y1, zt1, yt1;
                wall_geom(s, prev_yR, prev_zR, prev_yL, prev_zL, e0, y0, zt0, yt0);
                wall_geom(s, yR, zR, yL, zL, e1, y1, zt1, yt1);
                ExactWall1D& wm = (s > 0.0) ? wall_r : wall_l;
                stamp_swept_wall_2d(wm, e0, y0, zt0, yt0, e1, y1, zt1, yt1, rot, false);
            } else {
                // Edge switched side through flat (edge = 0) at fraction t_f
                double a_prev = std::abs(prev_edge);
                double t_f = (a_prev + a > 1e-12) ? (a_prev / (a_prev + a)) : 0.5;
                double yRm = prev_yR + t_f * (yR - prev_yR);
                double zRm = prev_zR + t_f * (zR - prev_zR);
                double yLm = prev_yL + t_f * (yL - prev_yL);
                double zLm = prev_zL + t_f * (zL - prev_zL);
                // Old side up to flat
                {
                    double e0, y0, zt0, yt0, em, ym, ztm, ytm;
                    wall_geom(prev_s, prev_yR, prev_zR, prev_yL, prev_zL, e0, y0, zt0, yt0);
                    wall_geom(prev_s, yRm, zRm, yLm, zLm, em, ym, ztm, ytm);
                    ExactWall1D& wm0 = (prev_s > 0.0) ? wall_r : wall_l;
                    stamp_swept_wall_2d(wm0, e0, y0, zt0, yt0, em, ym, ztm, ytm, true, true);
                }
                // New side from flat to end
                {
                    double em, ym, ztm, ytm, e1, y1, zt1, yt1;
                    wall_geom(s, yRm, zRm, yLm, zLm, em, ym, ztm, ytm);
                    wall_geom(s, yR, zR, yL, zL, e1, y1, zt1, yt1);
                    ExactWall1D& wm1 = (s > 0.0) ? wall_r : wall_l;
                    stamp_swept_wall_2d(wm1, em, ym, ztm, ytm, e1, y1, zt1, yt1, true, false);
                }
            }
        }

        if (depth <= 0.0) {
            wall_r.in_air = true;
            wall_l.in_air = true;
            out_Fb = 0.0;
            out_Fw = 0.0;
            out_Mb = 0.0;
            has_prev = true;
            prev_yR = yR; prev_zR = zR; prev_yL = yL; prev_zL = zL; prev_edge = edge_rad;
            return;
        }

        // Evaluate base force & moment at end of step
        base_profile.integrate_base(a0, a1, za0, za1, r0, r1, 1.0 / std::max(ca, 1e-12),
                                    snow.H, snow.S0, snow.S0, K, out_Fb, out_Mb);
        // Commit end-of-step base segment
        base_profile.stamp_segment(a0, a1, za0, za1);

        // Evaluate wall force at end of step using per-depth wall memory
        ExactWall1D& wm = (s > 0.0) ? wall_r : wall_l;
        double y_out = s * y_left;
        double tan_a = (ca > kFlatTol) ? (sa / ca) : 0.0;
        double Fw1 = 0.0, Mw1 = 0.0;
        wm.integrate_wall(depth, ca, snow.sidewall, y_out, tan_a, ca, snow.H, snow.S0, K, Fw1, Mw1);

        // Subtract fresh outer sidewall if far edge is buried too (SPEC 4.2 & 4.3)
        double e2 = std::max(0.0, depth - width * sa);
        double Fw2 = (e2 > 0.0) ? fresh_wall(e2, a, snow.sidewall, snow.H, snow.S0).Fw : 0.0;
        out_Fw = std::max(0.0, Fw1 - Fw2);

        // Commit end-of-step sidewall segment
        double z_top = std::max(0.0, depth - snow.sidewall * ca);
        double y_top = y_out - (depth - z_top) * tan_a;
        wm.stamp_segment(z_top, depth, y_top, y_out);

        has_prev = true;
        prev_yR = yR; prev_zR = zR; prev_yL = yL; prev_zL = zL; prev_edge = edge_rad;
    }
};

} // namespace core_b
