#pragma once

#include "contact.hpp"
#include "vec3.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <unordered_map>
#include <vector>

namespace core_b {

// World-space 2-D bilinear spatial-hash grid of exact cross-section trench profiles.
// Nodes sit at (ix * h_c, iy * h_c) in Snow frame S.
// Each node stores TrenchProfile1D in GLOBAL cross-track coordinate u = px * ex + py * ey
// so bilinear interpolation across the 4 surrounding world nodes is 100% C0-continuous
// in (x_S, y_S) with ZERO lateral blurring and ZERO cell-boundary sawtooth!
struct TrenchLayer {
    double ex = 0.0, ey = 1.0; // unit lateral vector in snow plane
    TrenchProfile1D profile;   // z_max(u) where u = x_s * ex + y_s * ey (GLOBAL)
};

struct CellWallMem {
    bool active = false;
    double wx = 0.0, wy = 0.0; // global snow-plane coords of remembered edge
    double e = 0.0;            // remembered depth
};

// Zero-heap-allocation node for single-direction tracks (99.99% of nodes),
// with extra_layers only allocated when a crossing track passes at > 10 deg.
struct TrenchNode {
    bool has_layer0 = false;
    TrenchLayer layer0;
    std::vector<TrenchLayer> extra_layers;
    CellWallMem wall_r; // s = +1 (right edge)
    CellWallMem wall_l; // s = -1 (left edge)
};

struct NodeQuad {
    int32_t ix = 0, iy = 0;
    const TrenchNode* n[4] = {nullptr, nullptr, nullptr, nullptr};
    bool valid = false;
};

inline int64_t pack_node_key(int32_t ix, int32_t iy) {
    uint64_t hi = static_cast<uint64_t>(static_cast<uint32_t>(ix)) << 32;
    uint64_t lo = static_cast<uint64_t>(static_cast<uint32_t>(iy));
    return static_cast<int64_t>(hi | lo);
}

struct WorldTrench {
    double cell_size = 0.008;
    bool memory = true;
    std::unordered_map<int64_t, TrenchNode> committed;
    std::unordered_map<int64_t, TrenchNode> overlay;
    const std::unordered_map<int64_t, TrenchNode>* read_overlay = nullptr;

    void reset(double cell_size_, bool memory_) {
        cell_size = cell_size_;
        memory = memory_;
        committed.clear();
        overlay.clear();
        read_overlay = nullptr;
    }

    void clear_overlay() {
        overlay.clear();
    }

    void commit_overlay() {
        for (auto& kv : overlay) {
            committed[kv.first] = std::move(kv.second);
        }
        overlay.clear();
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

    // Bilinearly interpolated z_max at world snow-plane point (px, py)
    double eval_zmax_point(double px, double py) const { return eval_zmax_from(px, py, px, py); }

    // Same point, read from the nodes around (nx, ny). A track is stored in the nodes under the ski's centre line, as a profile that reaches out to the edges.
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

    static void query_node_base(const TrenchNode* node, double ex0, double ey0,
                                double bx, double by, double e, double a, double w,
                                double S, const SnowParams& snow, const FreshBaseResult& fresh,
                                double& out_F, double& out_M) {
        if (!node || !node->has_layer0) {
            out_F = fresh.Fb;
            out_M = fresh.Mb;
            return;
        }
        double sa = std::sin(a);
        double z1 = std::max(0.0, e - w * sa);
        double K = snow.K_unload();
        if (node->extra_layers.empty()) {
            const auto& lay = node->layer0;
            double u0 = ex0 * lay.ex + ey0 * lay.ey;
            double sl = bx * lay.ex + by * lay.ey;
            if (std::abs(sl) > 1e-10) {
                double ua = u0;
                double ub = u0 + sl * w;
                double inv_sl = 1.0 / std::abs(sl);
                if (ua < ub) {
                    lay.profile.integrate_base(ua, ub, e, z1, 0.0, w, inv_sl,
                                               snow.H, S, snow.S0, K, out_F, out_M);
                } else {
                    lay.profile.integrate_base(ub, ua, z1, e, w, 0.0, inv_sl,
                                               snow.H, S, snow.S0, K, out_F, out_M);
                }
                return;
            }
        }
        TrenchProfile1D local_prof;
        add_layer_to_r(node->layer0, ex0, ey0, bx, by, w, local_prof);
        for (const auto& lay : node->extra_layers) {
            add_layer_to_r(lay, ex0, ey0, bx, by, w, local_prof);
        }
        local_prof.integrate_base(0.0, w, e, z1, 0.0, w, 1.0,
                                  snow.H, S, snow.S0, K, out_F, out_M);
    }

    // Combined 2-D bilinear query of BOTH base and wall contact in a single 4-node lookup
    // (zero hash lookups when `cached` matches the grid cell!).
    void query_contact(double lx, double ly, double ex0, double ey0, double ux, double uy,
                       double e, double a, double W, double S, double s_sign, bool was_in_air,
                       double v_t, const SnowParams& snow,
                       double& out_Fb, double& out_Mb, double& out_wetted,
                       double& out_Fw, double& out_wcop,
                       const NodeQuad* cached = nullptr) const {
        out_Fb = 0.0;
        out_Mb = 0.0;
        out_wetted = 0.0;
        out_Fw = 0.0;
        out_wcop = 0.0;
        if (e <= 0.0 || W <= 0.0) return;

        double sa = std::sin(a);
        double ca = std::cos(a);
        double w = (a < kFlatTol || sa < 1e-12) ? W : std::min(W, e / sa);
        out_wetted = w;

        FreshBaseResult fresh = fresh_base(e, a, W, snow.H, S);
        FreshWallResult wr = fresh_wall(e, a, snow.sidewall, snow.H, snow.S0);
        double e2 = std::max(0.0, e - W * sa);
        double Fw_other = (e2 > 0.0) ? fresh_wall(e2, a, snow.sidewall, snow.H, snow.S0).Fw : 0.0;
        double Fw_net = std::max(0.0, wr.Fw - Fw_other);
        out_wcop = wr.cop;

        if (!memory) {
            out_Fb = fresh.Fb;
            out_Mb = fresh.Mb;
            if (Fw_net > 0.0) {
                out_Fw = Fw_net * std::tanh(std::max(0.0, -v_t) / kV0);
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

        // Fast path: all 4 surrounding nodes are untouched fresh snow
        bool any_base_hist = false;
        for (int k = 0; k < 4; ++k) {
            if (weights[k] > 0.0 && nodes[k] && nodes[k]->has_layer0) {
                any_base_hist = true;
                break;
            }
        }

        if (!any_base_hist) {
            out_Fb = fresh.Fb;
            out_Mb = fresh.Mb;
        } else {
            // Bilinearly interpolate the trench depth profile z_max(r) = sum_k w_k * z_max_k(r)
            // BEFORE applying the nonlinear unloading cliff (eliminates O(h_c) Jensen force loss!).
            struct NodeRView {
                bool active = false;
                double w_node = 0.0;
                const TrenchProfile1D* prof = nullptr;
                double u0 = 0.0, sl = 1.0; // u(r) = u0 + sl * r
                TrenchProfile1D fallback;
            };
            NodeRView views[4];
            double r_pts[256];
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
                    add_layer_to_r(node->layer0, ex0, ey0, bx, by, w, vw.fallback);
                    for (const auto& lay : node->extra_layers) {
                        add_layer_to_r(lay, ex0, ey0, bx, by, w, vw.fallback);
                    }
                    vw.prof = &vw.fallback;
                    vw.u0 = 0.0;
                    vw.sl = 1.0;
                }
                double inv_sl = 1.0 / vw.sl;
                for (int si = 0; si < vw.prof->n_segs; ++si) {
                    const auto& sg = vw.prof->segs[si];
                    double ra = (sg.y0 - vw.u0) * inv_sl;
                    double rb = (sg.y1 - vw.u0) * inv_sl;
                    if (ra > 1e-13 && ra < w - 1e-13 && n_pts < 256) r_pts[n_pts++] = ra;
                    if (rb > 1e-13 && rb < w - 1e-13 && n_pts < 256) r_pts[n_pts++] = rb;
                }
            }

            std::sort(r_pts, r_pts + n_pts);
            int u_pts = 0;
            for (int i = 0; i < n_pts; ++i) {
                if (u_pts == 0 || r_pts[i] > r_pts[u_pts - 1] + 1e-13) {
                    r_pts[u_pts++] = r_pts[i];
                }
            }

            // Integrate p(z(r), z_max_interp(r)) exactly on each elementary linear interval [ra, rb]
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
                    for (int si = 0; si < pr.n_segs; ++si) {
                        const auto& sg = pr.segs[si];
                        if (umid < sg.y0) break;
                        if (umid <= sg.y1) {
                            double ua = vw.u0 + vw.sl * ra;
                            double ub = vw.u0 + vw.sl * rb;
                            zma += vw.w_node * sg.eval(ua);
                            zmb += vw.w_node * sg.eval(ub);
                            break;
                        }
                    }
                }
                double za = e - ra * sa;
                double zb = std::max(0.0, e - rb * sa);
                integrate_piece_r(ra, rb, za, zb, zma, zmb, snow.H, S, snow.S0, K, out_Fb, out_Mb);
            }
        }

        // Wall contact: bilinearly interpolate signed wall gap across active nodes (cancels O(h_c) phase error!)
        if (Fw_net > 0.0) {
            double w_fresh = 0.0;
            double w_act = 0.0;
            double gap_sum = 0.0;
            for (int k = 0; k < 4; ++k) {
                double wk = weights[k];
                if (wk <= 0.0) continue;
                const TrenchNode* node = nodes[k];
                if (!node) {
                    w_fresh += wk;
                    continue;
                }
                if (was_in_air && eval_node_zmax(node, ex0 + 1e-7 * ux, ey0 + 1e-7 * uy) <= 1e-15) {
                    w_fresh += wk;
                    continue;
                }
                const CellWallMem& wm = (s_sign > 0.0) ? node->wall_r : node->wall_l;
                if (!wm.active) {
                    w_fresh += wk;
                    continue;
                }
                double dy_out = (ex0 - wm.wx) * ux + (ey0 - wm.wy) * uy;
                double gap = dy_out * ca - (e - wm.e) * sa;
                w_act += wk;
                gap_sum += wk * gap;
            }
            out_Fw = w_fresh * Fw_net;
            if (w_act > 0.0) {
                double gap_interp = gap_sum / w_act;
                if (gap_interp <= 0.0) {
                    out_Fw += w_act * Fw_net;
                } else {
                    out_Fw += w_act * std::max(0.0, Fw_net - K * wr.wetted * gap_interp);
                }
            }
        }
    }

    // Stamp a single world node (ix, iy) with the cross-section evaluated at its exact longitudinal position
    void stamp_node(int32_t ix, int32_t iy, double ex0, double ey0, double ux, double uy,
                    double e, double a, double W, double s_sign, bool was_in_air) {
        if (!memory || e <= 0.0 || W <= 0.0) return;
        double sa = std::sin(a);
        double ca = std::cos(a);
        double w = (a < kFlatTol || sa < 1e-12) ? W : std::min(W, e / sa);
        double bx = ca * ux;
        double by = ca * uy;

        TrenchNode& node = get_mut_node(ix, iy);
        bool undisturbed = (eval_node_zmax(&node, ex0 + 1e-7 * ux, ey0 + 1e-7 * uy) <= 1e-15);

        TrenchLayer* target = nullptr;
        if (!node.has_layer0) {
            node.has_layer0 = true;
            node.layer0.ex = ux;
            node.layer0.ey = uy;
            node.layer0.profile.clear();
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

        double u0 = ex0 * target->ex + ey0 * target->ey;
        double u1 = (ex0 + w * bx) * target->ex + (ey0 + w * by) * target->ey;
        double z1 = std::max(0.0, e - w * sa);
        if (u0 <= u1) {
            target->profile.stamp_segment(u0, u1, e, z1);
        } else {
            target->profile.stamp_segment(u1, u0, z1, e);
        }

        // Update wall memory
        CellWallMem& wm = (s_sign > 0.0) ? node.wall_r : node.wall_l;
        if (!wm.active || (was_in_air && undisturbed)) {
            wm.active = true;
            wm.wx = ex0;
            wm.wy = ey0;
            wm.e = e;
        } else {
            double dy_out = (ex0 - wm.wx) * ux + (ey0 - wm.wy) * uy;
            double gap = dy_out * ca - (e - wm.e) * sa;
            if (gap <= 0.0) {
                wm.wx = ex0;
                wm.wy = ey0;
                wm.e = e;
            }
        }
    }

    // Compute compaction work along a cross-section line from (x0,y0) to (x1,y1) in snow plane (J per m of track).
    // Uses the bilinear world nodes at the slice midpoint (which sits on the stamped ski axis) to evaluate
    // the full cross-track trench profile z_max(u) across the entire slice width.
    double cross_section_compaction_J_per_m(double x0, double y0, double x1, double y1,
                                            int n_samples, double H, double S0) const {
        if (n_samples < 2 || !memory) return 0.0;
        double xm = 0.5 * (x0 + x1);
        double ym = 0.5 * (y0 + y1);
        double fx = xm / cell_size;
        double fy = ym / cell_size;
        int32_t ix = static_cast<int32_t>(std::floor(fx));
        int32_t iy = static_cast<int32_t>(std::floor(fy));
        double wx = fx - ix;
        double wy = fy - iy;
        const double weights[4] = {
            (1.0 - wx) * (1.0 - wy),
            wx * (1.0 - wy),
            (1.0 - wx) * wy,
            wx * wy
        };
        const TrenchNode* nodes[4] = {
            find_node(ix, iy),
            find_node(ix + 1, iy),
            find_node(ix, iy + 1),
            find_node(ix + 1, iy + 1)
        };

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
            double z = 0.0;
            for (int k = 0; k < 4; ++k) {
                if (weights[k] > 0.0 && nodes[k]) {
                    z += weights[k] * eval_node_zmax(nodes[k], px, py);
                }
            }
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
