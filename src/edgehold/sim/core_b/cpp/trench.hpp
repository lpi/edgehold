#pragma once

#include "contact.hpp"
#include "vec3.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <unordered_map>
#include <vector>

namespace core_b {

// World-space 2-D bilinear spatial-hash grid of exact cross-section trench & per-depth wall profiles.
// Nodes sit at (ix * h_c, iy * h_c) in Snow frame S, stamped across the actual wetted snow footprint
// [r_e, r_top] (padded by 1.01 * h_c) so every snow point reads its own world cell with zero lateral smearing.
struct TrenchLayer {
    double ex = 0.0, ey = 1.0; // unit lateral vector in snow plane
    TrenchProfile1D profile;   // z_max(u) where u = x_s * ex + y_s * ey (GLOBAL)
    WallProfile1D wall_pos;    // y_in(z) for outward direction +(ex, ey), coord +(x_s*ex + y_s*ey)
    WallProfile1D wall_neg;    // y_in(z) for outward direction -(ex, ey), coord -(x_s*ex + y_s*ey)
};

// Zero-heap-allocation node for single-direction tracks (99.99% of nodes),
// with extra_layers only allocated when a crossing track passes at > 10 deg.
struct TrenchNode {
    bool has_layer0 = false;
    TrenchLayer layer0;
    std::vector<TrenchLayer> extra_layers;
};

struct NodeQuad {
    int32_t ix = 0, iy = 0;
    const TrenchNode* n[4] = {nullptr, nullptr, nullptr, nullptr};
    bool valid = false;
};

// Per-strip swept-path data inside the current substep (SPEC 4.3, Law 2.3):
// base_r: z_max_swept(r) for r in [0, w] along the current base
// wall_z: y_in_swept(z) in local outward y_rel coords (current loaded edge at y_rel = 0)
inline void sort_small(double* a, int n) {
    for (int i = 1; i < n; ++i) {
        double v = a[i];
        int j = i - 1;
        while (j >= 0 && a[j] > v) {
            a[j + 1] = a[j];
            --j;
        }
        a[j + 1] = v;
    }
}

struct SweptStripData {
    bool has_base = false;
    bool has_wall = false;
    TrenchProfile1D base_r;
    WallProfile1D wall_z;
    SweptStripData() : has_base(false), has_wall(false) {}
};

inline int64_t pack_node_key(int32_t ix, int32_t iy) {
    uint64_t hi = static_cast<uint64_t>(static_cast<uint32_t>(ix)) << 32;
    uint64_t lo = static_cast<uint64_t>(static_cast<uint32_t>(iy));
    return static_cast<int64_t>(hi | lo);
}

inline void unpack_node_key(int64_t key, int32_t& ix, int32_t& iy) {
    uint64_t u = static_cast<uint64_t>(key);
    ix = static_cast<int32_t>(static_cast<uint32_t>(u >> 32));
    iy = static_cast<int32_t>(static_cast<uint32_t>(u & 0xFFFFFFFFULL));
}

struct WorldTrench {
    double cell_size = 0.008;
    bool memory = true;
    uint32_t commit_count = 0;
    std::unordered_map<int64_t, TrenchNode> committed;
    std::unordered_map<int64_t, TrenchNode> overlay;
    const std::unordered_map<int64_t, TrenchNode>* read_overlay = nullptr;

    void reset(double cell_size_, bool memory_) {
        cell_size = cell_size_;
        memory = memory_;
        commit_count = 0;
        committed.clear();
        overlay.clear();
        read_overlay = nullptr;
    }

    void clear_overlay() {
        overlay.clear();
    }

    void commit_overlay(double cur_x = 0.0, double cur_y = 0.0, bool allow_prune = false, double keep_radius = 4.5) {
        for (auto& kv : overlay) {
            committed[kv.first] = std::move(kv.second);
        }
        overlay.clear();
        ++commit_count;
        if (allow_prune && (commit_count & 31u) == 0u && committed.size() > 3500) {
            double r2_lim = keep_radius * keep_radius;
            for (auto it = committed.begin(); it != committed.end(); ) {
                int32_t ix, iy;
                unpack_node_key(it->first, ix, iy);
                double dx = ix * cell_size - cur_x;
                double dy = iy * cell_size - cur_y;
                if (dx * dx + dy * dy > r2_lim) {
                    it = committed.erase(it);
                } else {
                    ++it;
                }
            }
        }
    }

    const TrenchNode* find_node(int32_t ix, int32_t iy) const {
        int64_t key = pack_node_key(ix, iy);
        const auto& ov = read_overlay ? *read_overlay : overlay;
        if (!ov.empty()) {
            auto it = ov.find(key);
            if (it != ov.end()) return &it->second;
        }
        auto it2 = committed.find(key);
        if (it2 != committed.end()) return &it2->second;
        return nullptr;
    }

    NodeQuad fetch_quad(double lx, double ly) const {
        NodeQuad q;
        if (!memory) {
            q.valid = true;
            return q;
        }
        q.ix = static_cast<int32_t>(std::floor(lx / cell_size));
        q.iy = static_cast<int32_t>(std::floor(ly / cell_size));
        q.n[0] = find_node(q.ix, q.iy);
        q.n[1] = find_node(q.ix + 1, q.iy);
        q.n[2] = find_node(q.ix, q.iy + 1);
        q.n[3] = find_node(q.ix + 1, q.iy + 1);
        q.valid = true;
        return q;
    }

    TrenchNode& get_mut_node(int32_t ix, int32_t iy) {
        int64_t key = pack_node_key(ix, iy);
        auto it = overlay.find(key);
        if (it != overlay.end()) return it->second;
        auto it2 = committed.find(key);
        if (it2 != committed.end()) {
            auto res = overlay.emplace(key, it2->second);
            return res.first->second;
        }
        return overlay[key];
    }

    static double eval_node_zmax(const TrenchNode* node, double px, double py) {
        if (!node || !node->has_layer0) return 0.0;
        double u0 = px * node->layer0.ex + py * node->layer0.ey;
        double zm = node->layer0.profile.eval(u0);
        for (const auto& lay : node->extra_layers) {
            double u = px * lay.ex + py * lay.ey;
            zm = std::max(zm, lay.profile.eval(u));
        }
        return zm;
    }

    // Check if ANY snow under the wetted base segment (ex0, ey0) -> (ex0 + w*bx, ey0 + w*by)
    // has been pressed before in `node` (SPEC 4.3 Law 2.3 wall restart rule).
    static bool node_has_pressed_in(const TrenchNode* node, double ex0, double ey0,
                                    double bx, double by, double w) {
        if (!node || !node->has_layer0 || w <= 1e-15) return false;
        auto check_layer = [&](const TrenchLayer& lay) -> bool {
            double u0 = ex0 * lay.ex + ey0 * lay.ey;
            double u1 = (ex0 + w * bx) * lay.ex + (ey0 + w * by) * lay.ey;
            if (std::abs(u1 - u0) < 1e-14) {
                return lay.profile.eval(u0) > 1e-15;
            }
            if (u0 < u1) return lay.profile.has_pressed_in(u0, u1);
            return lay.profile.has_pressed_in(u1, u0);
        };
        if (check_layer(node->layer0)) return true;
        for (const auto& lay : node->extra_layers) {
            if (check_layer(lay)) return true;
        }
        return false;
    }

    // Find matching per-depth WallProfile1D in `node` for outward direction (ux, uy),
    // returning pointer and global outward shift Y_out_shift = ex0*w_ex + ey0*w_ey.
    static const WallProfile1D* find_node_wall(const TrenchNode* node, double ex0, double ey0,
                                               double ux, double uy, double& out_shift) {
        if (!node || !node->has_layer0) return nullptr;
        const WallProfile1D* best_wp = nullptr;
        double best_dot = 0.985;
        auto test_lay = [&](const TrenchLayer& lay) {
            double d = ux * lay.ex + uy * lay.ey;
            if (d > best_dot) {
                best_dot = d;
                best_wp = &lay.wall_pos;
                out_shift = ex0 * lay.ex + ey0 * lay.ey;
            } else if (-d > best_dot) {
                best_dot = -d;
                best_wp = &lay.wall_neg;
                out_shift = -(ex0 * lay.ex + ey0 * lay.ey);
            }
        };
        test_lay(node->layer0);
        for (const auto& lay : node->extra_layers) test_lay(lay);
        if (best_wp && best_wp->empty()) return nullptr;
        return best_wp;
    }

    // Bilinearly interpolated z_max at world snow-plane point (px, py)
    double eval_zmax_point(double px, double py) const { return eval_zmax_from(px, py, px, py); }

    double eval_zmax_from(double nx, double ny, double px, double py) const {
        if (!memory) return 0.0;
        double fx = nx / cell_size;
        double fy = ny / cell_size;
        int32_t ix = static_cast<int32_t>(std::floor(fx));
        int32_t iy = static_cast<int32_t>(std::floor(fy));
        double wx = fx - ix;
        double wy = fy - iy;
        double w00 = (1.0 - wx) * (1.0 - wy);
        double w10 = wx * (1.0 - wy);
        double w01 = (1.0 - wx) * wy;
        double w11 = wx * wy;
        return w00 * eval_node_zmax(find_node(ix, iy), px, py) +
               w10 * eval_node_zmax(find_node(ix + 1, iy), px, py) +
               w01 * eval_node_zmax(find_node(ix, iy + 1), px, py) +
               w11 * eval_node_zmax(find_node(ix + 1, iy + 1), px, py);
    }

    static void add_layer_to_r(const TrenchLayer& lay, double ex0, double ey0,
                               double bx, double by, double w_max, TrenchProfile1D& out_prof) {
        double u0 = ex0 * lay.ex + ey0 * lay.ey;
        double sl = bx * lay.ex + by * lay.ey;
        if (std::abs(sl) < 1e-12) {
            double zv = lay.profile.eval(u0);
            if (zv > 0.0) out_prof.stamp_segment(0.0, w_max, zv, zv);
        } else {
            for (int si = 0; si < lay.profile.n_segs; ++si) {
                const auto& sg = lay.profile.segs[si];
                double ra = (sg.y0 - u0) / sl;
                double rb = (sg.y1 - u0) / sl;
                double za = sg.z0, zb = sg.z1;
                if (ra > rb) { std::swap(ra, rb); std::swap(za, zb); }
                double c0 = std::max(0.0, ra);
                double c1 = std::min(w_max, rb);
                if (c1 <= c0 + 1e-15) continue;
                double inv_len = 1.0 / (rb - ra);
                double zc0 = za + (c0 - ra) * inv_len * (zb - za);
                double zc1 = za + (c1 - ra) * inv_len * (zb - za);
                out_prof.stamp_segment(c0, c1, zc0, zc1);
            }
        }
    }

    // Combined 2-D bilinear query of BOTH base and per-depth wall contact (Snow Law 2.3 + exact M1-M2),
    // including the current substep's analytical swept path `swept` before evaluating forces!
    void query_contact(double lx, double ly, double ex0, double ey0, double ux, double uy,
                       double e, double a, double n_dot_nb, double tan_eff,
                       double W, double S, bool was_in_air, double v_t, const SnowParams& snow,
                       double& out_Fb, double& out_Mb, double& out_wetted,
                       double& out_Fw, double& out_Mw,
                       const NodeQuad* cached = nullptr,
                       const SweptStripData* swept = nullptr) const {
        out_Fb = 0.0;
        out_Mb = 0.0;
        out_wetted = 0.0;
        out_Fw = 0.0;
        out_Mw = 0.0;
        if (e <= 0.0 || W <= 0.0) return;

        double sa = std::sin(a);
        double ca = std::cos(a);
        double w = (a < kFlatTol || sa < 1e-12) ? W : std::min(W, e / sa);
        out_wetted = w;

        FreshBaseResult fresh = fresh_base(e, a, W, snow.H, S);
        double e2 = std::max(0.0, e - W * sa);
        FreshWallResult wr2 = (e2 > 0.0) ? fresh_wall_nb(e2, n_dot_nb, snow.sidewall, snow.H, snow.S0) : FreshWallResult{};

        if (!memory) {
            out_Fb = fresh.Fb;
            out_Mb = fresh.Mb;
            FreshWallResult wr1 = fresh_wall_nb(e, n_dot_nb, snow.sidewall, snow.H, snow.S0);
            if (wr1.Fw > wr2.Fw) {
                double th = std::tanh(std::max(0.0, -v_t) / kV0);
                out_Fw = (wr1.Fw - wr2.Fw) * th;
                out_Mw = std::max(0.0, wr1.Mw - wr2.Mw) * th;
            }
            return;
        }

        double fx = lx / cell_size;
        double fy = ly / cell_size;
        int32_t ix = static_cast<int32_t>(std::floor(fx));
        int32_t iy = static_cast<int32_t>(std::floor(fy));
        double wx = fx - ix;
        double wy = fy - iy;
        double bx = ca * ux;
        double by = ca * uy;
        double K = snow.K_unload();

        const double weights[4] = {
            (1.0 - wx) * (1.0 - wy),
            wx * (1.0 - wy),
            (1.0 - wx) * wy,
            wx * wy
        };

        const TrenchNode* nodes[4];
        if (cached && cached->valid && cached->ix == ix && cached->iy == iy) {
            nodes[0] = cached->n[0];
            nodes[1] = cached->n[1];
            nodes[2] = cached->n[2];
            nodes[3] = cached->n[3];
        } else {
            nodes[0] = (weights[0] > 0.0) ? find_node(ix, iy) : nullptr;
            nodes[1] = (weights[1] > 0.0) ? find_node(ix + 1, iy) : nullptr;
            nodes[2] = (weights[2] > 0.0) ? find_node(ix, iy + 1) : nullptr;
            nodes[3] = (weights[3] > 0.0) ? find_node(ix + 1, iy + 1) : nullptr;
        }

        bool any_base_hist = (swept && swept->has_base && swept->base_r.n_segs > 0);
        if (!any_base_hist) {
            for (int k = 0; k < 4; ++k) {
                if (weights[k] > 0.0 && nodes[k] && nodes[k]->has_layer0) {
                    any_base_hist = true;
                    break;
                }
            }
        }

        if (!any_base_hist) {
            out_Fb = fresh.Fb;
            out_Mb = fresh.Mb;
        } else {
            struct NodeRView {
                bool active = false;
                double w_node = 0.0;
                const TrenchProfile1D* prof = nullptr;
                double u0 = 0.0, sl = 1.0;
            };
            NodeRView views[4];
            TrenchProfile1D fallback[4];
            double r_pts[144];
            int n_pts = 0;
            r_pts[n_pts++] = 0.0;
            r_pts[n_pts++] = w;

            for (int k = 0; k < 4; ++k) {
                if (weights[k] <= 0.0 || !nodes[k] || !nodes[k]->has_layer0) continue;
                auto& vw = views[k];
                vw.active = true;
                vw.w_node = weights[k];
                const TrenchNode* node = nodes[k];
                if (node->extra_layers.empty()) {
                    const auto& lay = node->layer0;
                    double sl = bx * lay.ex + by * lay.ey;
                    if (std::abs(sl) > 1e-10) {
                        vw.prof = &lay.profile;
                        vw.u0 = ex0 * lay.ex + ey0 * lay.ey;
                        vw.sl = sl;
                    }
                }
                if (!vw.prof) {
                    add_layer_to_r(node->layer0, ex0, ey0, bx, by, w, fallback[k]);
                    for (const auto& lay : node->extra_layers) {
                        add_layer_to_r(lay, ex0, ey0, bx, by, w, fallback[k]);
                    }
                    vw.prof = &fallback[k];
                    vw.u0 = 0.0;
                    vw.sl = 1.0;
                }
                double inv_sl = 1.0 / vw.sl;
                for (int si = 0; si < vw.prof->n_segs; ++si) {
                    const auto& sg = vw.prof->segs[si];
                    double ra = (sg.y0 - vw.u0) * inv_sl;
                    double rb = (sg.y1 - vw.u0) * inv_sl;
                    if (ra > 1e-12 && ra < w - 1e-12 && n_pts < 144) r_pts[n_pts++] = ra;
                    if (rb > 1e-12 && rb < w - 1e-12 && n_pts < 144) r_pts[n_pts++] = rb;
                }
            }
            const TrenchProfile1D* sw_b = (swept && swept->has_base) ? &swept->base_r : nullptr;
            if (sw_b) {
                for (int si = 0; si < sw_b->n_segs; ++si) {
                    double ra = sw_b->segs[si].y0;
                    double rb = sw_b->segs[si].y1;
                    if (ra > 1e-12 && ra < w - 1e-12 && n_pts < 144) r_pts[n_pts++] = ra;
                    if (rb > 1e-12 && rb < w - 1e-12 && n_pts < 144) r_pts[n_pts++] = rb;
                }
            }

            sort_small(r_pts, n_pts);
            int u_pts = 0;
            for (int i = 0; i < n_pts; ++i) {
                if (u_pts == 0 || r_pts[i] > r_pts[u_pts - 1] + 1e-11) {
                    r_pts[u_pts++] = r_pts[i];
                }
            }

            // O(u_pts) monotonic cursor sweep across all 4 nodes + swept base!
            int cur_si[4];
            for (int k = 0; k < 4; ++k) {
                if (!views[k].active) { cur_si[k] = 0; continue; }
                cur_si[k] = (views[k].sl >= 0.0) ? 0 : (views[k].prof->n_segs - 1);
            }
            int sw_si = 0;

            for (int i = 0; i + 1 < u_pts; ++i) {
                double ra = r_pts[i];
                double rb = r_pts[i + 1];
                double rmid = 0.5 * (ra + rb);
                double zma = 0.0, zmb = 0.0;
                for (int k = 0; k < 4; ++k) {
                    const auto& vw = views[k];
                    if (!vw.active) continue;
                    double umid = vw.u0 + vw.sl * rmid;
                    const auto& pr = *vw.prof;
                    int& si = cur_si[k];
                    if (vw.sl >= 0.0) {
                        while (si < pr.n_segs && pr.segs[si].y1 < umid) ++si;
                        if (si < pr.n_segs && umid >= pr.segs[si].y0) {
                            const auto& sg = pr.segs[si];
                            zma += vw.w_node * sg.eval(vw.u0 + vw.sl * ra);
                            zmb += vw.w_node * sg.eval(vw.u0 + vw.sl * rb);
                        }
                    } else {
                        while (si >= 0 && pr.segs[si].y0 > umid) --si;
                        if (si >= 0 && umid <= pr.segs[si].y1) {
                            const auto& sg = pr.segs[si];
                            zma += vw.w_node * sg.eval(vw.u0 + vw.sl * ra);
                            zmb += vw.w_node * sg.eval(vw.u0 + vw.sl * rb);
                        }
                    }
                }
                double swa = 0.0, swb = 0.0;
                if (sw_b) {
                    while (sw_si < sw_b->n_segs && sw_b->segs[sw_si].y1 < rmid) ++sw_si;
                    if (sw_si < sw_b->n_segs && rmid >= sw_b->segs[sw_si].y0) {
                        swa = sw_b->segs[sw_si].eval(ra);
                        swb = sw_b->segs[sw_si].eval(rb);
                    }
                }
                double za = e - ra * sa;
                double zb = std::max(0.0, e - rb * sa);
                // Exact piecewise-linear max(z_tr, z_swept) on [ra, rb]
                double d0 = swa - zma;
                double d1 = swb - zmb;
                if (d0 <= 0.0 && d1 <= 0.0) {
                    integrate_piece_r(ra, rb, za, zb, zma, zmb, snow.H, S, snow.S0, K, out_Fb, out_Mb);
                } else if (d0 >= 0.0 && d1 >= 0.0) {
                    integrate_piece_r(ra, rb, za, zb, swa, swb, snow.H, S, snow.S0, K, out_Fb, out_Mb);
                } else {
                    double t = d0 / (d0 - d1);
                    double rc = ra + t * (rb - ra);
                    double zc = za + t * (zb - za);
                    double mc = zma + t * (zmb - zma);
                    if (d0 > 0.0) {
                        integrate_piece_r(ra, rc, za, zc, swa, mc, snow.H, S, snow.S0, K, out_Fb, out_Mb);
                        integrate_piece_r(rc, rb, zc, zb, mc, zmb, snow.H, S, snow.S0, K, out_Fb, out_Mb);
                    } else {
                        integrate_piece_r(ra, rc, za, zc, zma, mc, snow.H, S, snow.S0, K, out_Fb, out_Mb);
                        integrate_piece_r(rc, rb, zc, zb, mc, swb, snow.H, S, snow.S0, K, out_Fb, out_Mb);
                    }
                }
            }
        }

        // Per-depth Wall contact (Snow Law 2.3): exact integration of y_in(z) + swept wall + exact M1 - M2!
        if (snow.sidewall > 0.0) {
            const WallProfile1D* wps[4] = {nullptr, nullptr, nullptr, nullptr};
            double w_shifts[4] = {0.0, 0.0, 0.0, 0.0};
            bool any_wall_hist = (swept && swept->has_wall && !swept->wall_z.empty());

            for (int k = 0; k < 4; ++k) {
                if (weights[k] <= 0.0 || !nodes[k]) continue;
                if (was_in_air && !node_has_pressed_in(nodes[k], ex0, ey0, bx, by, w)) {
                    continue; // Wall memory restarts when coming from air onto unpressed base!
                }
                wps[k] = find_node_wall(nodes[k], ex0, ey0, ux, uy, w_shifts[k]);
                if (wps[k]) any_wall_hist = true;
            }

            double Fw1 = 0.0, Mw1 = 0.0;
            if (!any_wall_hist) {
                FreshWallResult wr1 = fresh_wall_nb(e, n_dot_nb, snow.sidewall, snow.H, snow.S0);
                Fw1 = wr1.Fw;
                Mw1 = wr1.Mw;
            } else if (n_dot_nb < kFlatTol) {
                double p_fresh = std::min(snow.H * e, snow.S0);
                double sw_y = 0.0;
                bool has_sw = (swept && swept->has_wall && swept->wall_z.eval(e, sw_y));
                double w_act = 0.0, y_sum = 0.0;
                for (int k = 0; k < 4; ++k) {
                    if (!wps[k]) continue;
                    double yk = 0.0;
                    if (wps[k]->eval(e, yk)) {
                        w_act += weights[k];
                        y_sum += weights[k] * (yk - w_shifts[k]);
                    }
                }
                double w_fresh = std::max(0.0, 1.0 - w_act);
                double p_tot = 0.0;
                if (w_fresh > 0.0) {
                    double pf = p_fresh;
                    if (has_sw && sw_y < 0.0) pf = std::max(0.0, p_fresh - K * (-sw_y) * ca);
                    p_tot += w_fresh * pf;
                }
                if (w_act > 0.0) {
                    double ym = y_sum / w_act;
                    if (has_sw) ym = std::min(ym, sw_y);
                    double pa = (ym < 0.0) ? std::max(0.0, p_fresh - K * (-ym) * ca) : p_fresh;
                    p_tot += w_act * pa;
                }
                Fw1 = p_tot * snow.sidewall;
                Mw1 = 0.5 * p_tot * snow.sidewall * snow.sidewall;
            } else {
                double inv_nb = 1.0 / n_dot_nb;
                double l = std::min(snow.sidewall, e * inv_nb);
                double z_top = std::max(0.0, e - l * n_dot_nb);
                double z_pts[144];
                int n_z = 0;
                z_pts[n_z++] = z_top;
                z_pts[n_z++] = e;

                for (int k = 0; k < 4; ++k) {
                    if (!wps[k]) continue;
                    for (int si = 0; si < wps[k]->n_segs; ++si) {
                        double za = wps[k]->segs[si].z0;
                        double zb = wps[k]->segs[si].z1;
                        if (za > z_top + 1e-13 && za < e - 1e-13 && n_z < 144) z_pts[n_z++] = za;
                        if (zb > z_top + 1e-13 && zb < e - 1e-13 && n_z < 144) z_pts[n_z++] = zb;
                    }
                }
                const WallProfile1D* sw_w = (swept && swept->has_wall) ? &swept->wall_z : nullptr;
                if (sw_w) {
                    for (int si = 0; si < sw_w->n_segs; ++si) {
                        double za = sw_w->segs[si].z0;
                        double zb = sw_w->segs[si].z1;
                        if (za > z_top + 1e-13 && za < e - 1e-13 && n_z < 144) z_pts[n_z++] = za;
                        if (zb > z_top + 1e-13 && zb < e - 1e-13 && n_z < 144) z_pts[n_z++] = zb;
                    }
                }
                sort_small(z_pts, n_z);
                int u_z = 0;
                for (int i = 0; i < n_z; ++i) {
                    if (u_z == 0 || z_pts[i] > z_pts[u_z - 1] + 1e-11) z_pts[u_z++] = z_pts[i];
                }

                auto y_wall = [&](double z) { return -(e - z) * tan_eff; };
                int cur_zi[4] = {0, 0, 0, 0};
                int sw_zi = 0;

                for (int i = 0; i + 1 < u_z; ++i) {
                    double za = z_pts[i], zb = z_pts[i + 1];
                    double zmid = 0.5 * (za + zb);
                    double ya = y_wall(za), yb = y_wall(zb);

                    double w_act = 0.0, ma_sum = 0.0, mb_sum = 0.0;
                    for (int k = 0; k < 4; ++k) {
                        if (!wps[k]) continue;
                        const auto& pr = *wps[k];
                        int& si = cur_zi[k];
                        while (si < pr.n_segs && pr.segs[si].z1 < zmid) ++si;
                        if (si < pr.n_segs && zmid >= pr.segs[si].z0) {
                            const auto& sg = pr.segs[si];
                            w_act += weights[k];
                            ma_sum += weights[k] * (sg.eval(za) - w_shifts[k]);
                            mb_sum += weights[k] * (sg.eval(zb) - w_shifts[k]);
                        }
                    }

                    bool has_sw = false;
                    double swa = 0.0, swb = 0.0;
                    if (sw_w) {
                        while (sw_zi < sw_w->n_segs && sw_w->segs[sw_zi].z1 < zmid) ++sw_zi;
                        if (sw_zi < sw_w->n_segs && zmid >= sw_w->segs[sw_zi].z0) {
                            has_sw = true;
                            swa = sw_w->segs[sw_zi].eval(za);
                            swb = sw_w->segs[sw_zi].eval(zb);
                        }
                    }

                    double w_fresh = std::max(0.0, 1.0 - w_act);
                    if (w_fresh > 1e-15) {
                        double f_tmp = 0.0, m_tmp = 0.0;
                        integrate_wall_piece_z(za, zb, e, inv_nb, ya, yb, has_sw, swa, swb,
                                               ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                        Fw1 += w_fresh * f_tmp;
                        Mw1 += w_fresh * m_tmp;
                    }
                    if (w_act > 1e-15) {
                        double ma = ma_sum / w_act;
                        double mb = mb_sum / w_act;
                        double f_tmp = 0.0, m_tmp = 0.0;
                        if (!has_sw) {
                            integrate_wall_piece_z(za, zb, e, inv_nb, ya, yb, true, ma, mb,
                                                   ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                        } else {
                            // Exact min(m_tr(z), m_sw(z)) on [za, zb]
                            double d0 = swa - ma;
                            double d1 = swb - mb;
                            if (d0 >= 0.0 && d1 >= 0.0) {
                                integrate_wall_piece_z(za, zb, e, inv_nb, ya, yb, true, ma, mb,
                                                       ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                            } else if (d0 <= 0.0 && d1 <= 0.0) {
                                integrate_wall_piece_z(za, zb, e, inv_nb, ya, yb, true, swa, swb,
                                                       ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                            } else {
                                double t = d0 / (d0 - d1);
                                double zc = za + t * (zb - za);
                                double yc = ya + t * (yb - ya);
                                double mc = ma + t * (mb - ma);
                                if (d0 < 0.0) {
                                    integrate_wall_piece_z(za, zc, e, inv_nb, ya, yc, true, swa, mc,
                                                           ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                                    integrate_wall_piece_z(zc, zb, e, inv_nb, yc, yb, true, mc, mb,
                                                           ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                                } else {
                                    integrate_wall_piece_z(za, zc, e, inv_nb, ya, yc, true, ma, mc,
                                                           ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                                    integrate_wall_piece_z(zc, zb, e, inv_nb, yc, yb, true, mc, swb,
                                                           ca, snow.H, snow.S0, K, f_tmp, m_tmp);
                                }
                            }
                        }
                        Fw1 += w_act * f_tmp;
                        Mw1 += w_act * m_tmp;
                    }
                }
            }

            if (Fw1 > wr2.Fw) {
                out_Fw = Fw1 - wr2.Fw;
                out_Mw = std::max(0.0, Mw1 - wr2.Mw);
            }
        }
    }

    // Stamp a single world node (ix, iy) with the cross-section and optional swept path
    void stamp_node(int32_t ix, int32_t iy, double ex0, double ey0, double ux, double uy,
                    double e, double a, double n_dot_nb, double tan_eff,
                    double W, double sidewall, bool was_in_air,
                    const SweptStripData* swept = nullptr) {
        if (!memory || e <= 0.0 || W <= 0.0) return;
        double sa = std::sin(a);
        double ca = std::cos(a);
        double w = (a < kFlatTol || sa < 1e-12) ? W : std::min(W, e / sa);
        double bx = ca * ux;
        double by = ca * uy;

        TrenchNode& node = get_mut_node(ix, iy);
        bool undisturbed = !node_has_pressed_in(&node, ex0, ey0, bx, by, w);

        TrenchLayer* target = nullptr;
        if (!node.has_layer0) {
            node.has_layer0 = true;
            node.layer0.ex = ux;
            node.layer0.ey = uy;
            node.layer0.profile.clear();
            node.layer0.wall_pos.clear();
            node.layer0.wall_neg.clear();
            target = &node.layer0;
        } else {
            double best_dot = 0.985;
            double d0 = std::abs(node.layer0.ex * ux + node.layer0.ey * uy);
            if (d0 > best_dot) {
                best_dot = d0;
                target = &node.layer0;
            }
            for (auto& lay : node.extra_layers) {
                double d = std::abs(lay.ex * ux + lay.ey * uy);
                if (d > best_dot) {
                    best_dot = d;
                    target = &lay;
                }
            }
            if (!target) {
                TrenchLayer lay;
                lay.ex = ux;
                lay.ey = uy;
                node.extra_layers.push_back(lay);
                target = &node.extra_layers.back();
            }
        }

        // Stamp swept base segments (if provided) + current end base
        double u_edge = ex0 * target->ex + ey0 * target->ey;
        double sl_r = bx * target->ex + by * target->ey;
        if (swept && swept->has_base) {
            for (int si = 0; si < swept->base_r.n_segs; ++si) {
                const auto& sg = swept->base_r.segs[si];
                double ua = u_edge + sl_r * sg.y0;
                double ub = u_edge + sl_r * sg.y1;
                if (ua <= ub) target->profile.stamp_segment(ua, ub, sg.z0, sg.z1);
                else target->profile.stamp_segment(ub, ua, sg.z1, sg.z0);
            }
        }
        double u1 = u_edge + sl_r * w;
        double z1 = std::max(0.0, e - w * sa);
        if (u_edge <= u1) target->profile.stamp_segment(u_edge, u1, e, z1);
        else target->profile.stamp_segment(u1, u_edge, z1, e);

        // Update per-depth wall memory (restarting ONLY if coming from air onto completely unpressed base)
        double dot_dir = ux * target->ex + uy * target->ey;
        WallProfile1D& wp = (dot_dir >= 0.0) ? target->wall_pos : target->wall_neg;
        double y_shift = (dot_dir >= 0.0) ? u_edge : -u_edge;
        if (was_in_air && undisturbed) {
            wp.clear();
        }
        if (swept && swept->has_wall) {
            for (int si = 0; si < swept->wall_z.n_segs; ++si) {
                const auto& sg = swept->wall_z.segs[si];
                wp.stamp_segment(sg.z0, sg.z1, sg.y0 + y_shift, sg.y1 + y_shift);
            }
        }
        if (sidewall > 0.0 && n_dot_nb >= kFlatTol) {
            double l = std::min(sidewall, e / n_dot_nb);
            double z_top = std::max(0.0, e - l * n_dot_nb);
            double y_top = y_shift - (e - z_top) * tan_eff;
            wp.stamp_segment(z_top, e, y_top, y_shift);
        }
    }

    // Compute compaction work along a cross-section line from (x0,y0) to (x1,y1) in snow plane (J per m of track).
    double cross_section_compaction_J_per_m(double x0, double y0, double x1, double y1,
                                            int n_samples, double H, double S0) const {
        if (n_samples < 2 || !memory) return 0.0;
        double len = std::hypot(x1 - x0, y1 - y0);
        double ds = len / n_samples;
        double zs = (H > 0.0) ? (S0 / H) : 1e30;
        auto I0_fn = [&](double z) {
            if (z <= 0.0) return 0.0;
            if (z <= zs) return 0.5 * H * z * z;
            return 0.5 * H * zs * zs + S0 * (z - zs);
        };
        double total = 0.0;
        for (int i = 0; i < n_samples; ++i) {
            double t = (i + 0.5) / n_samples;
            double px = x0 + t * (x1 - x0);
            double py = y0 + t * (y1 - y0);
            double z = eval_zmax_point(px, py);
            total += ds * I0_fn(z);
        }
        return total;
    }

    double total_compaction_work(double H, double S0) const {
        (void)H; (void)S0;
        return 0.0;
    }
};

} // namespace core_b
