#pragma once

#include "beam.hpp"
#include "contact.hpp"
#include "solver.hpp"
#include "vec3.hpp"

#include <algorithm>
#include <cmath>
#include <utility>
#include <vector>

namespace core_b {

// ============================================================================
// Monolithic Steady-State Solvers: steady_skid & steady_carve
// (SPEC 4.5 + Snow Law 2.3 + interface rulings #297, #357, #364, #369, #466)
// Zero ski mass, flat plane, snow history swept from tip to tail for the
// current trial. Continuation selects a root. Even a small Newton residual
// does not establish that a travelling ski would reach the same root.
// ============================================================================

inline Quat make_exact_edge_attack_quat(double edge, double attack, double pitch) {
    Vec3 u_par{std::cos(attack), std::sin(attack), 0.0};
    Vec3 h{-std::sin(attack), std::cos(attack), 0.0};
    Vec3 n{0.0, 0.0, 1.0};
    double cp = std::cos(pitch), sp = std::sin(pitch);
    Vec3 x_K = cp * u_par - sp * n;
    Vec3 w_vec = sp * u_par + cp * n;
    double s_phi = std::clamp(std::sin(edge) / std::max(cp, 1e-8), -0.999999, 0.999999);
    double c_phi = std::sqrt(std::max(0.0, 1.0 - s_phi * s_phi));
    Vec3 y_K = c_phi * h + s_phi * w_vec;
    Vec3 z_K = cross(x_K, y_K);
    return quat_from_axes(x_K, y_K, z_K);
}

// Least-squares circle fit (Kasa + Gauss-Newton refinement) on 2-D points (x_i, y_i)
inline double fit_circle_radius(const std::vector<std::pair<double, double>>& pts) {
    size_t m = pts.size();
    if (m < 3) return 1e6;
    double mx = 0.0, my = 0.0;
    for (auto [x, y] : pts) { mx += x; my += y; }
    mx /= m; my /= m;

    double A[3][3] = {}, b[3] = {};
    for (auto [x, y] : pts) {
        double u = x - mx, v = y - my;
        double r2 = u * u + v * v;
        double row[3] = {2.0 * u, 2.0 * v, 1.0};
        for (int i = 0; i < 3; ++i) {
            b[i] += row[i] * r2;
            for (int j = 0; j < 3; ++j) A[i][j] += row[i] * row[j];
        }
    }
    double sol[3] = {};
    if (!solve3x3(A, b, sol)) return 1e6;
    double uc = sol[0], vc = sol[1];
    double R = std::sqrt(std::max(0.0, sol[2] + uc * uc + vc * vc));

    for (int it = 0; it < 12; ++it) {
        double H[3][3] = {}, g[3] = {};
        for (auto [x, y] : pts) {
            double u = x - mx - uc, v = y - my - vc;
            double d = std::sqrt(u * u + v * v);
            if (d < 1e-12) continue;
            double res = d - R;
            double J[3] = {-u / d, -v / d, -1.0};
            for (int i = 0; i < 3; ++i) {
                g[i] -= J[i] * res;
                for (int j = 0; j < 3; ++j) H[i][j] += J[i] * J[j];
            }
        }
        double step[3] = {};
        if (!solve3x3(H, g, step)) break;
        uc += step[0]; vc += step[1]; R += step[2];
        if (std::abs(step[0]) + std::abs(step[1]) + std::abs(step[2]) < 1e-13) break;
    }
    return std::abs(R);
}

// Dense partial-pivoted Gaussian elimination (A is row-major n x n, modified in place)
inline bool solve_dense(int n, std::vector<double>& A, std::vector<double>& b, std::vector<double>& x) {
    x.assign(n, 0.0);
    for (int k = 0; k < n; ++k) {
        int piv = k;
        double best = std::abs(A[static_cast<size_t>(k) * n + k]);
        for (int i = k + 1; i < n; ++i) {
            double v = std::abs(A[static_cast<size_t>(i) * n + k]);
            if (v > best) { best = v; piv = i; }
        }
        if (best < 1e-22) return false;
        if (piv != k) {
            for (int j = k; j < n; ++j) {
                std::swap(A[static_cast<size_t>(k) * n + j], A[static_cast<size_t>(piv) * n + j]);
            }
            std::swap(b[k], b[piv]);
        }
        double inv_akk = 1.0 / A[static_cast<size_t>(k) * n + k];
        for (int i = k + 1; i < n; ++i) {
            double f = A[static_cast<size_t>(i) * n + k] * inv_akk;
            if (f == 0.0) continue;
            double* row_i = &A[static_cast<size_t>(i) * n];
            const double* row_k = &A[static_cast<size_t>(k) * n];
            for (int j = k + 1; j < n; ++j) row_i[j] -= f * row_k[j];
            b[i] -= f * b[k];
        }
    }
    for (int i = n - 1; i >= 0; --i) {
        double s = b[i];
        const double* row_i = &A[static_cast<size_t>(i) * n];
        for (int j = i + 1; j < n; ++j) s -= row_i[j] * x[j];
        x[i] = s / row_i[i];
    }
    return true;
}

struct SteadyStripMeta {
    int e = 0;
    double xi = 0.0;
    double Lq = 0.0;
    double xp = 0.0;
    double b = 0.0, b_dx = 0.0, h0 = 0.0, h0_dx = 0.0;
    double N_h[4] = {};
    double order_key = 0.0;
};

struct SweepSnap {
    ExactTrench1D prof;
    ExactWall1D wall_r, wall_l;
    Vec3 snow_F{0.0, 0.0, 0.0};
    Vec3 snow_M{0.0, 0.0, 0.0};
    std::vector<double> f_dof;
};

struct SteadyEvalOut {
    Vec3 snow_F{0.0, 0.0, 0.0};
    Vec3 snow_M{0.0, 0.0, 0.0};
    std::vector<double> f_dof;
    double depth_boot = 0.0;
    double outward_slip_ratio = 0.0;
    std::vector<std::pair<double, double>> boot_to_tail_edge;
    std::vector<double> node_x, node_w, node_tau, node_e, node_p;
};

// Build sorted fine snow sub-strips (independent of beam nodes, default ~4 mm)
inline void build_steady_strips(const SkiBeam& beam, const SolePose& pose, const std::vector<double>& q,
                                double strip_spacing, std::vector<SteadyStripMeta>& strips,
                                std::vector<int>& first_idx_for_node) {
    // A beam refinement must not also shift the snow stations. Keep at
    // least four samples per element for the Hermite shape functions.
    const double length = beam.ski.length();
    const int n_tot = std::max(4 * (beam.N - 1),
                               static_cast<int>(std::lround(length / std::max(1e-4, strip_spacing))));
    strips.clear();
    strips.reserve(n_tot);

    Vec3 x_K, y_K, z_K;
    qaxes(pose.q, x_K, y_K, z_K);
    Vec3 n{0.0, 0.0, 1.0};

    double om_z = pose.w.z;
    bool is_turn = (std::abs(om_z) > 1e-5);
    double cx = 0.0, cy = 0.0;
    Vec3 v_hat{1.0, 0.0, 0.0};
    if (is_turn) {
        cx = pose.p.x - pose.v.y / om_z;
        cy = pose.p.y + pose.v.x / om_z;
    } else {
        double vn = std::hypot(pose.v.x, pose.v.y);
        if (vn > 1e-12) v_hat = {pose.v.x / vn, pose.v.y / vn, 0.0};
    }
    double phi_sole = is_turn ? std::atan2(pose.p.y - cy, pose.p.x - cx) : 0.0;
    const double Lq = length / n_tot;
    for (int k = 0; k < n_tot; ++k) {
        const double u = (k + 0.5) * (beam.N - 1) / n_tot;
        const int e = static_cast<int>(u);
        SteadyStripMeta m;
        m.e = e;
        m.xi = u - e;
        m.Lq = Lq;
        m.xp = beam.ski.tail + (k + 0.5) * Lq;
        m.b = beam.ski.half_width(m.xp);
        m.b_dx = beam.ski.half_width_dx(m.xp);
        m.h0 = beam.ski.rest_height(m.xp);
        m.h0_dx = beam.ski.rest_height_dx(m.xp);
        hermite_N(m.xi, beam.he, m.N_h);

        double w, dw, tau, dtau;
        beam.eval_elem(q, e, m.xi, w, dw, tau, dtau);
        Vec3 r_c = pose.p + m.xp * x_K + (w + m.h0) * z_K;
        Vec3 c0 = std::cos(tau) * y_K + std::sin(tau) * z_K;
        double s = (dot(n, c0) >= 0.0) ? 1.0 : -1.0;
        Vec3 r_e = r_c - (s * m.b) * c0;

        if (is_turn) {
            double phi = std::atan2(r_e.y - cy, r_e.x - cx) - phi_sole;
            while (phi > kPi) phi -= 2.0 * kPi;
            while (phi < -kPi) phi += 2.0 * kPi;
            m.order_key = (om_z > 0.0) ? phi : -phi;
        } else {
            m.order_key = r_e.x * v_hat.x + r_e.y * v_hat.y;
        }
        strips.push_back(m);
    }

    std::sort(strips.begin(), strips.end(), [](const SteadyStripMeta& a, const SteadyStripMeta& b) {
        return a.order_key > b.order_key;
    });

    first_idx_for_node.assign(beam.N, n_tot);
    for (int idx = 0; idx < n_tot; ++idx) {
        int e = strips[idx].e;
        first_idx_for_node[e] = std::min(first_idx_for_node[e], idx);
        first_idx_for_node[e + 1] = std::min(first_idx_for_node[e + 1], idx);
    }
}

// Sweep sorted strips from start_idx..n_tot-1 with Snow Law 2.3 (ExactWall1D, n.n_b, exact M1-M2)
inline SteadyEvalOut sweep_steady_strips(const SkiBeam& beam, const SnowParams& snow,
                                         const SolePose& pose, const std::vector<double>& q,
                                         const std::vector<SteadyStripMeta>& strips,
                                         int start_idx = 0,
                                         const SweepSnap* init_snap = nullptr,
                                         std::vector<SweepSnap>* save_snaps = nullptr,
                                         const std::vector<int>* snap_at_idx = nullptr,
                                         bool want_details = false,
                                         double K_un_override = -1.0) {
    SteadyEvalOut out;
    ExactTrench1D prof;
    ExactWall1D wall_r, wall_l;
    if (init_snap) {
        prof = init_snap->prof;
        wall_r = init_snap->wall_r;
        wall_l = init_snap->wall_l;
        out.snow_F = init_snap->snow_F;
        out.snow_M = init_snap->snow_M;
        out.f_dof = init_snap->f_dof;
    } else {
        out.f_dof.assign(beam.ndof, 0.0);
    }

    Vec3 x_K, y_K, z_K;
    qaxes(pose.q, x_K, y_K, z_K);
    Vec3 n{0.0, 0.0, 1.0};

    double om_z = pose.w.z;
    bool is_turn = (std::abs(om_z) > 1e-5);
    double cx = 0.0, cy = 0.0;
    Vec3 v_hat{1.0, 0.0, 0.0};
    Vec3 v_left{0.0, 1.0, 0.0};
    double speed = std::hypot(pose.v.x, pose.v.y);
    if (is_turn) {
        cx = pose.p.x - pose.v.y / om_z;
        cy = pose.p.y + pose.v.x / om_z;
    } else if (speed > 1e-12) {
        v_hat = {pose.v.x / speed, pose.v.y / speed, 0.0};
        v_left = {-v_hat.y, v_hat.x, 0.0};
    }

    double K_un = (K_un_override > 0.0) ? K_un_override : snow.K_unload();
    int n_tot = static_cast<int>(strips.size());

    if (save_snaps && snap_at_idx) {
        save_snaps->resize(beam.N);
    }
    std::vector<double> p_lump;
    if (want_details) {
        p_lump.assign(beam.N, 0.0);
    }
    double slip_num = 0.0, slip_den = 0.0;

    for (int idx = start_idx; idx < n_tot; ++idx) {
        if (save_snaps && snap_at_idx) {
            for (int node_i = 0; node_i < beam.N; ++node_i) {
                if ((*snap_at_idx)[node_i] == idx) {
                    (*save_snaps)[node_i] = {prof, wall_r, wall_l, out.snow_F, out.snow_M, out.f_dof};
                }
            }
        }

        const auto& st = strips[idx];
        double w, dw, tau, dtau;
        beam.eval_elem(q, st.e, st.xi, w, dw, tau, dtau);
        double b = st.b;
        double W = 2.0 * b;

        Vec3 d_c = st.xp * x_K + (w + st.h0) * z_K;
        double ct = std::cos(tau), sn = std::sin(tau);
        Vec3 c0 = ct * y_K + sn * z_K;
        Vec3 dc0 = -sn * y_K + ct * z_K;
        double nc0 = dot(n, c0);
        double s = (nc0 >= 0.0) ? 1.0 : -1.0;
        Vec3 d_e = d_c - (s * b) * c0;
        Vec3 r_e = pose.p + d_e;
        double depth = -r_e.z;
        if (depth <= 0.0) continue;

        double a0 = std::asin(std::clamp(std::abs(nc0), 0.0, 1.0));
        double sa0 = std::sin(a0);
        double w0 = (a0 < kFlatTol || sa0 < 1e-12) ? W : std::min(W, depth / sa0);
        double kappa = std::min(1.0, 4.0 * (1.0 - w0 / W));

        Vec3 rc_dx = x_K + (dw + st.h0_dx) * z_K;
        const Vec3 tangent = rc_dx - (s * kappa) * (st.b_dx * c0 + b * dtau * dc0);
        const double ds = st.Lq * norm(tangent);  // SPEC 4.4, per metre of loaded edge
        Vec3 t = normalized(tangent);
        Vec3 c = normalized(c0 - dot(c0, t) * t);
        double nc = dot(n, c);
        s = (nc >= 0.0) ? 1.0 : -1.0;
        double a = std::asin(std::clamp(std::abs(nc), 0.0, 1.0));
        double ca = std::cos(a), sa = std::sin(a);

        Vec3 n_b = cross(t, c);
        Vec3 n_w = s * c;
        Vec3 nt = cross(n, t);
        double nt_n = norm(nt);
        Vec3 m = (nt_n > 1e-12) ? ((-s / nt_n) * nt) : (-s * Vec3{0.0, 1.0, 0.0});

        Vec3 u_e = pose.v + cross(pose.w, d_e);
        double v_out = -dot(u_e, m);
        double v_sink = -dot(u_e, n);
        double v_c = cutting_speed(v_out, v_sink, a);
        double v_t = dot(u_e, n_w);
        double v_g = dot(u_e, t);
        double S = snow.strength(a, v_c);

        double w_wet = (a < kFlatTol || sa < 1e-12) ? W : std::min(W, depth / sa);
        Vec3 r_top = r_e + (s * w_wet) * c;

        auto cross_coord = [&](const Vec3& pt) {
            if (is_turn) return std::hypot(pt.x - cx, pt.y - cy);
            return pt.x * v_left.x + pt.y * v_left.y;
        };
        double u_edge = cross_coord(r_e);
        double u_top = cross_coord(r_top);

        double Fb = 0.0, Mb = 0.0;
        if (std::abs(u_top - u_edge) < 1e-12) {
            FreshBaseResult fr = fresh_base(depth, a, W, snow.H, S);
            Fb = fr.Fb;
            Mb = fr.Mb;
        } else {
            double z_top = std::max(0.0, depth - w_wet * sa);
            double inv_cos_eff = w_wet / std::abs(u_top - u_edge);
            if (u_edge < u_top) {
                prof.integrate_base(u_edge, u_top, depth, z_top, 0.0, w_wet, inv_cos_eff,
                                    snow.H, S, snow.S0, K_un, Fb, Mb);
                prof.stamp_segment(u_edge, u_top, depth, z_top);
            } else {
                prof.integrate_base(u_top, u_edge, z_top, depth, w_wet, 0.0, inv_cos_eff,
                                    snow.H, S, snow.S0, K_un, Fb, Mb);
                prof.stamp_segment(u_top, u_edge, z_top, depth);
            }
        }
        double r_b_cop = (Fb > 1e-15) ? (Mb / Fb) : 0.0;

        // Per-depth Wall force & exact M1 - M2 moment (SPEC 4.2 & 4.3, Snow Law 2.3)
        double n_dot_nb = std::max(0.0, dot(n, n_b));
        Vec3 c_par = n_w - dot(n_w, n) * n;
        double c_par_n = norm(c_par);
        Vec3 u_base = (c_par_n > 1e-10) ? (c_par / c_par_n) : (-m);
        double tan_eff = (n_dot_nb >= kFlatTol) ? (-dot(n_b, u_base) / n_dot_nb) : 0.0;

        double y_out = is_turn ? u_edge : (s * u_edge);
        if (is_turn) {
            Vec3 r_rad{r_e.x - cx, r_e.y - cy, 0.0};
            if (dot(r_rad, m) > 0.0) y_out = -u_edge;
        }
        ExactWall1D& wm = (s > 0.0) ? wall_r : wall_l;
        double Fw1 = 0.0, Mw1 = 0.0;
        wm.integrate_wall(depth, n_dot_nb, snow.sidewall, y_out, tan_eff, ca,
                          snow.H, snow.S0, K_un, Fw1, Mw1);
        if (snow.sidewall > 0.0 && n_dot_nb >= kFlatTol) {
            double l_w = std::min(snow.sidewall, depth / n_dot_nb);
            double z_top_w = std::max(0.0, depth - l_w * n_dot_nb);
            double y_top_w = y_out - (depth - z_top_w) * tan_eff;
            wm.stamp_segment(z_top_w, depth, y_top_w, y_out);
        }

        double e2 = std::max(0.0, depth - W * sa);
        FreshWallResult wr2 = (e2 > 0.0) ? fresh_wall_nb(e2, n_dot_nb, snow.sidewall, snow.H, snow.S0) : FreshWallResult{};
        double Fw = 0.0, Mw = 0.0;
        if (Fw1 > wr2.Fw) {
            Fw = Fw1 - wr2.Fw;
            Mw = std::max(0.0, Mw1 - wr2.Mw);
        }

        double T = traction_force(Fb, a, v_t, v_c, snow);
        double Fg = snow.mu * Fb * std::tanh(v_g / kV0);

        Vec3 f_b = Fb * n_b;
        Vec3 f_w = Fw * n_w;
        Vec3 f_T = -T * n_w;
        Vec3 f_g = -Fg * t;
        Vec3 f_tot = f_b + f_w + f_T + f_g;

        Vec3 d_b = d_e + (s * r_b_cop) * c;
        Vec3 m_sole = cross(d_b, f_b + f_T + f_g) + cross(d_e, f_w) + Mw * cross(n_b, n_w);

        double Q_w = dot(f_tot, z_K);
        double Q_tau = dot(f_b + f_T + f_g, (s * (r_b_cop - b)) * dc0) +
                       dot(f_w, (-s * b) * dc0) - Mw * dot(n_w, c0);

        int base = 3 * st.e;
        out.f_dof[base + 0] += ds * Q_w * st.N_h[0];
        out.f_dof[base + 1] += ds * Q_w * st.N_h[1];
        out.f_dof[base + 2] += ds * Q_tau * (1.0 - st.xi);
        out.f_dof[base + 3] += ds * Q_w * st.N_h[2];
        out.f_dof[base + 4] += ds * Q_w * st.N_h[3];
        out.f_dof[base + 5] += ds * Q_tau * st.xi;

        out.snow_F += ds * f_tot;
        out.snow_M += ds * m_sole;

        if (want_details) {
            p_lump[st.e] += ds * Q_w * (1.0 - st.xi);
            p_lump[st.e + 1] += ds * Q_w * st.xi;
            double fn_s = std::max(0.0, f_tot.z);
            slip_num += ds * fn_s * std::abs(v_out);
            slip_den += ds * fn_s;
            if (st.xp <= 1e-12) {
                out.boot_to_tail_edge.push_back({r_e.x, r_e.y});
            }
        }
    }

    if (want_details) {
        double wb, dwb, taub, dtaub;
        beam.eval_elem(q, beam.boot_elem, beam.boot_xi, wb, dwb, taub, dtaub);
        double bb = beam.ski.half_width(0.0);
        Vec3 c0b = std::cos(taub) * y_K + std::sin(taub) * z_K;
        double sb = (dot(n, c0b) >= 0.0) ? 1.0 : -1.0;
        Vec3 r_eb = pose.p + (wb + beam.ski.rest_height(0.0)) * z_K - (sb * bb) * c0b;
        out.depth_boot = -r_eb.z;
        out.outward_slip_ratio = (slip_den > 1e-9 && speed > 1e-9) ? (slip_num / (speed * slip_den)) : 0.0;

        out.node_x = beam.x;
        out.node_w.resize(beam.N);
        out.node_tau.resize(beam.N);
        out.node_e.resize(beam.N);
        out.node_p.resize(beam.N);
        for (int i = 0; i < beam.N; ++i) {
            double wi = q[3 * i], ti = q[3 * i + 2];
            out.node_w[i] = wi;
            out.node_tau[i] = ti;
            double bi = beam.half_w[i];
            Vec3 c0 = std::cos(ti) * y_K + std::sin(ti) * z_K;
            double si = (dot(n, c0) >= 0.0) ? 1.0 : -1.0;
            Vec3 re = pose.p + beam.x[i] * x_K + (wi + beam.h0[i]) * z_K - (si * bi) * c0;
            out.node_e[i] = -re.z;
            double lump_len = (i == 0 || i == beam.N - 1) ? (0.5 * beam.he) : beam.he;
            out.node_p[i] = p_lump[i] / lump_len;
        }
    }
    return out;
}

struct SteadySkidOut {
    double side = 0.0;
    double brake = 0.0;
    double yaw_moment = 0.0;
    double depth = 0.0;
    double residual = 0.0;
    std::vector<double> x, w, tau, e, p;
};

struct SteadyCarveOut {
    double radius = 0.0;
    double depth = 0.0;
    double twist_tip = 0.0;
    double twist_tail = 0.0;
    double outward_slip_ratio = 0.0;
    double residual = 0.0;
    std::vector<double> x, w, tau, e, p;
};

// Generic two-stage steady-state solver:
//   Stage A (optional): Fast damped alternating relaxation at smooth K_init (~50 ms)
//   Stage B: Exact monolithic direct Newton with K_unload homotopy + adaptive FD step to polish to < 1e-6
template <int MU, typename PoseFn, typename ForceResFn>
inline SteadyEvalOut solve_steady_monolithic(const SkiBeam& beam, const SnowParams& snow,
                                             double load, double s_sign, double strip_spacing,
                                             std::vector<double>& q, double lam[3], double u[MU],
                                             const double u_scale[MU], const double u_eps[MU],
                                             const double u_max_step[MU],
                                             PoseFn make_pose, ForceResFn eval_force_res,
                                             double& out_res_norm,
                                             bool skip_stage_a = false,
                                             bool direct_K_only = false,
                                             double hw_mult = 1.0,
                                             double target_tol = 1e-6) {
    int nd = beam.ndof;
    int M = nd + 3 + MU;
    double sF = std::max(1.0, load);
    double sM = std::max(1.0, 0.5 * load);
    const int stride = 2 * SkiBeam::kBW + 1;

    std::vector<double> col_sc(M, 1.0);
    for (int i = 0; i < beam.N; ++i) {
        col_sc[3 * i + 0] = 1e-2;
        col_sc[3 * i + 1] = 1e-1;
        col_sc[3 * i + 2] = 1e-1;
    }
    for (int c = 0; c < 3; ++c) col_sc[nd + c] = sF;
    for (int c = 0; c < MU; ++c) col_sc[nd + 3 + c] = u_scale[c];

    std::vector<double> row_sc(M, 1.0 / sF);
    for (int i = 0; i < beam.N; ++i) {
        row_sc[3 * i + 0] = 1.0 / sF;
        row_sc[3 * i + 1] = 1.0 / (sF * beam.he);
        row_sc[3 * i + 2] = 1.0 / (sF * 0.05);
    }
    for (int c = 0; c < 3; ++c) row_sc[nd + c] = 1e2;
    for (int c = 0; c < MU; ++c) row_sc[nd + 3 + c] = (c < 2) ? (1.0 / sF) : (1.0 / sM);

    std::vector<SteadyStripMeta> strips;
    std::vector<int> first_idx;
    std::vector<SweepSnap> snaps;

    auto eval_full_res = [&](const std::vector<double>& qv, const double lv[3], const double uv[MU],
                             std::vector<double>& R_raw, SteadyEvalOut& ev_out,
                             bool rebuild_strips, bool record_snaps, bool want_details,
                             double sp_override = -1.0, double K_override = -1.0) {
        SolePose pose = make_pose(uv);
        double sp = (sp_override > 0.0) ? sp_override : strip_spacing;
        if (rebuild_strips) {
            build_steady_strips(beam, pose, qv, sp, strips, first_idx);
        }
        ev_out = sweep_steady_strips(beam, snow, pose, qv, strips, 0, nullptr,
                                     record_snaps ? &snaps : nullptr,
                                     record_snaps ? &first_idx : nullptr, want_details, K_override);
        std::vector<double> Kq;
        beam.matvec(beam.K_band, qv, Kq);
        R_raw.assign(M, 0.0);
        for (int i = 0; i < nd; ++i) {
            R_raw[i] = Kq[i] + beam.G[0][i] * lv[0] + beam.G[1][i] * lv[1] + beam.G[2][i] * lv[2] - ev_out.f_dof[i];
        }
        for (int c = 0; c < 3; ++c) {
            double gq = 0.0;
            for (int i = 0; i < nd; ++i) gq += beam.G[c][i] * qv[i];
            R_raw[nd + c] = gq;
        }
        double fres[MU];
        eval_force_res(pose, ev_out, fres);
        for (int c = 0; c < MU; ++c) R_raw[nd + 3 + c] = fres[c];
    };

    auto scaled_norm = [&](const std::vector<double>& R_raw) {
        double s = 0.0;
        for (int i = 0; i < M; ++i) {
            double v = R_raw[i] * row_sc[i];
            s += v * v;
        }
        return std::sqrt(s);
    };

    double K_target = snow.K_unload();
    std::vector<double> K_levels;
    if constexpr (MU == 4) {
        if (!direct_K_only) {
            double k1 = std::min(K_target, 3.0 * snow.H);
            double k2 = std::min(K_target, 15.0 * snow.H);
            if (k1 < 0.7 * K_target) K_levels.push_back(k1);
            if (k2 < 0.7 * K_target && (K_levels.empty() || k2 > 1.5 * K_levels.back())) K_levels.push_back(k2);
        }
    }
    K_levels.push_back(K_target);
    double K_init = K_levels.front();

    // ---- Stage A: Fast warm-up relaxation at smooth K_init ----
    if (!skip_stage_a) {
        double k_reg = std::clamp(0.08 * snow.H * beam.ski.waist / std::max(0.5, beam.ski.mass), 8e3, 2e6);
        BandedMatrix A_beam;
        SkiCoreB::FactoredBordered fac_beam;
        A_beam.init(nd, SkiBeam::kBW);
        for (int i = 0; i < nd; ++i) {
            int j0 = std::max(0, i - SkiBeam::kBW);
            int j1 = std::min(nd - 1, i + SkiBeam::kBW);
            const double* krow = &beam.K_band[static_cast<size_t>(i) * stride];
            const double* mrow = &beam.M_band[static_cast<size_t>(i) * stride];
            for (int j = j0; j <= j1; ++j) {
                A_beam.at(i, j) = krow[j - i + SkiBeam::kBW] + k_reg * mrow[j - i + SkiBeam::kBW];
            }
        }
        fac_beam.factor(beam, A_beam);

        std::vector<double> R_a, neg_rb(nd), dq_b;
        double neg_rl[3], dlam_b[3];
        SteadyEvalOut ev_a;
        double lm_u = 1e-2;
        double w_relax = (snow.H > 2e9) ? 0.25 : 0.6;
        double sp_a = std::max(strip_spacing, 0.008);

        int n_warmup = (MU == 4) ? 15 : 0;
        int n_total = n_warmup + 45;

        for (int outer = 0; outer < n_total; ++outer) {
            int active_mu = (outer < n_warmup) ? 2 : MU;
            double fd_mult = (snow.H > 2e9) ? 3.0 : 15.0;

            int n_bi = (outer < n_warmup) ? 5 : 3;
            for (int bi = 0; bi < n_bi; ++bi) {
                eval_full_res(q, lam, u, R_a, ev_a, true, false, false, sp_a, K_init);
                for (int i = 0; i < nd; ++i) neg_rb[i] = -R_a[i];
                for (int c = 0; c < 3; ++c) neg_rl[c] = -R_a[nd + c];
                if (!fac_beam.solve(beam, neg_rb, neg_rl, dq_b, dlam_b)) break;
                double max_dw = 0.0;
                for (int i = 0; i < beam.N; ++i) max_dw = std::max(max_dw, std::abs(dq_b[3 * i]));
                double lim_dw = (snow.H > 2e9) ? 0.001 : 0.004;
                double sc = (max_dw > lim_dw) ? (lim_dw / max_dw) : 1.0;
                for (int i = 0; i < nd; ++i) q[i] += w_relax * sc * dq_b[i];
                for (int c = 0; c < 3; ++c) lam[c] += w_relax * sc * dlam_b[c];
            }

            eval_full_res(q, lam, u, R_a, ev_a, true, false, false, sp_a, K_init);
            int eq_idx[4] = {0, 1, 2, 3};
            if (MU == 4 && active_mu == 2) { eq_idx[0] = 0; eq_idx[1] = 2; }
            double f0[4] = {};
            double fnorm0 = 0.0;
            for (int r = 0; r < active_mu; ++r) {
                int er = eq_idx[r];
                f0[r] = R_a[nd + 3 + er] * row_sc[nd + 3 + er];
                fnorm0 += f0[r] * f0[r];
            }
            fnorm0 = std::sqrt(fnorm0);
            double bnorm0 = 0.0;
            for (int i = 0; i < nd; ++i) bnorm0 += std::pow(R_a[i] * row_sc[i], 2);
            bnorm0 = std::sqrt(bnorm0);
            if (outer >= n_warmup + 15 && fnorm0 < 2e-3 && bnorm0 < 1e-2) break;

            std::vector<double> Ju(active_mu * active_mu, 0.0);
            for (int c = 0; c < active_mu; ++c) {
                double up[MU];
                for (int k = 0; k < MU; ++k) up[k] = u[k];
                double hc = fd_mult * u_eps[c];
                up[c] += hc;
                std::vector<double> Rp;
                SteadyEvalOut evp;
                eval_full_res(q, lam, up, Rp, evp, false, false, false, sp_a, K_init);
                for (int r = 0; r < active_mu; ++r) {
                    int er = eq_idx[r];
                    Ju[r * active_mu + c] = (Rp[nd + 3 + er] * row_sc[nd + 3 + er] - f0[r]) / hc * u_scale[c];
                }
            }
            std::vector<double> Hu(active_mu * active_mu, 0.0), gu(active_mu, 0.0), dyu(active_mu, 0.0);
            for (int i = 0; i < active_mu; ++i) {
                for (int j = 0; j < active_mu; ++j) {
                    double s = 0.0;
                    for (int r = 0; r < active_mu; ++r) s += Ju[r * active_mu + i] * Ju[r * active_mu + j];
                    Hu[i * active_mu + j] = s;
                }
                double gs = 0.0;
                for (int r = 0; r < active_mu; ++r) gs -= Ju[r * active_mu + i] * f0[r];
                gu[i] = gs;
                Hu[i * active_mu + i] += lm_u * std::max(1.0, Hu[i * active_mu + i]);
            }
            if (solve_dense(active_mu, Hu, gu, dyu)) {
                double sc = 1.0;
                double max_du[4] = {0.002, 0.008, 0.006, 0.08};
                if (snow.H > 2e9) { max_du[0] = 0.0005; max_du[1] = 0.003; }
                for (int c = 0; c < active_mu; ++c) {
                    double du = dyu[c] * u_scale[c];
                    if (std::abs(du) > max_du[c]) sc = std::min(sc, max_du[c] / std::abs(du));
                }
                bool acc = false;
                for (double alpha = 1.0; alpha >= 0.0625; alpha *= 0.5) {
                    double ut[MU];
                    for (int c = 0; c < MU; ++c) ut[c] = u[c];
                    for (int c = 0; c < active_mu; ++c) ut[c] += alpha * sc * dyu[c] * u_scale[c];
                    if constexpr (MU == 4) {
                        ut[2] = std::clamp(ut[2], -0.15, 0.15);
                        if (s_sign * ut[3] > -0.05) ut[3] = -s_sign * 0.05;
                        if (std::abs(ut[3]) > 5.0) ut[3] = -s_sign * 5.0;
                    }
                    std::vector<double> Rt;
                    SteadyEvalOut evt;
                    eval_full_res(q, lam, ut, Rt, evt, true, false, false, sp_a, K_init);
                    if (Rt[nd + 3] < -0.95 * load) continue;
                    double fn_t = 0.0;
                    for (int r = 0; r < active_mu; ++r) {
                        int er = eq_idx[r];
                        fn_t += std::pow(Rt[nd + 3 + er] * row_sc[nd + 3 + er], 2);
                    }
                    if (std::sqrt(fn_t) < fnorm0) {
                        for (int c = 0; c < MU; ++c) u[c] = ut[c];
                        lm_u = std::max(1e-4, lm_u * 0.5);
                        acc = true;
                        break;
                    }
                }
                if (!acc) lm_u = std::min(1e3, lm_u * 4.0);
            }
        }
    }

    // ---- Stage B: Exact monolithic direct Newton homotopy over K_levels ----
    std::vector<double> R0;
    SteadyEvalOut ev0;
    std::vector<double> J(static_cast<size_t>(M) * M, 0.0);
    std::vector<double> H(static_cast<size_t>(M) * M, 0.0);
    std::vector<double> rhs(M, 0.0), dy(M, 0.0);
    double reg = 1e-2;

    for (size_t kl = 0; kl < K_levels.size(); ++kl) {
        double K_cur = K_levels[kl];
        bool is_final = (kl + 1 == K_levels.size());
        double tol_cur = is_final ? target_tol : 1e-4;
        int max_it = is_final ? 30 : 18;
        reg = is_final ? 1e-2 : 1e-3;
        double fd_shrink = hw_mult;

        eval_full_res(q, lam, u, R0, ev0, true, true, false, -1.0, K_cur);
        double cur = scaled_norm(R0);

        for (int it = 0; it < max_it; ++it) {
            if (cur < tol_cur) break;
            eval_full_res(q, lam, u, R0, ev0, true, true, false, -1.0, K_cur);
            cur = scaled_norm(R0);
            if (cur < tol_cur) break;

            // Assemble Jacobian (or skip if we can do a fast chord reuse!)
            SolePose pose0 = make_pose(u);
            std::fill(J.begin(), J.end(), 0.0);

            for (int i = 0; i < nd; ++i) {
                int j0 = std::max(0, i - SkiBeam::kBW);
                int j1 = std::min(nd - 1, i + SkiBeam::kBW);
                const double* krow = &beam.K_band[static_cast<size_t>(i) * stride];
                for (int j = j0; j <= j1; ++j) {
                    J[static_cast<size_t>(i) * M + j] += row_sc[i] * krow[j - i + SkiBeam::kBW] * col_sc[j];
                }
                for (int c = 0; c < 3; ++c) {
                    double gval = beam.G[c][i];
                    if (gval != 0.0) {
                        J[static_cast<size_t>(i) * M + (nd + c)] += row_sc[i] * gval * col_sc[nd + c];
                        J[static_cast<size_t>(nd + c) * M + i] += row_sc[nd + c] * gval * col_sc[i];
                    }
                }
            }

            std::vector<double> qp = q;
            double fres_p[MU], fres_m[MU];
            double ramp = snow.S0 / std::max(1.0, K_cur);
            double hw_base = std::clamp(0.05 * ramp * fd_shrink, 1e-8, 2e-5);
            if (snow.H > 2e9) hw_base = std::min(hw_base, 2e-7);

            for (int j = 0; j < nd; ++j) {
                int node_j = j / 3;
                int typ = j % 3;
                double hj = (typ == 0) ? hw_base : (5.0 * hw_base);
                int sidx = first_idx[node_j];
                if (sidx >= static_cast<int>(strips.size())) continue;

                double old_q = qp[j];
                qp[j] = old_q + hj;
                SteadyEvalOut evp = sweep_steady_strips(beam, snow, pose0, qp, strips, sidx, &snaps[node_j], nullptr, nullptr, false, K_cur);
                qp[j] = old_q - hj;
                SteadyEvalOut evm = sweep_steady_strips(beam, snow, pose0, qp, strips, sidx, &snaps[node_j], nullptr, nullptr, false, K_cur);
                qp[j] = old_q;

                double inv_2h = 0.5 / hj;
                double cs = col_sc[j];
                for (int i = 0; i < nd; ++i) {
                    double df = evp.f_dof[i] - evm.f_dof[i];
                    if (df != 0.0) {
                        J[static_cast<size_t>(i) * M + j] += row_sc[i] * (-df * inv_2h) * cs;
                    }
                }
                eval_force_res(pose0, evp, fres_p);
                eval_force_res(pose0, evm, fres_m);
                for (int c = 0; c < MU; ++c) {
                    J[static_cast<size_t>(nd + 3 + c) * M + j] += row_sc[nd + 3 + c] * ((fres_p[c] - fres_m[c]) * inv_2h) * cs;
                }
            }

            for (int c = 0; c < MU; ++c) {
                double up[MU], um[MU];
                for (int k = 0; k < MU; ++k) { up[k] = u[k]; um[k] = u[k]; }
                double hc = (c == 0) ? hw_base : (std::abs(u_eps[c]) * 2.0 * std::clamp(fd_shrink, 0.05, 1.0));
                up[c] += hc;
                um[c] -= hc;
                std::vector<double> Rp, Rm;
                SteadyEvalOut evp, evm;
                eval_full_res(q, lam, up, Rp, evp, false, false, false, -1.0, K_cur);
                eval_full_res(q, lam, um, Rm, evm, false, false, false, -1.0, K_cur);
                double inv_2h = 0.5 / hc;
                int col = nd + 3 + c;
                double cs = col_sc[col];
                for (int i = 0; i < M; ++i) {
                    J[static_cast<size_t>(i) * M + col] = row_sc[i] * ((Rp[i] - Rm[i]) * inv_2h) * cs;
                }
            }

            H = J;
            if (reg > 0.0) {
                for (int i = 0; i < nd; ++i) {
                    double m_diag = beam.M_band[static_cast<size_t>(i) * stride + SkiBeam::kBW];
                    H[static_cast<size_t>(i) * M + i] += reg * row_sc[i] * std::max(1e-3, m_diag) * col_sc[i] * 1e4;
                }
                for (int c = 0; c < MU; ++c) {
                    int idx = nd + 3 + c;
                    double dval = H[static_cast<size_t>(idx) * M + idx];
                    double sign_d = (dval >= 0.0) ? 1.0 : -1.0;
                    H[static_cast<size_t>(idx) * M + idx] += sign_d * reg * std::max(1.0, std::abs(dval));
                }
            }
            for (int i = 0; i < M; ++i) rhs[i] = -R0[i] * row_sc[i];
            if (!solve_dense(M, H, rhs, dy)) {
                reg = (reg == 0.0) ? 1e-2 : std::min(1e6, reg * 10.0);
                if (reg >= 1e6) break;
                continue;
            }

            double step_scale = 1.0;
            for (int c = 0; c < MU; ++c) {
                double du = dy[nd + 3 + c] * col_sc[nd + 3 + c];
                if (std::abs(du) > u_max_step[c]) {
                    step_scale = std::min(step_scale, u_max_step[c] / std::abs(du));
                }
            }
            for (int i = 0; i < beam.N; ++i) {
                double dw = dy[3 * i] * col_sc[3 * i];
                if (std::abs(dw) > 0.005) step_scale = std::min(step_scale, 0.005 / std::abs(dw));
                double dt = dy[3 * i + 2] * col_sc[3 * i + 2];
                if (std::abs(dt) > 0.05) step_scale = std::min(step_scale, 0.05 / std::abs(dt));
            }

            double alpha = 1.0;
            bool accepted = false;
            std::vector<double> qt(nd), Rt;
            double lt[3], ut[MU];
            SteadyEvalOut evt;
            for (int ls = 0; ls < 12; ++ls) {
                double f = alpha * step_scale;
                for (int i = 0; i < nd; ++i) qt[i] = q[i] + f * dy[i] * col_sc[i];
                for (int c = 0; c < 3; ++c) lt[c] = lam[c] + f * dy[nd + c] * col_sc[nd + c];
                for (int c = 0; c < MU; ++c) ut[c] = u[c] + f * dy[nd + 3 + c] * col_sc[nd + 3 + c];
                eval_full_res(qt, lt, ut, Rt, evt, true, false, false, -1.0, K_cur);
                double nrm = scaled_norm(Rt);
                if (nrm < cur || nrm < tol_cur) {
                    q.swap(qt);
                    for (int c = 0; c < 3; ++c) lam[c] = lt[c];
                    for (int c = 0; c < MU; ++c) u[c] = ut[c];
                    R0.swap(Rt);
                    ev0 = std::move(evt);
                    cur = nrm;
                    reg = (alpha >= 0.5) ? ((reg > 1e-5) ? reg * 0.15 : 0.0) : reg;
                    accepted = true;
                    // Free chord reuse steps while Newton is in quadratic basin (3-4x faster!)
                    if (alpha == 1.0 && reg == 0.0 && cur > tol_cur) {
                        for (int ch = 0; ch < 4 && cur > tol_cur; ++ch) {
                            H = J;
                            for (int i = 0; i < M; ++i) rhs[i] = -R0[i] * row_sc[i];
                            if (!solve_dense(M, H, rhs, dy)) break;
                            double sc_c = 1.0;
                            for (int c = 0; c < MU; ++c) {
                                double du = dy[nd + 3 + c] * col_sc[nd + 3 + c];
                                if (std::abs(du) > u_max_step[c]) sc_c = std::min(sc_c, u_max_step[c] / std::abs(du));
                            }
                            for (int i = 0; i < beam.N; ++i) {
                                double dw = dy[3 * i] * col_sc[3 * i];
                                if (std::abs(dw) > 0.005) sc_c = std::min(sc_c, 0.005 / std::abs(dw));
                                double dt = dy[3 * i + 2] * col_sc[3 * i + 2];
                                if (std::abs(dt) > 0.05) sc_c = std::min(sc_c, 0.05 / std::abs(dt));
                            }
                            for (int i = 0; i < nd; ++i) qt[i] = q[i] + sc_c * dy[i] * col_sc[i];
                            for (int c = 0; c < 3; ++c) lt[c] = lam[c] + sc_c * dy[nd + c] * col_sc[nd + c];
                            for (int c = 0; c < MU; ++c) ut[c] = u[c] + sc_c * dy[nd + 3 + c] * col_sc[nd + 3 + c];
                            eval_full_res(qt, lt, ut, Rt, evt, true, false, false, -1.0, K_cur);
                            double nrm_c = scaled_norm(Rt);
                            if (nrm_c < 0.35 * cur || nrm_c < tol_cur) {
                                q.swap(qt);
                                for (int c = 0; c < 3; ++c) lam[c] = lt[c];
                                for (int c = 0; c < MU; ++c) u[c] = ut[c];
                                R0.swap(Rt);
                                ev0 = std::move(evt);
                                cur = nrm_c;
                            } else {
                                break;
                            }
                        }
                    }
                    break;
                }
                alpha *= 0.5;
            }
            if (!accepted) {
                reg = (reg == 0.0) ? 1e-2 : std::min(1e6, reg * 10.0);
                fd_shrink = std::max(0.05, fd_shrink * 0.5);
                if (reg >= 1e6) break;
            }
        }
    }

    eval_full_res(q, lam, u, R0, ev0, true, false, true);
    out_res_norm = scaled_norm(R0);
    return ev0;
}

inline SteadySkidOut solve_steady_skid(double edge, double attack, double load, double speed,
                                       const SkiParams& ski, const SnowParams& snow_in, int nodes,
                                       double strip_spacing = 0.004) {
    SkiBeam beam;
    beam.init(ski, nodes);
    SnowParams snow = snow_in;
    snow.sidewall = ski.sidewall;

    double s = (edge >= 0.0) ? 1.0 : -1.0;
    double a = std::abs(edge);
    Vec3 h_axis{-std::sin(attack), std::cos(attack), 0.0};

    auto make_pose = [&](const double uv[2]) {
        SolePose pose;
        pose.p = {0.0, 0.0, uv[0]};
        pose.q = make_exact_edge_attack_quat(edge, attack, uv[1]);
        pose.v = {speed, 0.0, 0.0};
        pose.w = {0.0, 0.0, 0.0};
        return pose;
    };
    auto eval_fres = [&](const SolePose&, const SteadyEvalOut& ev, double fres[2]) {
        fres[0] = ev.snow_F.z - load;
        fres[1] = dot(ev.snow_M, h_axis);
    };

    double u[2] = {0.5 * ski.waist * std::sin(a), 0.0};
    std::vector<double> q(beam.ndof, 0.0);
    double lam[3] = {0.0, 0.0, 0.0};
    {
        double h_hi = 0.5 * ski.waist * std::sin(a) + 0.05;
        double h_lo = 0.5 * ski.waist * std::sin(a) - 0.05;
        std::vector<SteadyStripMeta> st;
        std::vector<int> fi;
        for (int b = 0; b < 14; ++b) {
            u[0] = 0.5 * (h_lo + h_hi);
            SolePose po = make_pose(u);
            build_steady_strips(beam, po, q, 0.015, st, fi);
            auto ev = sweep_steady_strips(beam, snow, po, q, st);
            if (ev.snow_F.z > load) h_lo = u[0];
            else h_hi = u[0];
        }
        u[0] = 0.5 * (h_lo + h_hi);
    }

    double u_scale[2] = {1e-2, 1e-1};
    double u_eps[2] = {-1e-6, 1e-5};
    double u_max[2] = {0.01, 0.05};
    double res_norm = 0.0;
    SteadyEvalOut se = solve_steady_monolithic<2>(beam, snow, load, s, strip_spacing,
                                                  q, lam, u, u_scale, u_eps, u_max,
                                                  make_pose, eval_fres, res_norm);

    SteadySkidOut out;
    out.brake = -se.snow_F.x;
    out.side = se.snow_F.y;
    out.yaw_moment = se.snow_M.z;
    out.depth = se.depth_boot;
    out.residual = res_norm;
    out.x = std::move(se.node_x);
    out.w = std::move(se.node_w);
    out.tau = std::move(se.node_tau);
    out.e = std::move(se.node_e);
    out.p = std::move(se.node_p);
    return out;
}

inline SteadyCarveOut solve_steady_carve(double edge, double load, double speed, double cop,
                                         const SkiParams& ski, const SnowParams& snow_in, int nodes,
                                         double strip_spacing = 0.004) {
    SkiBeam beam;
    beam.init(ski, nodes);
    SnowParams snow = snow_in;
    snow.sidewall = ski.sidewall;

    double s = (edge >= 0.0) ? 1.0 : -1.0;
    double a = std::abs(edge);
    double R_nom = std::max(2.0, ski.sidecut * std::max(0.15, std::cos(a)));
    double om_init = (a > 1e-4) ? (-s * speed / R_nom) : 0.0;

    auto make_pose = [&](const double uv[4]) {
        SolePose pose;
        pose.p = {0.0, 0.0, uv[0]};
        pose.q = make_exact_edge_attack_quat(edge, 0.0, uv[1]);
        pose.v = {speed * std::cos(uv[2]), speed * std::sin(uv[2]), 0.0};
        pose.w = {0.0, 0.0, uv[3]};
        return pose;
    };

    double u_scale[4] = {1e-2, 1e-1, 1e-1, 1.0};
    double u_eps[4] = {-1e-6, 1e-5, s * 1e-5, -s * 1e-4};
    double u_max[4] = {0.01, 0.05, 0.05, 0.5};

    auto init_curved = [&](const SkiBeam& bm, double target_load, std::vector<double>& qv, double lv[3], double uv[4]) {
        qv.assign(bm.ndof, 0.0);
        lv[0] = lv[1] = lv[2] = 0.0;
        uv[0] = 0.5 * ski.waist * std::sin(a);
        uv[1] = 0.0;
        uv[2] = s * 0.005;
        uv[3] = om_init;

        double tan_a = std::min(2.5, std::tan(a));
        double b0 = ski.half_width(0.0);
        double h0_0 = ski.rest_height(0.0);
        double flex_frac = std::clamp(target_load / std::max(1.0, 1.5 * ski.EI_mid), 0.25, 0.95);
        for (int i = 0; i < bm.N; ++i) {
            double xp = bm.x[i];
            if (std::abs(xp) > 0.5 * ski.sole) {
                double w_g = flex_frac * ((ski.half_width(xp) - b0) * tan_a - (ski.rest_height(xp) - h0_0));
                double dw_g = flex_frac * (ski.half_width_dx(xp) * tan_a - ski.rest_height_dx(xp));
                double sgn = (xp > 0.0) ? 1.0 : -1.0;
                double xs = sgn * 0.5 * ski.sole;
                double w_xs = flex_frac * ((ski.half_width(xs) - b0) * tan_a - (ski.rest_height(xs) - h0_0));
                double dw_xs = flex_frac * (ski.half_width_dx(xs) * tan_a - ski.rest_height_dx(xs));
                qv[3 * i + 0] = w_g - w_xs - dw_xs * (xp - xs);
                qv[3 * i + 1] = dw_g - dw_xs;
            }
        }
        double h_hi = 0.5 * ski.waist * std::sin(a) + 0.06;
        double h_lo = 0.5 * ski.waist * std::sin(a) - 0.06;
        std::vector<SteadyStripMeta> st;
        std::vector<int> fi;
        for (int b = 0; b < 14; ++b) {
            uv[0] = 0.5 * (h_lo + h_hi);
            SolePose po = make_pose(uv);
            Vec3 x_K, y_K, z_K;
            qaxes(po.q, x_K, y_K, z_K);
            build_steady_strips(bm, po, qv, 0.015, st, fi);
            auto ev = sweep_steady_strips(bm, snow, po, qv, st);
            if (dot(ev.snow_F, z_K) > target_load) h_lo = uv[0];
            else h_hi = uv[0];
        }
        uv[0] = 0.5 * (h_lo + h_hi);
    };

    auto run_on = [&](const SkiBeam& bm, std::vector<double>& qv, double lv[3], double uv[4],
                      double target_load, double& res_out,
                      bool skip_a, bool direct_k, double hw_m = 1.0, double tol = 1e-6, double sp_use = -1.0) {
        auto eval_fres = [target_load, cop](const SolePose& pose, const SteadyEvalOut& ev, double fres[4]) {
            Vec3 x_K, y_K, z_K;
            qaxes(pose.q, x_K, y_K, z_K);
            fres[0] = dot(ev.snow_F, z_K) - target_load;
            fres[1] = dot(ev.snow_F, y_K);
            fres[2] = dot(ev.snow_M, y_K) + cop * target_load;
            fres[3] = dot(ev.snow_M, z_K);
        };
        return solve_steady_monolithic<4>(bm, snow, target_load, s, (sp_use > 0.0) ? sp_use : strip_spacing,
                                          qv, lv, uv, u_scale, u_eps, u_max,
                                          make_pose, eval_fres, res_out,
                                          skip_a, direct_k, hw_m, tol);
    };

    auto prolong_q = [](const SkiBeam& bc, const std::vector<double>& qc,
                        const SkiBeam& bf, std::vector<double>& qf) {
        qf.assign(bf.ndof, 0.0);
        for (int i = 0; i < bf.N; ++i) {
            double xp = bf.x[i];
            int ec = std::clamp(static_cast<int>(std::floor((xp - bc.x[0]) / bc.he)), 0, bc.N - 2);
            double xic = std::clamp((xp - bc.x[ec]) / bc.he, 0.0, 1.0);
            double w, dw, tau, dtau;
            bc.eval_elem(qc, ec, xic, w, dw, tau, dtau);
            qf[3 * i + 0] = w;
            qf[3 * i + 1] = dw;
            qf[3 * i + 2] = tau;
        }
    };

    // Start on a coarse beam with load continuation and interpolate the
    // resulting displacement and twist onto the requested beam.
    auto solve_coarse = [&](const SkiBeam& bm, std::vector<double>& qv, double lv[3], double uv[4], double& res_out, double final_tol) -> SteadyEvalOut {
        SteadyEvalOut se;
        double sp_cont = std::max(strip_spacing, 0.008);
        bool use_cont = (load < 1000.0 && snow.H >= 0.05e9 && snow.H <= 1e9);
        if (use_cont) {
            double ld_hi = 1200.0;
            init_curved(bm, ld_hi, qv, lv, uv);
            run_on(bm, qv, lv, uv, ld_hi, res_out, false, false, 1.0, 1e-4, sp_cont);
            if (res_out < 1e-2) {
                for (int step = 1; step <= 3; ++step) {
                    double l_cur = ld_hi + (static_cast<double>(step) / 3.0) * (load - ld_hi);
                    double sp_s = (step == 3) ? strip_spacing : sp_cont;
                    double tl_s = (step == 3) ? final_tol : 1e-4;
                    se = run_on(bm, qv, lv, uv, l_cur, res_out, true, true, 1.0, tl_s, sp_s);
                    if (res_out > 1e-4) {
                        se = run_on(bm, qv, lv, uv, l_cur, res_out, true, false, 0.25, tl_s, sp_s);
                    }
                }
                if (res_out < 1e-4) return se;
            }
        }
        std::vector<double> q_best = qv;
        double l_best[3] = {lv[0], lv[1], lv[2]}, u_best[4] = {uv[0], uv[1], uv[2], uv[3]};
        double r_best = use_cont ? res_out : 1e30;
        SteadyEvalOut se_best = se;

        init_curved(bm, load, qv, lv, uv);
        se = run_on(bm, qv, lv, uv, load, res_out, false, false, 1.0, final_tol);
        if (res_out > 1e-5) {
            se = run_on(bm, qv, lv, uv, load, res_out, true, true, 0.2, final_tol);
        }
        if (res_out < r_best) {
            r_best = res_out; q_best = qv; se_best = se;
            for (int c = 0; c < 3; ++c) l_best[c] = lv[c];
            for (int c = 0; c < 4; ++c) u_best[c] = uv[c];
        }
        if (r_best > 1e-4 && snow.H <= 1e9) {
            double ld_hi = std::max(load * 1.5, 1400.0);
            init_curved(bm, ld_hi, qv, lv, uv);
            run_on(bm, qv, lv, uv, ld_hi, res_out, false, false, 1.0, 1e-4, sp_cont);
            if (res_out < 1e-2) {
                for (int step = 1; step <= 4; ++step) {
                    double l_cur = ld_hi + (static_cast<double>(step) / 4.0) * (load - ld_hi);
                    double sp_s = (step == 4) ? strip_spacing : sp_cont;
                    se = run_on(bm, qv, lv, uv, l_cur, res_out, true, true, 0.5, (step == 4) ? final_tol : 1e-4, sp_s);
                }
                if (res_out < r_best) {
                    r_best = res_out; q_best = qv; se_best = se;
                    for (int c = 0; c < 3; ++c) l_best[c] = lv[c];
                    for (int c = 0; c < 4; ++c) u_best[c] = uv[c];
                }
            }
        }
        qv = std::move(q_best);
        for (int c = 0; c < 3; ++c) lv[c] = l_best[c];
        for (int c = 0; c < 4; ++c) uv[c] = u_best[c];
        res_out = r_best;
        return se_best;
    };

    std::vector<double> q(beam.ndof, 0.0);
    double lam[3] = {0.0, 0.0, 0.0};
    double u[4] = {0.5 * ski.waist * std::sin(a), 0.0, s * 0.005, om_init};
    double res_norm = 0.0;
    SteadyEvalOut se;

    if (nodes > 25) {
        SkiBeam bm_c;
        bm_c.init(ski, 21);
        std::vector<double> qc;
        double lc[3] = {};
        solve_coarse(bm_c, qc, lc, u, res_norm, 1e-4);

        if (nodes > 55) {
            SkiBeam bm_m;
            bm_m.init(ski, 41);
            std::vector<double> qm;
            prolong_q(bm_c, qc, bm_m, qm);
            double lm[3] = {lc[0], lc[1], lc[2]};
            run_on(bm_m, qm, lm, u, load, res_norm, true, true, 1.0, 1e-4);
            if (res_norm > 1e-4) run_on(bm_m, qm, lm, u, load, res_norm, true, false, 0.25, 1e-4);
            prolong_q(bm_m, qm, beam, q);
            for (int c = 0; c < 3; ++c) lam[c] = lm[c];
        } else {
            prolong_q(bm_c, qc, beam, q);
            for (int c = 0; c < 3; ++c) lam[c] = lc[c];
        }
        se = run_on(beam, q, lam, u, load, res_norm, true, true, 1.0, 1e-6);
        if (res_norm > 1e-5) {
            se = run_on(beam, q, lam, u, load, res_norm, true, false, 0.25, 1e-6);
        }
        if (res_norm > 1e-4) {
            se = run_on(beam, q, lam, u, load, res_norm, true, true, 0.08, 1e-6);
        }
    } else {
        se = solve_coarse(beam, q, lam, u, res_norm, 1e-6);
    }

    SteadyCarveOut out;
    out.depth = se.depth_boot;
    out.twist_tail = q[2];
    out.twist_tip = q[3 * (beam.N - 1) + 2];
    out.outward_slip_ratio = se.outward_slip_ratio;
    out.residual = res_norm;
    if (se.boot_to_tail_edge.size() >= 3) {
        out.radius = fit_circle_radius(se.boot_to_tail_edge);
    } else if (std::abs(u[3]) > 1e-6) {
        out.radius = speed / std::abs(u[3]);
    } else {
        out.radius = 1e6;
    }
    out.x = std::move(se.node_x);
    out.w = std::move(se.node_w);
    out.tau = std::move(se.node_tau);
    out.e = std::move(se.node_e);
    out.p = std::move(se.node_p);
    return out;
}

} // namespace core_b
