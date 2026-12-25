#pragma once

#include "beam.hpp"
#include "contact.hpp"
#include "trench.hpp"
#include "vec3.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <limits>
#include <vector>

namespace core_b {

using BumpCallback = double (*)(double xs, double ys);

struct TerrainParams {
    Quat q_ws{1.0, 0.0, 0.0, 0.0};
    Vec3 x_s{1.0, 0.0, 0.0};
    Vec3 y_s{0.0, 1.0, 0.0};
    Vec3 n{0.0, 0.0, 1.0};
    BumpCallback bump = nullptr;

    void init(const Quat& q_ws_, BumpCallback bump_) {
        q_ws = qnormalise(q_ws_);
        qaxes(q_ws, x_s, y_s, n);
        bump = bump_;
    }

    double surface_height(double xs, double ys) const {
        return bump ? bump(xs, ys) : 0.0;
    }
};

struct SolePose {
    Vec3 p{0.0, 0.0, 0.0};
    Quat q{1.0, 0.0, 0.0, 0.0};
    Vec3 v{0.0, 0.0, 0.0};
    Vec3 w{0.0, 0.0, 0.0};
    Vec3 a{0.0, 0.0, 0.0};
    Vec3 dw{0.0, 0.0, 0.0};
};

struct StepInfo {
    double depth = 0.0;
    double attack = 0.0;
    double slip = 0.0;
    double grip_margin = 0.0;
    double cut_J = 0.0;
    double pack_J = 0.0;
    double glide_J = 0.0;
    double stored_J = 0.0;
    double damping_J = 0.0;
};

struct TrialOutput {
    Vec3 force{0.0, 0.0, 0.0};
    Vec3 moment{0.0, 0.0, 0.0};
    Vec3 snow_force{0.0, 0.0, 0.0};
    Vec3 snow_moment{0.0, 0.0, 0.0};
    double J_pose[36] = {};
    double J_vel[36] = {};
    double J_acc[36] = {};
    StepInfo info;
};

struct StripEval {
    double e = 0.0;
    double a = 0.0;
    double s = 1.0;
    double Fb = 0.0;
    double Fw = 0.0;
    double Fw_other = 0.0;
    double T = 0.0;
    double Fg = 0.0;
    double v_out = 0.0;
    double v_c = 0.0;
    double wetted = 0.0;
    Vec3 f_cross{0.0, 0.0, 0.0};
    Vec3 f_glide{0.0, 0.0, 0.0};
    Vec3 f_total{0.0, 0.0, 0.0};
    Vec3 m_sole{0.0, 0.0, 0.0};
    double Q_w = 0.0;
    double Q_tau = 0.0;
    double P_cut = 0.0;
    double P_pack = 0.0;
    double P_glide = 0.0;
    double side_ratio = 0.0;
    bool side_ratio_valid = false;
    Vec3 r_e{0.0, 0.0, 0.0};
};

struct SkiCoreB {
    SkiBeam beam;
    SnowParams snow;
    TerrainParams terrain;
    WorldTrench trench;

    // Committed state
    bool has_state = false;
    SolePose comm_pose;
    std::vector<double> comm_q;
    std::vector<double> comm_dq;
    std::vector<double> comm_ddq;
    std::vector<uint8_t> comm_in_air; // per element

    // Pending (from last trial)
    bool has_pending = false;
    SolePose pend_pose;
    std::vector<double> pend_q;
    std::vector<double> pend_dq;
    std::vector<double> pend_ddq;
    std::vector<uint8_t> pend_in_air;

    // Diagnostics across lifetime
    double min_normal_force = 0.0;
    double max_side_ratio = 0.0;

    // SDIRK2 Alexander (1977) coefficient: gamma = 1 - 1/sqrt(2)
    static constexpr double kGamma = 1.0 - 0.70710678118654752440;

    struct PrecompStrip {
        double xi, Lq, xp, b, b_dx, h0, h0_dx;
        double N_h[4];
    };
    int n_sp = 8; // sub-strips per element (~4.8 mm spacing independent of beam nodes)
    std::vector<PrecompStrip> pre_strips; // size (N-1) * n_sp

    void init(const SkiParams& ski_, const SnowParams& snow_, const TerrainParams& terrain_,
              int nodes_, bool memory_, double cell_size_ = 0.006) {
        beam.init(ski_, nodes_);
        snow = snow_;
        snow.sidewall = ski_.sidewall;
        terrain = terrain_;
        trench.reset(cell_size_, memory_);

        n_sp = std::max(2, static_cast<int>(std::lround(beam.he / 0.006)));
        pre_strips.resize(static_cast<size_t>(beam.N - 1) * n_sp);
        double Lq = beam.he / n_sp;
        for (int e = 0; e < beam.N - 1; ++e) {
            for (int k = 0; k < n_sp; ++k) {
                PrecompStrip& ps = pre_strips[static_cast<size_t>(e) * n_sp + k];
                ps.xi = (k + 0.5) / n_sp;
                ps.Lq = Lq;
                ps.xp = beam.x[e] + ps.xi * beam.he;
                ps.b = beam.ski.half_width(ps.xp);
                ps.b_dx = beam.ski.half_width_dx(ps.xp);
                ps.h0 = beam.ski.rest_height(ps.xp);
                ps.h0_dx = beam.ski.rest_height_dx(ps.xp);
                hermite_N(ps.xi, beam.he, ps.N_h);
            }
        }

        has_state = false;
        has_pending = false;
        comm_q.assign(beam.ndof, 0.0);
        comm_dq.assign(beam.ndof, 0.0);
        comm_ddq.assign(beam.ndof, 0.0);
        comm_in_air.assign(beam.N - 1, 1);

        pend_q = comm_q;
        pend_dq = comm_dq;
        pend_ddq = comm_ddq;
        pend_in_air = comm_in_air;

        min_normal_force = 0.0;
        max_side_ratio = 0.0;
    }

    // Evaluate snow contact at a precomputed strip along the ski
    StripEval eval_point_pre(const PrecompStrip& ps, double w, double dw, double tau, double dtau,
                             double w_dot, double tau_dot,
                             const SolePose& pose, const Vec3& x_K, const Vec3& y_K, const Vec3& z_K,
                             const WorldTrench& tr, bool was_in_air,
                             const NodeQuad* cached_quad = nullptr) const {
        StripEval out;
        double x = ps.xp;
        double b = ps.b;
        double W = 2.0 * b;
        double b_dx = ps.b_dx;
        double h0 = ps.h0;
        double h0_dx = ps.h0_dx;

        Vec3 r_axis = pose.p + x * x_K;
        Vec3 d_c = x * x_K + (w + h0) * z_K;
        Vec3 r_c = pose.p + d_c;

        double ct = std::cos(tau), st = std::sin(tau);
        Vec3 c0 = ct * y_K + st * z_K;
        Vec3 dc0_dtau = -st * y_K + ct * z_K; // = n_b0

        double nc0 = dot(terrain.n, c0);
        double s = (nc0 >= 0.0) ? 1.0 : -1.0;

        Vec3 r_e = r_c - (s * b) * c0;
        out.r_e = r_e;

        double ex_s = dot(r_e, terrain.x_s);
        double ey_s = dot(r_e, terrain.y_s);
        double h_surf = terrain.surface_height(ex_s, ey_s);
        double e = h_surf - dot(terrain.n, r_e);
        out.e = e;
        if (e <= 0.0) {
            return out;
        }

        // Initial edge angle for kappa (SPEC 4.4)
        double a0 = std::asin(std::clamp(std::abs(nc0), 0.0, 1.0));
        double sa0 = std::sin(a0);
        double w0 = (a0 < kFlatTol || sa0 < 1e-12) ? W : std::min(W, e / sa0);
        double kappa = std::min(1.0, 4.0 * (1.0 - w0 / W));

        // Edge tangent (SPEC 4.4: kappa held fixed in d/dx)
        Vec3 rc_dx = x_K + (dw + h0_dx) * z_K;
        Vec3 c0_dx = dtau * dc0_dtau;
        Vec3 t_raw = rc_dx - (s * kappa) * (b_dx * c0 + b * c0_dx);
        Vec3 t = normalized(t_raw);

        Vec3 c = normalized(c0 - dot(c0, t) * t);
        double nc = dot(terrain.n, c);
        s = (nc >= 0.0) ? 1.0 : -1.0;
        double a = std::asin(std::clamp(std::abs(nc), 0.0, 1.0));
        out.s = s;
        out.a = a;

        Vec3 n_b = cross(t, c);
        Vec3 n_w = s * c;
        Vec3 nt = cross(terrain.n, t);
        double nt_n = norm(nt);
        Vec3 m = (nt_n > 1e-12) ? ((-s / nt_n) * nt) : (-s * terrain.y_s);

        // Snow-plane unit direction along +s*c (base direction from edge)
        Vec3 c_par = n_w - dot(n_w, terrain.n) * terrain.n;
        double c_par_n = norm(c_par);
        Vec3 u_base = (c_par_n > 1e-10) ? (c_par / c_par_n) : (-m);
        double ux = dot(u_base, terrain.x_s);
        double uy = dot(u_base, terrain.y_s);

        // Strip velocity at loaded edge (bending and twisting included)
        Vec3 d_e = d_c - (s * b) * c0;
        Vec3 u_e = pose.v + cross(pose.w, d_e) + w_dot * z_K - (s * b * tau_dot) * dc0_dtau;

        double v_out = -dot(u_e, m);
        double v_sink = -dot(u_e, terrain.n);
        double v_c = cutting_speed(v_out, v_sink, a);
        double v_t = dot(u_e, n_w);
        double v_g = dot(u_e, t);
        out.v_out = v_out;
        out.v_c = v_c;

        double S = snow.strength(a, v_c);

        // Combined base + wall query indexed by smooth undeformed ski axis r_axis (invariant to w, h0, tau, h!)
        double lx = dot(r_axis, terrain.x_s);
        double ly = dot(r_axis, terrain.y_s);
        double Fb = 0.0, Mb = 0.0, wetted = 0.0, Fw = 0.0, r_w_cop = 0.0;
        tr.query_contact(lx, ly, ex_s, ey_s, ux, uy, e, a, W, S, s, was_in_air, v_t, snow,
                         Fb, Mb, wetted, Fw, r_w_cop, cached_quad);
        double r_b_cop = (Fb > 1e-15) ? (Mb / Fb) : 0.0;
        out.Fb = Fb;
        out.wetted = wetted;
        out.Fw = Fw;
        out.Fw_other = 0.0;

        // Traction & glide friction
        double T = traction_force(Fb, a, v_t, v_c, snow);
        double Fg = snow.mu * Fb * std::tanh(v_g / kV0);
        out.T = T;
        out.Fg = Fg;

        // Force vectors per metre
        Vec3 f_b = Fb * n_b;
        Vec3 f_w = Fw * n_w;
        Vec3 f_T = -T * n_w;
        Vec3 f_g = -Fg * t;

        out.f_cross = f_b + f_w + f_T;
        out.f_glide = f_g;
        out.f_total = out.f_cross + out.f_glide;

        // Points of application relative to sole origin (ruling #357 (3))
        Vec3 d_b = d_e + (s * r_b_cop) * c;
        Vec3 d_w = d_e + r_w_cop * n_b;

        out.m_sole = cross(d_b, f_b + f_T + f_g) + cross(d_w, f_w);

        // Generalized beam forces (exact virtual work on w and tau)
        out.Q_w = dot(out.f_total, z_K);
        double alpha_b = s * (r_b_cop - b);
        double alpha_w = -s * b;
        out.Q_tau = dot(f_b + f_T + f_g, alpha_b * dc0_dtau) +
                    dot(f_w, alpha_w * dc0_dtau - r_w_cop * c0);

        // Power dissipated by snow at exact application points (for energy_balance & cut_J/pack_J/glide_J)
        Vec3 u_b = pose.v + cross(pose.w, d_b) + w_dot * z_K + (alpha_b * tau_dot) * dc0_dtau;
        Vec3 u_w = pose.v + cross(pose.w, d_w) + w_dot * z_K + (alpha_w * tau_dot) * dc0_dtau - (r_w_cop * tau_dot) * c0;

        double P_cross = -(dot(f_b + f_T, u_b) + dot(f_w, u_w));
        double P_glide = -dot(f_g, u_b);
        out.P_glide = P_glide;
        if (v_c > 0.0) {
            out.P_cut = P_cross;
            out.P_pack = 0.0;
        } else {
            out.P_cut = 0.0;
            out.P_pack = P_cross;
        }

        // Side-cap diagnostic in plane across local edge (SPEC 4.2)
        double d_ang = snow.delta_rad(a);
        if (Fb > 1e-6 && (a + d_ang) < 85.0 * kPi / 180.0) {
            double ca = std::cos(a), sa = std::sin(a);
            double N_plane = Fb * ca + Fw * sa - T * sa;
            double S_plane = Fb * sa - Fw * ca + T * ca;
            double lim = N_plane * std::tan(a + d_ang);
            if (lim > 1e-6) {
                out.side_ratio = S_plane / lim;
                out.side_ratio_valid = true;
            }
        }
        return out;
    }

    void prefetch_quads(const SolePose& pose, const Vec3& x_K, const WorldTrench& tr,
                        std::vector<NodeQuad>& quads) const {
        int n_elem = beam.N - 1;
        quads.resize(static_cast<size_t>(n_elem) * n_sp);
        if (!tr.memory) {
            for (auto& q : quads) q.valid = false;
            return;
        }
        for (int e = 0; e < n_elem; ++e) {
            for (int k = 0; k < n_sp; ++k) {
                size_t idx = static_cast<size_t>(e) * n_sp + k;
                Vec3 r_axis = pose.p + pre_strips[idx].xp * x_K;
                quads[idx] = tr.fetch_quad(dot(r_axis, terrain.x_s), dot(r_axis, terrain.y_s));
            }
        }
    }

    // Integrate snow forces over a single element e using ~5 mm midpoint sub-strips
    void eval_element_snow(int e, const std::vector<double>& q, const std::vector<double>& dq,
                           const SolePose& pose, const Vec3& x_K, const Vec3& y_K, const Vec3& z_K,
                           const WorldTrench& tr, bool was_in_air,
                           double elem_f[6], Vec3& snow_F, Vec3& snow_M,
                           double& P_cut, double& P_pack, double& P_glide,
                           double& tail_vout_num, double& tail_vout_den,
                           double& local_min_n, double& local_max_sr,
                           const NodeQuad* elem_quads = nullptr) const {
        for (int k = 0; k < 6; ++k) elem_f[k] = 0.0;

        // Quick air check: if both endpoints are well above snow surface (and flat terrain), skip!
        if (!terrain.bump) {
            double h_a = dot(terrain.n, pose.p + beam.x[e] * x_K + (q[3 * e] + beam.h0[e]) * z_K);
            double h_b = dot(terrain.n, pose.p + beam.x[e + 1] * x_K + (q[3 * (e + 1)] + beam.h0[e + 1]) * z_K);
            double max_bw = std::max(beam.half_w[e], beam.half_w[e + 1]) + 0.005;
            if (h_a > max_bw && h_b > max_bw) {
                return;
            }
        }

        double tail_cut = beam.ski.tail + beam.ski.length() / 3.0;
        const PrecompStrip* pbase = &pre_strips[static_cast<size_t>(e) * n_sp];

        for (int k = 0; k < n_sp; ++k) {
            const PrecompStrip& ps = pbase[k];
            double xi = ps.xi;
            double Lq = ps.Lq;
            double w, dw, tau, dtau;
            double w_dot, dw_dot, tau_dot, dtau_dot;
            beam.eval_elem(q, e, xi, w, dw, tau, dtau);
            beam.eval_elem(dq, e, xi, w_dot, dw_dot, tau_dot, dtau_dot);

            StripEval se = eval_point_pre(ps, w, dw, tau, dtau, w_dot, tau_dot,
                                          pose, x_K, y_K, z_K, tr, was_in_air,
                                          elem_quads ? &elem_quads[k] : nullptr);
            if (se.e <= 0.0) continue;

            elem_f[0] += Lq * se.Q_w * ps.N_h[0];
            elem_f[1] += Lq * se.Q_w * ps.N_h[1];
            elem_f[2] += Lq * se.Q_tau * (1.0 - xi);
            elem_f[3] += Lq * se.Q_w * ps.N_h[2];
            elem_f[4] += Lq * se.Q_w * ps.N_h[3];
            elem_f[5] += Lq * se.Q_tau * xi;

            snow_F += Lq * se.f_total;
            snow_M += Lq * se.m_sole;
            P_cut += Lq * se.P_cut;
            P_pack += Lq * se.P_pack;
            P_glide += Lq * se.P_glide;

            local_min_n = std::min(local_min_n, std::min(se.Fb, se.Fw));
            if (se.side_ratio_valid) {
                local_max_sr = std::max(local_max_sr, se.side_ratio);
            }
            if (ps.xp <= tail_cut) {
                double fn = std::max(0.0, dot(se.f_total, terrain.n));
                tail_vout_num += Lq * fn * se.v_out;
                tail_vout_den += Lq * fn;
            }
        }
    }

    // Stamp the ski's current pose & deformation onto exact world nodes covered by each element
    // (evaluated AT each node's projected ski position xi in [0, 1] — never stamping ahead of the ski or boot!)
    void stamp_ski(const std::vector<double>& q, const SolePose& pose,
                   std::vector<uint8_t>& in_air_flags, WorldTrench& tr) const {
        if (!tr.memory) return;
        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);
        double hc = tr.cell_size;

        double vx = dot(pose.v, x_K);
        int e_start = (vx >= 0.0) ? (beam.N - 2) : 0;
        int e_end = (vx >= 0.0) ? -1 : (beam.N - 1);
        int e_step = (vx >= 0.0) ? -1 : 1;

        for (int e = e_start; e != e_end; e += e_step) {
            bool was_air = (in_air_flags[e] != 0);
            bool any_contact = false;

            // Undeformed ski axis r_axis = pose.p + xp * x_K (exact match to eval_point lookup!)
            Vec3 r0 = pose.p + beam.x[e] * x_K;
            Vec3 r1 = pose.p + beam.x[e + 1] * x_K;
            double x0 = dot(r0, terrain.x_s), y0 = dot(r0, terrain.y_s);
            double x1 = dot(r1, terrain.x_s), y1 = dot(r1, terrain.y_s);
            double dx = x1 - x0, dy = y1 - y0;
            double len2 = dx * dx + dy * dy;
            double pad = 1.01 * hc;

            int32_t ix0 = static_cast<int32_t>(std::floor((std::min(x0, x1) - pad) / hc));
            int32_t ix1 = static_cast<int32_t>(std::ceil((std::max(x0, x1) + pad) / hc));
            int32_t iy0 = static_cast<int32_t>(std::floor((std::min(y0, y1) - pad) / hc));
            int32_t iy1 = static_cast<int32_t>(std::ceil((std::max(y0, y1) + pad) / hc));

            for (int32_t ix = ix0; ix <= ix1; ++ix) {
                double px = ix * hc;
                for (int32_t iy = iy0; iy <= iy1; ++iy) {
                    double py = iy * hc;
                    double t = (len2 > 1e-20) ? (((px - x0) * dx + (py - y0) * dy) / len2) : 0.5;
                    if (t < -1e-9 || t > 1.0 + 1e-9) continue;
                    double xi = std::clamp(t, 0.0, 1.0);
                    double cx_t = x0 + xi * dx, cy_t = y0 + xi * dy;
                    // Include closed 1-cell neighborhood (<= 1.01*hc) so a ski on a grid line stamps both sides (no V-kink!)
                    if (std::abs(px - cx_t) > pad || std::abs(py - cy_t) > pad) continue;
                    double xp = beam.x[e] + xi * beam.he;
                    double b = beam.ski.half_width(xp);

                    double w, dw, tau, dtau;
                    beam.eval_elem(q, e, xi, w, dw, tau, dtau);
                    double W = 2.0 * b;
                    double b_dx = beam.ski.half_width_dx(xp);
                    double h0 = beam.ski.rest_height(xp);
                    double h0_dx = beam.ski.rest_height_dx(xp);

                    Vec3 r_c = pose.p + xp * x_K + (w + h0) * z_K;
                    double ct = std::cos(tau), st = std::sin(tau);
                    Vec3 c0 = ct * y_K + st * z_K;
                    Vec3 dc0 = -st * y_K + ct * z_K;
                    double nc0 = dot(terrain.n, c0);
                    double s = (nc0 >= 0.0) ? 1.0 : -1.0;
                    Vec3 r_e = r_c - (s * b) * c0;
                    double ex_s = dot(r_e, terrain.x_s);
                    double ey_s = dot(r_e, terrain.y_s);
                    double depth = terrain.surface_height(ex_s, ey_s) - dot(terrain.n, r_e);
                    if (depth <= 0.0) continue;
                    any_contact = true;

                    double a0 = std::asin(std::clamp(std::abs(nc0), 0.0, 1.0));
                    double sa0 = std::sin(a0);
                    double w0 = (a0 < kFlatTol || sa0 < 1e-12) ? W : std::min(W, depth / sa0);
                    double kappa = std::min(1.0, 4.0 * (1.0 - w0 / W));

                    Vec3 rc_dx = x_K + (dw + h0_dx) * z_K;
                    Vec3 tv = normalized(rc_dx - (s * kappa) * (b_dx * c0 + b * dtau * dc0));
                    Vec3 c = normalized(c0 - dot(c0, tv) * tv);
                    double nc = dot(terrain.n, c);
                    s = (nc >= 0.0) ? 1.0 : -1.0;
                    double a = std::asin(std::clamp(std::abs(nc), 0.0, 1.0));
                    Vec3 n_w = s * c;
                    Vec3 c_par = n_w - dot(n_w, terrain.n) * terrain.n;
                    double c_par_n = norm(c_par);
                    Vec3 nt = cross(terrain.n, tv);
                    Vec3 m = (norm(nt) > 1e-12) ? ((-s / norm(nt)) * nt) : (-s * terrain.y_s);
                    Vec3 u_base = (c_par_n > 1e-10) ? (c_par / c_par_n) : (-m);
                    double ux = dot(u_base, terrain.x_s);
                    double uy = dot(u_base, terrain.y_s);

                    tr.stamp_node(ix, iy, ex_s, ey_s, ux, uy, depth, a, W, s, was_air);
                }
            }
            in_air_flags[e] = any_contact ? 0 : 1;
        }
    }

    // Assemble distributed body (gravity - rigid/centripetal frame acceleration) load vector on beam DOFs
    void assemble_body_load(const std::vector<double>& q, const SolePose& pose,
                            const Vec3& x_K, const Vec3& y_K, const Vec3& z_K,
                            std::vector<double>& f_body) const {
        f_body.assign(beam.ndof, 0.0);
        Vec3 g_w{0.0, 0.0, -kGravity};
        double rho = beam.ski.rho();
        double dw_x = dot(pose.dw, x_K);
        double wy = dot(pose.w, y_K);
        double wz = dot(pose.w, z_K);

        for (int e = 0; e < beam.N - 1; ++e) {
            int bdof[4] = {3 * e, 3 * e + 1, 3 * (e + 1), 3 * (e + 1) + 1};
            int tdof[2] = {3 * e + 2, 3 * (e + 1) + 2};
            for (int gp = 0; gp < 4; ++gp) {
                double xi = kGL4X[gp];
                double wt = kGL4W[gp] * beam.he;
                double xp = beam.x[e] + xi * beam.he;
                double w, dw, tau, dtau;
                beam.eval_elem(q, e, xi, w, dw, tau, dtau);
                double h0 = beam.ski.rest_height(xp);
                Vec3 d = xp * x_K + (w + h0) * z_K;
                Vec3 a_frame = pose.a + cross(pose.dw, d) + cross(pose.w, cross(pose.w, d));
                double qw = rho * dot(g_w - a_frame, z_K);

                double N_h[4];
                hermite_N(xi, beam.he, N_h);
                for (int a = 0; a < 4; ++a) {
                    f_body[bdof[a]] += wt * qw * N_h[a];
                }

                double Jt = beam.ski.twist_inertia(xp);
                double qtau = -Jt * (dw_x + wy * wz);
                f_body[tdof[0]] += wt * qtau * (1.0 - xi);
                f_body[tdof[1]] += wt * qtau * xi;
            }
        }
    }

    // Solve bordered banded linear system [A, G^T; G, 0] [dq; dlam] = [rq; rlam]
    // using already-factored banded A and pre-solved Y = A^{-1} G^T and 3x3 Schur S = G Y.
    struct FactoredBordered {
        BandedMatrix A;
        std::array<std::vector<double>, 3> Y;
        double S[3][3] = {};
        bool valid = false;

        bool factor(const SkiBeam& beam, const BandedMatrix& A_in) {
            A = A_in;
            if (!A.factorize()) {
                valid = false;
                return false;
            }
            for (int c = 0; c < 3; ++c) {
                Y[c] = beam.G[c];
                A.solve_inplace(Y[c].data());
            }
            for (int r = 0; r < 3; ++r) {
                for (int c = 0; c < 3; ++c) {
                    double s = 0.0;
                    for (int i = 0; i < beam.ndof; ++i) s += beam.G[r][i] * Y[c][i];
                    S[r][c] = s;
                }
            }
            valid = true;
            return true;
        }

        bool solve(const SkiBeam& beam, const std::vector<double>& rq, const double rlam[3],
                   std::vector<double>& dq, double dlam[3]) const {
            if (!valid) return false;
            dq = rq;
            A.solve_inplace(dq.data());
            double rhs[3];
            for (int r = 0; r < 3; ++r) {
                double gz = 0.0;
                for (int i = 0; i < beam.ndof; ++i) gz += beam.G[r][i] * dq[i];
                rhs[r] = gz - rlam[r];
            }
            if (!solve3x3(S, rhs, dlam)) return false;
            for (int i = 0; i < beam.ndof; ++i) {
                dq[i] -= Y[0][i] * dlam[0] + Y[1][i] * dlam[1] + Y[2][i] * dlam[2];
            }
            return true;
        }
    };

    // Solve one implicit SDIRK2 stage:
    // dq = (q - q_tilde) / gh, ddq = (dq - v_tilde) / gh
    // Residual: M ddq + C dq + K q + G^T lam - f_body(q) - f_snow(q, dq) = 0, G q = 0
    struct StageResult {
        std::vector<double> q;
        std::vector<double> dq;
        std::vector<double> ddq;
        std::vector<double> rq;
        double lam[3] = {};
        Vec3 snow_F{0.0, 0.0, 0.0};
        Vec3 snow_M{0.0, 0.0, 0.0};
        double P_cut = 0.0;
        double P_pack = 0.0;
        double P_glide = 0.0;
        double P_damp = 0.0;
        double tail_vout_num = 0.0;
        double tail_vout_den = 0.0;
        double min_n = 0.0;
        double max_sr = 0.0;
        FactoredBordered fac;
        std::vector<NodeQuad> quads;
        std::vector<double> dFM_dq; // size ndof * 6: d(snow_F, snow_M)/d(q_j) at stage root
    };

    void eval_stage_residual(const std::vector<double>& q, const std::vector<double>& q_tilde,
                             const std::vector<double>& v_tilde, double gh,
                             const double lam[3], const SolePose& pose,
                             const WorldTrench& tr, const std::vector<uint8_t>& in_air,
                             std::vector<double>& rq, double rlam[3],
                             std::vector<double>& dq_out, std::vector<double>& ddq_out,
                             Vec3& snow_F, Vec3& snow_M,
                             double& P_cut, double& P_pack, double& P_glide,
                             double& tail_num, double& tail_den,
                             double& local_min_n, double& local_max_sr,
                             const NodeQuad* cached_quads = nullptr) const {
        int nd = beam.ndof;
        double inv_gh = 1.0 / gh;
        dq_out.resize(nd);
        ddq_out.resize(nd);
        for (int i = 0; i < nd; ++i) {
            dq_out[i] = (q[i] - q_tilde[i]) * inv_gh;
            ddq_out[i] = (dq_out[i] - v_tilde[i]) * inv_gh;
        }

        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);

        std::vector<double> Mddq, Kq, Kdq, f_body;
        beam.matvec(beam.M_band, ddq_out, Mddq);
        beam.matvec(beam.K_band, q, Kq);
        beam.matvec(beam.K_band, dq_out, Kdq);
        assemble_body_load(q, pose, x_K, y_K, z_K, f_body);

        std::vector<double> f_snow(nd, 0.0);
        snow_F = snow_M = {0.0, 0.0, 0.0};
        P_cut = P_pack = P_glide = 0.0;
        tail_num = tail_den = 0.0;
        local_min_n = 0.0;
        local_max_sr = 0.0;

        for (int e = 0; e < beam.N - 1; ++e) {
            double ef[6];
            eval_element_snow(e, q, dq_out, pose, x_K, y_K, z_K, tr, in_air[e] != 0,
                              ef, snow_F, snow_M, P_cut, P_pack, P_glide,
                              tail_num, tail_den, local_min_n, local_max_sr,
                              cached_quads ? &cached_quads[static_cast<size_t>(e) * n_sp] : nullptr);
            int base = 3 * e;
            for (int k = 0; k < 6; ++k) f_snow[base + k] += ef[k];
        }

        rq.resize(nd);
        for (int i = 0; i < nd; ++i) {
            double gt_lam = beam.G[0][i] * lam[0] + beam.G[1][i] * lam[1] + beam.G[2][i] * lam[2];
            rq[i] = Mddq[i] + beam.beta * Kdq[i] + Kq[i] + gt_lam - f_body[i] - f_snow[i];
        }
        for (int c = 0; c < 3; ++c) {
            double gq = 0.0;
            for (int i = 0; i < nd; ++i) gq += beam.G[c][i] * q[i];
            rlam[c] = gq;
        }
    }

    void assemble_stage_jacobian(const std::vector<double>& q, const std::vector<double>& q_tilde,
                                 double gh, const SolePose& pose,
                                 const WorldTrench& tr, const std::vector<uint8_t>& in_air,
                                 BandedMatrix& A, const NodeQuad* cached_quads = nullptr,
                                 std::vector<double>* dFM_dq_out = nullptr) const {
        int nd = beam.ndof;
        double inv_gh = 1.0 / gh;
        double inv_gh2 = inv_gh * inv_gh;
        double k_scale = 1.0 + beam.beta * inv_gh;

        if (dFM_dq_out) dFM_dq_out->assign(static_cast<size_t>(nd) * 6, 0.0);

        A.init(nd, SkiBeam::kBW);
        const int stride = 2 * SkiBeam::kBW + 1;
        for (int i = 0; i < nd; ++i) {
            int j0 = std::max(0, i - SkiBeam::kBW);
            int j1 = std::min(nd - 1, i + SkiBeam::kBW);
            const double* krow = &beam.K_band[static_cast<size_t>(i) * stride];
            const double* mrow = &beam.M_band[static_cast<size_t>(i) * stride];
            for (int j = j0; j <= j1; ++j) {
                A.at(i, j) = inv_gh2 * mrow[j - i + SkiBeam::kBW] + k_scale * krow[j - i + SkiBeam::kBW];
            }
        }

        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);

        // Centripetal stiffness -d(f_body)/dq: a_frame has (w x (w x (w_z z_K))) . z_K = -(wx^2 + wy^2) w
        // So f_body_z += +rho (wx^2 + wy^2) w => -df_body/dq = -rho (wx^2 + wy^2) M_w
        double w_perp2 = std::pow(dot(pose.w, x_K), 2) + std::pow(dot(pose.w, y_K), 2);
        if (w_perp2 > 1e-12) {
            for (int i = 0; i < beam.N; ++i) {
                for (int a = 0; a < 2; ++a) {
                    int ri = 3 * i + a;
                    int j0 = std::max(0, ri - SkiBeam::kBW);
                    int j1 = std::min(nd - 1, ri + SkiBeam::kBW);
                    const double* mrow = &beam.M_band[static_cast<size_t>(ri) * stride];
                    for (int j = j0; j <= j1; ++j) {
                        if (j % 3 != 2) {
                            A.at(ri, j) -= w_perp2 * mrow[j - ri + SkiBeam::kBW];
                        }
                    }
                }
            }
        }

        // Local 6x6 elemental contact tangent -d(f_snow)/dq (includes dq = (q - q_tilde)/gh)
        std::vector<double> q_tmp = q;
        std::vector<double> dq_tmp(nd);
        for (int i = 0; i < nd; ++i) dq_tmp[i] = (q[i] - q_tilde[i]) * inv_gh;

        double ef0[6], ef1[6];
        Vec3 dF, dM;
        double dc, dp, dg, tn, td, lmn, lms;

        for (int e = 0; e < beam.N - 1; ++e) {
            // Quick proximity check: skip if both endpoints are clearly in air (> 5 mm above snow)
            bool maybe_contact = false;
            for (int end = 0; end < 2; ++end) {
                int idx = e + end;
                double xp = beam.x[idx];
                double w = q[3 * idx], tau = q[3 * idx + 2];
                double b = beam.ski.half_width(xp);
                Vec3 r_c = pose.p + xp * x_K + (w + beam.h0[idx]) * z_K;
                Vec3 c0 = std::cos(tau) * y_K + std::sin(tau) * z_K;
                double s = (dot(terrain.n, c0) >= 0.0) ? 1.0 : -1.0;
                Vec3 r_e = r_c - (s * b) * c0;
                double h_s = terrain.surface_height(dot(r_e, terrain.x_s), dot(r_e, terrain.y_s));
                if (h_s - dot(terrain.n, r_e) > -2e-3) {
                    maybe_contact = true;
                    break;
                }
            }
            if (!maybe_contact) continue;

            const NodeQuad* eq = cached_quads ? &cached_quads[static_cast<size_t>(e) * n_sp] : nullptr;
            Vec3 sF0{0.0, 0.0, 0.0}, sM0{0.0, 0.0, 0.0};
            eval_element_snow(e, q_tmp, dq_tmp, pose, x_K, y_K, z_K, tr, in_air[e] != 0,
                              ef0, sF0, sM0, dc, dp, dg, tn, td, lmn, lms, eq);

            int base = 3 * e;
            // Use 1e-9 m perturbation on w and mirror-symmetric perturbation on tau aligned with depth change
            double vz_local = dot(pose.v, z_K);
            double ew0 = (dq_tmp[base + 0] + vz_local <= 0.0) ? -1e-9 : 1e-9;
            double ew1 = (dq_tmp[base + 3] + vz_local <= 0.0) ? -1e-9 : 1e-9;
            double tau_mid = 0.5 * (q_tmp[base + 2] + q_tmp[base + 5]);
            Vec3 c0_mid = std::cos(tau_mid) * y_K + std::sin(tau_mid) * z_K;
            double s_mid = (dot(terrain.n, c0_mid) >= 0.0) ? 1.0 : -1.0;
            double et0 = -s_mid * ((ew0 < 0.0) ? -1e-8 : 1e-8);
            double et1 = -s_mid * ((ew1 < 0.0) ? -1e-8 : 1e-8);
            double eps_dof[6] = {ew0, 1e-7, et0, ew1, 1e-7, et1};
            for (int col = 0; col < 6; ++col) {
                int gd = base + col;
                double h_fd = eps_dof[col];
                double old_q = q_tmp[gd];
                double old_dq = dq_tmp[gd];
                q_tmp[gd] = old_q + h_fd;
                dq_tmp[gd] = (q_tmp[gd] - q_tilde[gd]) * inv_gh;

                Vec3 sF1{0.0, 0.0, 0.0}, sM1{0.0, 0.0, 0.0};
                eval_element_snow(e, q_tmp, dq_tmp, pose, x_K, y_K, z_K, tr, in_air[e] != 0,
                                  ef1, sF1, sM1, dc, dp, dg, tn, td, lmn, lms, eq);

                q_tmp[gd] = old_q;
                dq_tmp[gd] = old_dq;

                double inv_h = 1.0 / h_fd;
                for (int row = 0; row < 6; ++row) {
                    double df = (ef1[row] - ef0[row]) * inv_h;
                    A.add(base + row, gd, -df);
                }
                if (dFM_dq_out) {
                    double* dst = &(*dFM_dq_out)[static_cast<size_t>(gd) * 6];
                    dst[0] += (sF1.x - sF0.x) * inv_h;
                    dst[1] += (sF1.y - sF0.y) * inv_h;
                    dst[2] += (sF1.z - sF0.z) * inv_h;
                    dst[3] += (sM1.x - sM0.x) * inv_h;
                    dst[4] += (sM1.y - sM0.y) * inv_h;
                    dst[5] += (sM1.z - sM0.z) * inv_h;
                }
            }
            (void)dF; (void)dM;
        }
    }

    StageResult solve_stage(const std::vector<double>& q_init, const std::vector<double>& q_tilde,
                            const std::vector<double>& v_tilde, double gh,
                            const SolePose& pose, const WorldTrench& tr,
                            const std::vector<uint8_t>& in_air, bool keep_factor = false,
                            bool need_dFM = false) const {
        StageResult sr;
        sr.q = q_init;
        double lam[3] = {0.0, 0.0, 0.0};

        // Pre-fetch 4 bilinear trench node pointers ONCE per Gauss point (r_axis is invariant to q!)
        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);
        std::vector<NodeQuad> quads;
        prefetch_quads(pose, x_K, tr, quads);
        const NodeQuad* qptr = quads.data();

        std::vector<double> rq, dq_step, q_try, q_at_fac, dFM_cur;
        double rlam[3], dlam[3], lam_try[3];
        BandedMatrix A;
        FactoredBordered fac;
        bool fac_fresh = false;

        auto res_norm = [&](const std::vector<double>& r, const double rl[3]) {
            double s = 0.0;
            for (double v : r) s += v * v;
            for (int c = 0; c < 3; ++c) s += 1e12 * rl[c] * rl[c];
            return std::sqrt(s);
        };

        eval_stage_residual(sr.q, q_tilde, v_tilde, gh, lam, pose, tr, in_air,
                            rq, rlam, sr.dq, sr.ddq, sr.snow_F, sr.snow_M,
                            sr.P_cut, sr.P_pack, sr.P_glide, sr.tail_vout_num, sr.tail_vout_den,
                            sr.min_n, sr.max_sr, qptr);
        double cur_norm = res_norm(rq, rlam);

        double lm_damp = 0.0;
        for (int it = 0; it < 40; ++it) {
            if (cur_norm < 1e-9) break;
            if (!fac_fresh) {
                assemble_stage_jacobian(sr.q, q_tilde, gh, pose, tr, in_air, A, qptr,
                                        need_dFM ? &dFM_cur : nullptr);
                if (lm_damp > 0.0) {
                    for (int i = 0; i < beam.ndof; ++i) {
                        A.at(i, i) += lm_damp * std::max(1.0, std::abs(A.at(i, i)));
                    }
                }
                if (!fac.factor(beam, A)) {
                    lm_damp = (lm_damp == 0.0) ? 1e-3 : lm_damp * 10.0;
                    continue;
                }
                fac_fresh = true;
                q_at_fac = sr.q;
            }
            std::vector<double> neg_rq(rq.size());
            double neg_rlam[3];
            for (size_t i = 0; i < rq.size(); ++i) neg_rq[i] = -rq[i];
            for (int c = 0; c < 3; ++c) neg_rlam[c] = -rlam[c];
            if (!fac.solve(beam, neg_rq, neg_rlam, dq_step, dlam)) {
                lm_damp = (lm_damp == 0.0) ? 1e-3 : lm_damp * 10.0;
                fac_fresh = false;
                continue;
            }

            // Backtracking line search (up to 16 halvings down to 2^-15 so sharp 5 um ramps are resolved cleanly)
            double alpha = 1.0;
            bool accepted = false;
            double best_norm = cur_norm;
            std::vector<double> best_q = sr.q;
            double best_lam[3] = {lam[0], lam[1], lam[2]};

            q_try.resize(sr.q.size());
            for (int ls = 0; ls < 16; ++ls) {
                for (size_t i = 0; i < sr.q.size(); ++i) q_try[i] = sr.q[i] + alpha * dq_step[i];
                for (int c = 0; c < 3; ++c) lam_try[c] = lam[c] + alpha * dlam[c];
                std::vector<double> rq_t, dq_t, ddq_t;
                double rlam_t[3];
                Vec3 sF, sM;
                double pc, pp, pg, tn, td, mn, ms;
                eval_stage_residual(q_try, q_tilde, v_tilde, gh, lam_try, pose, tr, in_air,
                                    rq_t, rlam_t, dq_t, ddq_t, sF, sM, pc, pp, pg, tn, td, mn, ms, qptr);
                double nrm = res_norm(rq_t, rlam_t);
                if (nrm < best_norm || (ls == 0 && nrm < 1e-9)) {
                    best_norm = nrm;
                    best_q = q_try;
                    for (int c = 0; c < 3; ++c) best_lam[c] = lam_try[c];
                    rq = std::move(rq_t);
                    for (int c = 0; c < 3; ++c) rlam[c] = rlam_t[c];
                    sr.dq = std::move(dq_t);
                    sr.ddq = std::move(ddq_t);
                    sr.snow_F = sF;
                    sr.snow_M = sM;
                    sr.P_cut = pc;
                    sr.P_pack = pp;
                    sr.P_glide = pg;
                    sr.tail_vout_num = tn;
                    sr.tail_vout_den = td;
                    sr.min_n = mn;
                    sr.max_sr = ms;
                    accepted = true;
                    break;
                }
                alpha *= 0.5;
            }
            if (!accepted) {
                // Step didn't reduce residual: add LM damping and re-assemble instead of aborting unconverged!
                lm_damp = (lm_damp == 0.0) ? 1e-4 : std::min(1e4, lm_damp * 10.0);
                fac_fresh = false;
                if (lm_damp >= 1e4) break;
                continue;
            }
            double step_sz = 0.0;
            for (size_t i = 0; i < sr.q.size(); ++i) step_sz = std::max(step_sz, std::abs(best_q[i] - sr.q[i]));
            sr.q = std::move(best_q);
            for (int c = 0; c < 3; ++c) lam[c] = best_lam[c];
            bool fast_drop = (lm_damp == 0.0 && best_norm < 0.35 * cur_norm);
            cur_norm = best_norm;
            if (alpha >= 0.5) lm_damp *= 0.1;
            if (lm_damp < 1e-7) lm_damp = 0.0;
            if (!fast_drop) fac_fresh = false;
            if (cur_norm < 1e-9 || (step_sz < 1e-13 && cur_norm < 1e-5)) break;
        }
        for (int c = 0; c < 3; ++c) sr.lam[c] = lam[c];
        sr.rq = std::move(rq);
        sr.P_damp = beam.beta * beam.quadform(beam.K_band, sr.dq);
        if (keep_factor) {
            double q_shift = 1e9;
            if (fac_fresh && lm_damp == 0.0 && q_at_fac.size() == sr.q.size()) {
                q_shift = 0.0;
                for (size_t i = 0; i < sr.q.size(); ++i) q_shift = std::max(q_shift, std::abs(sr.q[i] - q_at_fac[i]));
            }
            if (q_shift > 1e-8 || (need_dFM && dFM_cur.empty())) {
                assemble_stage_jacobian(sr.q, q_tilde, gh, pose, tr, in_air, A, qptr,
                                        need_dFM ? &dFM_cur : nullptr);
                fac.factor(beam, A);
            }
            sr.fac = std::move(fac);
            sr.quads = std::move(quads);
            if (need_dFM) sr.dFM_dq = std::move(dFM_cur);
        }
        return sr;
    }

    // Compute static gravity equilibrium of the ski in the air for clean t=0 initialization
    std::vector<double> static_gravity_eq(const SolePose& pose) const {
        int nd = beam.ndof;
        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);
        std::vector<double> q0(nd, 0.0), f_body;
        SolePose static_p = pose;
        static_p.v = {0.0, 0.0, 0.0};
        static_p.w = {0.0, 0.0, 0.0};
        static_p.a = {0.0, 0.0, 0.0};
        static_p.dw = {0.0, 0.0, 0.0};
        assemble_body_load(q0, static_p, x_K, y_K, z_K, f_body);

        // Solve (K + eps*M) q + G^T lam = f_body, G q = 0 (exact since G spans nullspace of K!)
        BandedMatrix A;
        A.init(nd, SkiBeam::kBW);
        const int stride = 2 * SkiBeam::kBW + 1;
        for (int i = 0; i < nd; ++i) {
            int j0 = std::max(0, i - SkiBeam::kBW);
            int j1 = std::min(nd - 1, i + SkiBeam::kBW);
            const double* krow = &beam.K_band[static_cast<size_t>(i) * stride];
            const double* mrow = &beam.M_band[static_cast<size_t>(i) * stride];
            for (int j = j0; j <= j1; ++j) {
                A.at(i, j) = krow[j - i + SkiBeam::kBW] + 1e-6 * mrow[j - i + SkiBeam::kBW];
            }
        }
        FactoredBordered fac;
        if (!fac.factor(beam, A)) return q0;
        double zero_rl[3] = {0.0, 0.0, 0.0}, lam[3] = {};
        fac.solve(beam, f_body, zero_rl, q0, lam);
        return q0;
    }

    // Compute exact 3-D Newton-Euler sole reaction (force, moment) and optional kinetic+elastic stored_J
    void compute_sole_reaction(const std::vector<double>& q, const std::vector<double>& dq,
                               const std::vector<double>& ddq, const SolePose& pose,
                               const Vec3& snow_F, const Vec3& snow_M,
                               Vec3& out_F, Vec3& out_M, double* out_stored_J) const {
        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);
        Vec3 g_w{0.0, 0.0, -kGravity};
        double rho = beam.ski.rho();

        Vec3 body_F{0.0, 0.0, 0.0};
        Vec3 body_M{0.0, 0.0, 0.0};
        double T_kin = 0.0;

        double wx = dot(pose.w, x_K);
        double wy = dot(pose.w, y_K);
        double wz = dot(pose.w, z_K);
        double dwx = dot(pose.dw, x_K);
        double dwz = dot(pose.dw, z_K);

        for (int e = 0; e < beam.N - 1; ++e) {
            for (int gp = 0; gp < 4; ++gp) {
                double xi = kGL4X[gp];
                double wt = kGL4W[gp] * beam.he;
                double xp = beam.x[e] + xi * beam.he;
                double w, dw, tau, dtau;
                double w_dot, dw_dot, tau_dot, dtau_dot;
                double w_ddot, dw_ddot, tau_ddot, dtau_ddot;
                beam.eval_elem(q, e, xi, w, dw, tau, dtau);
                beam.eval_elem(dq, e, xi, w_dot, dw_dot, tau_dot, dtau_dot);
                beam.eval_elem(ddq, e, xi, w_ddot, dw_ddot, tau_ddot, dtau_ddot);

                double h0 = beam.ski.rest_height(xp);
                Vec3 d = xp * x_K + (w + h0) * z_K;
                Vec3 a_pt = pose.a + cross(pose.dw, d) + cross(pose.w, cross(pose.w, d)) +
                            2.0 * cross(pose.w, w_dot * z_K) + w_ddot * z_K;

                Vec3 df = (wt * rho) * (g_w - a_pt);
                body_F += df;
                body_M += cross(d, df);

                double Jt = beam.ski.twist_inertia(xp);
                double wx_s = wx + tau_dot;
                double Ix_term = Jt * (dwx + tau_ddot + wy * wz);
                double Iz_term = Jt * (dwz - wx_s * wy);
                body_M -= wt * (Ix_term * x_K + Iz_term * z_K);

                if (out_stored_J) {
                    Vec3 v_pt = pose.v + cross(pose.w, d) + w_dot * z_K;
                    T_kin += 0.5 * wt * rho * norm2(v_pt) + 0.5 * wt * Jt * (wx_s * wx_s + wz * wz);
                }
            }
        }

        out_F = snow_F + body_F;
        out_M = snow_M + body_M;
        if (out_stored_J) {
            double U_el = 0.5 * beam.quadform(beam.K_band, q);
            *out_stored_J = U_el + T_kin;
        }
    }

    // Saved per-substep data for zero-refactorization Implicit Function Theorem derivatives
    struct SubstepRec {
        double s_1 = 0.0, s_b = 0.0, h_sub = 0.0, gh = 0.0;
        std::vector<double> q_in, dq_in;
        std::vector<double> q1, dq1, rq1;
        double lam1[3] = {};
        FactoredBordered fac1;
        std::vector<uint8_t> air_pre1;
        std::unordered_map<int64_t, TrenchNode> overlay_pre1;

        std::vector<double> q_tilde2, v_tilde2;
        std::vector<double> q2, dq2, rq2;
        double lam2[3] = {};
        FactoredBordered fac2;
        std::vector<uint8_t> air_pre2;
        std::unordered_map<int64_t, TrenchNode> overlay_pre2;
    };

    // Core step runner (used for nominal trial).
    // Does NOT touch committed state; operates on a provided WorldTrench overlay.
    struct StepRunResult {
        Vec3 force, moment, snow_F, snow_M;
        StepInfo info;
        std::vector<double> q, dq, ddq;
        std::vector<uint8_t> in_air;
        double min_n = 0.0, max_sr = 0.0;
        std::vector<SubstepRec> substeps;
        std::vector<double> last_dFM_dq;
    };

    StepRunResult run_step_internal(const SolePose& p0, const SolePose& p1, double dt,
                                    const std::vector<double>& q_start, const std::vector<double>& dq_start,
                                    WorldTrench& tr, bool keep_factors,
                                    bool record_overlay) const {
        StepRunResult res;
        tr.clear_overlay();

        // Keep per-substep travel <= 8 mm (bilinear z_max interpolation cancels O(h_c) grid phase error).
        double travel = norm(p1.p - p0.p);
        int n_sub = 1;
        if (tr.memory && travel > 0.008) {
            n_sub = std::min(16, static_cast<int>(std::ceil(travel / 0.008)));
        }

        std::vector<double> q_cur = q_start;
        std::vector<double> dq_cur = dq_start;
        std::vector<uint8_t> air_cur = comm_in_air;

        double total_cut_J = 0.0, total_pack_J = 0.0, total_glide_J = 0.0, total_damp_J = 0.0;
        double step_min_n = 0.0, step_max_sr = 0.0;

        StageResult s2_last;
        double h_sub = dt / n_sub;
        double gh = kGamma * h_sub;
        if (keep_factors) res.substeps.reserve(n_sub);

        for (int sub = 0; sub < n_sub; ++sub) {
            double s_1 = (sub + kGamma) / n_sub;
            double s_b = static_cast<double>(sub + 1) / n_sub;

            SubstepRec rec;
            if (keep_factors) {
                rec.s_1 = s_1;
                rec.s_b = s_b;
                rec.h_sub = h_sub;
                rec.gh = gh;
                rec.q_in = q_cur;
                rec.dq_in = dq_cur;
                rec.air_pre1 = air_cur;
                rec.overlay_pre1 = tr.overlay;
            }

            // Interpolate poses at Stage 1 and Stage 2
            SolePose pose1, pose2;
            hermite_pose(p0.p, p0.q, p0.v, p0.w, p1.p, p1.q, p1.v, p1.w, dt, s_1,
                         pose1.p, pose1.q, pose1.v, pose1.w, pose1.a, pose1.dw);
            if (sub == n_sub - 1) {
                pose2 = p1; // Exact proposed end-of-step pose, vel, AND acc!
            } else {
                hermite_pose(p0.p, p0.q, p0.v, p0.w, p1.p, p1.q, p1.v, p1.w, dt, s_b,
                             pose2.p, pose2.q, pose2.v, pose2.w, pose2.a, pose2.dw);
            }

            // Stage 1: q_tilde = q_cur, v_tilde = dq_cur
            StageResult s1 = solve_stage(q_cur, q_cur, dq_cur, gh, pose1, tr, air_cur, keep_factors, false);

            // Stamp true solved state at s_1
            if (tr.memory) {
                stamp_ski(s1.q, pose1, air_cur, tr);
            }

            // Stage 2: Alexander SDIRK2
            std::vector<double> q_tilde2(beam.ndof), v_tilde2(beam.ndof);
            double c1 = (1.0 - kGamma) * h_sub;
            double c2 = (1.0 - kGamma) / kGamma;
            for (int i = 0; i < beam.ndof; ++i) {
                q_tilde2[i] = q_cur[i] + c1 * s1.dq[i];
                v_tilde2[i] = dq_cur[i] + c2 * (s1.dq[i] - dq_cur[i]);
            }

            if (keep_factors) {
                rec.q1 = s1.q;
                rec.dq1 = s1.dq;
                rec.rq1 = std::move(s1.rq);
                for (int c = 0; c < 3; ++c) rec.lam1[c] = s1.lam[c];
                rec.fac1 = std::move(s1.fac);
                rec.q_tilde2 = q_tilde2;
                rec.v_tilde2 = v_tilde2;
                rec.air_pre2 = air_cur;
                rec.overlay_pre2 = tr.overlay;
            }

            bool is_last_sub = (sub == n_sub - 1);
            StageResult s2 = solve_stage(s1.q, q_tilde2, v_tilde2, gh, pose2, tr, air_cur,
                                         keep_factors, keep_factors && is_last_sub);

            if (keep_factors) {
                rec.q2 = s2.q;
                rec.dq2 = s2.dq;
                rec.rq2 = std::move(s2.rq);
                for (int c = 0; c < 3; ++c) rec.lam2[c] = s2.lam[c];
                rec.fac2 = std::move(s2.fac);
                res.substeps.push_back(std::move(rec));
            }

            // Stamp true solved state at s_b
            if (tr.memory && (record_overlay || !is_last_sub)) {
                stamp_ski(s2.q, pose2, air_cur, tr);
            }

            double w1 = (1.0 - kGamma) * h_sub;
            double w2 = kGamma * h_sub;
            total_cut_J += w1 * s1.P_cut + w2 * s2.P_cut;
            total_pack_J += w1 * s1.P_pack + w2 * s2.P_pack;
            total_glide_J += w1 * s1.P_glide + w2 * s2.P_glide;
            total_damp_J += w1 * s1.P_damp + w2 * s2.P_damp;

            step_min_n = std::min(step_min_n, std::min(s1.min_n, s2.min_n));
            step_max_sr = std::max(step_max_sr, std::max(s1.max_sr, s2.max_sr));

            q_cur = s2.q;
            dq_cur = s2.dq;
            if (sub == n_sub - 1) {
                s2_last = std::move(s2);
            }
        }

        double stored_J = 0.0;
        compute_sole_reaction(s2_last.q, s2_last.dq, s2_last.ddq, p1, s2_last.snow_F, s2_last.snow_M,
                              res.force, res.moment, &stored_J);

        res.snow_F = s2_last.snow_F;
        res.snow_M = s2_last.snow_M;
        res.q = s2_last.q;
        res.dq = s2_last.dq;
        res.ddq = s2_last.ddq;
        res.last_dFM_dq = std::move(s2_last.dFM_dq);
        res.in_air = std::move(air_cur);
        res.min_n = step_min_n;
        res.max_sr = step_max_sr;

        // Populate INFO_KEYS at end of step
        Vec3 x_K, y_K, z_K;
        qaxes(p1.q, x_K, y_K, z_K);
        // Depth at x = 0 (boot center)
        double wb, dwb, taub, dtaub;
        beam.eval_elem(s2_last.q, beam.boot_elem, beam.boot_xi, wb, dwb, taub, dtaub);
        double bb = beam.ski.half_width(0.0);
        Vec3 c0b = std::cos(taub) * y_K + std::sin(taub) * z_K;
        double sb = (dot(terrain.n, c0b) >= 0.0) ? 1.0 : -1.0;
        Vec3 r_eb = p1.p + (wb + beam.ski.rest_height(0.0)) * z_K - (sb * bb) * c0b;
        double h_sb = terrain.surface_height(dot(r_eb, terrain.x_s), dot(r_eb, terrain.y_s));
        res.info.depth = h_sb - dot(terrain.n, r_eb);

        // Attack angle under boot against ski axis (SPEC 3 / frames.py)
        double vx_p = dot(p1.v, x_K) - dot(p1.v, terrain.n) * dot(x_K, terrain.n);
        double vy_p = dot(cross(p1.v, x_K), terrain.n);
        res.info.attack = (std::abs(vx_p) + std::abs(vy_p) > 1e-12) ? std::atan2(vy_p, vx_p) : 0.0;

        // Tail-third load-weighted outward slip speed
        res.info.slip = (s2_last.tail_vout_den > 1e-9) ? (s2_last.tail_vout_num / s2_last.tail_vout_den) : 0.0;

        // Grip margin: |edge| - load_tilt
        double edge_boot = std::asin(std::clamp(dot(terrain.n, y_K), -1.0, 1.0));
        Vec3 nt = cross(terrain.n, x_K);
        double nt_n = norm(nt);
        Vec3 m_boot = (nt_n > 1e-12) ? ((-sb / nt_n) * nt) : (-sb * terrain.y_s);
        double F_n = dot(s2_last.snow_F, terrain.n);
        double F_in = dot(s2_last.snow_F, m_boot);
        double load_tilt = (F_n > 1e-6) ? std::atan2(F_in, F_n) : 0.0;
        res.info.grip_margin = std::abs(edge_boot) - load_tilt;

        res.info.cut_J = total_cut_J;
        res.info.pack_J = total_pack_J;
        res.info.glide_J = total_glide_J;
        res.info.stored_J = stored_J;
        res.info.damping_J = total_damp_J;
        return res;
    }

    // Main trial() method: solves step, computes all three 6x6 derivatives via fast IFT, stores pending state without committing.
    TrialOutput trial(const SolePose& p1, double dt, bool compute_jacobians = true) {
        SolePose p0;
        std::vector<double> q_start = comm_q;
        std::vector<double> dq_start = comm_dq;
        if (has_state) {
            p0 = comm_pose;
        } else {
            // Extrapolate start pose cleanly on first call and start from static gravity sag
            p0.p = p1.p - dt * p1.v + (0.5 * dt * dt) * p1.a;
            p0.q = qnormalise(qmul(qexp(-dt * p1.w), p1.q));
            p0.v = p1.v - dt * p1.a;
            p0.w = p1.w - dt * p1.dw;
            p0.a = p1.a;
            p0.dw = p1.dw;
            q_start = static_gravity_eq(p0);
            dq_start.assign(beam.ndof, 0.0);
        }

        // Run nominal step and populate trench.overlay for potential commit()
        StepRunResult nom = run_step_internal(p0, p1, dt, q_start, dq_start, trench, compute_jacobians, true);

        TrialOutput out;
        out.force = nom.force;
        out.moment = nom.moment;
        out.snow_force = nom.snow_F;
        out.snow_moment = nom.snow_M;
        out.info = nom.info;

        // Save pending state
        has_pending = true;
        pend_pose = p1;
        pend_q = nom.q;
        pend_dq = nom.dq;
        pend_ddq = nom.ddq;
        pend_in_air = nom.in_air;

        if (!compute_jacobians) {
            min_normal_force = std::min(min_normal_force, nom.min_n);
            max_side_ratio = std::max(max_side_ratio, nom.max_sr);
            return out;
        }

        // Save nominal overlay so derivative probes never disturb the pending overlay
        auto saved_overlay = std::move(trench.overlay);
        trench.overlay.clear();

        auto fill_col = [](double J[36], int col, const Vec3& dF, const Vec3& dM, double scale) {
            J[0 * 6 + col] = dF.x * scale;
            J[1 * 6 + col] = dF.y * scale;
            J[2 * 6 + col] = dF.z * scale;
            J[3 * 6 + col] = dM.x * scale;
            J[4 * 6 + col] = dM.y * scale;
            J[5 * 6 + col] = dM.z * scale;
        };

        // Fast multi-substep Implicit Function Theorem sensitivity using zero-copy overlay pointers
        // and pre-fetched NodeQuad arrays (reused across all 18 derivative columns!).
        int nd = beam.ndof;
        int n_sub = static_cast<int>(nom.substeps.size());
        std::vector<double> rq_p, dq_tmp, ddq_tmp, q_til_p(nd), v_til_p(nd);
        double rl_p[3], zero_rl[3] = {0.0, 0.0, 0.0}, dlam[3];

        // Pre-fetch NodeQuad pointers ONCE per substep stage (safe because overlay_pre1/pre2 are frozen now)
        std::vector<std::vector<NodeQuad>> quads1(n_sub), quads2(n_sub);
        for (int sub = 0; sub < n_sub; ++sub) {
            const auto& rec = nom.substeps[sub];
            SolePose pose1, pose2;
            hermite_pose(p0.p, p0.q, p0.v, p0.w, p1.p, p1.q, p1.v, p1.w, dt, rec.s_1,
                         pose1.p, pose1.q, pose1.v, pose1.w, pose1.a, pose1.dw);
            if (sub == n_sub - 1) pose2 = p1;
            else hermite_pose(p0.p, p0.q, p0.v, p0.w, p1.p, p1.q, p1.v, p1.w, dt, rec.s_b,
                              pose2.p, pose2.q, pose2.v, pose2.w, pose2.a, pose2.dw);
            Vec3 x1, y1, z1, x2, y2, z2;
            qaxes(pose1.q, x1, y1, z1);
            qaxes(pose2.q, x2, y2, z2);
            trench.read_overlay = &rec.overlay_pre1;
            prefetch_quads(pose1, x1, trench, quads1[sub]);
            trench.read_overlay = &rec.overlay_pre2;
            prefetch_quads(pose2, x2, trench, quads2[sub]);
        }

        // Precompute Stage 1 nominal f_body + f_snow at sub == 0 when has_state (skips 3 matvecs for all 12 cols!)
        std::vector<double> s0_f0;
        if (has_state && n_sub > 0) {
            const auto& rec0 = nom.substeps[0];
            SolePose pose1;
            hermite_pose(p0.p, p0.q, p0.v, p0.w, p1.p, p1.q, p1.v, p1.w, dt, rec0.s_1,
                         pose1.p, pose1.q, pose1.v, pose1.w, pose1.a, pose1.dw);
            Vec3 x1, y1, z1;
            qaxes(pose1.q, x1, y1, z1);
            assemble_body_load(rec0.q1, pose1, x1, y1, z1, s0_f0);
            trench.read_overlay = &rec0.overlay_pre1;
            Vec3 sF{0.0, 0.0, 0.0}, sM{0.0, 0.0, 0.0};
            double pc = 0, pj = 0, pg = 0, tn = 0, td = 0, mn = 0, ms = 0;
            const NodeQuad* qp0 = quads1[0].data();
            for (int e = 0; e < beam.N - 1; ++e) {
                double ef[6];
                eval_element_snow(e, rec0.q1, rec0.dq1, pose1, x1, y1, z1, trench, rec0.air_pre1[e] != 0,
                                  ef, sF, sM, pc, pj, pg, tn, td, mn, ms, &qp0[static_cast<size_t>(e) * n_sp]);
                int base = 3 * e;
                for (int k = 0; k < 6; ++k) s0_f0[base + k] += ef[k];
            }
        }

        auto add_dFM_dq = [&](const std::vector<double>& dq_vec, double scale, Vec3& F_io, Vec3& M_io) {
            if (nom.last_dFM_dq.empty()) return;
            for (int i = 0; i < nd; ++i) {
                double qi = dq_vec[i] * scale;
                if (qi == 0.0) continue;
                const double* src = &nom.last_dFM_dq[static_cast<size_t>(i) * 6];
                F_io.x += src[0] * qi;
                F_io.y += src[1] * qi;
                F_io.z += src[2] * qi;
                M_io.x += src[3] * qi;
                M_io.y += src[4] * qi;
                M_io.z += src[5] * qi;
            }
        };

        std::vector<double> sens_q(nd), sens_v(nd), sens_q_til2(nd), sens_v_til2(nd);
        std::vector<double> dr(nd), sens_q1(nd), sens_v1(nd), sens_q2(nd), sens_v2(nd);
        std::vector<double> qp_sole(nd), dqp_sole(nd), ddqp_sole(nd), f_p_tmp(nd), q_stamp(nd);
        std::vector<uint8_t> air_tmp;

        auto compute_col_ift = [&](const SolePose& pp, double eps,
                                   Vec3& out_dF, Vec3& out_dM) {
            SolePose p0_p = p0;
            if (!has_state) {
                p0_p.p = pp.p - dt * pp.v + (0.5 * dt * dt) * pp.a;
                p0_p.q = qnormalise(qmul(qexp(-dt * pp.w), pp.q));
                p0_p.v = pp.v - dt * pp.a;
                p0_p.w = pp.w - dt * pp.dw;
                p0_p.a = pp.a; p0_p.dw = pp.dw;
            }

            std::fill(sens_q.begin(), sens_q.end(), 0.0);
            std::fill(sens_v.begin(), sens_v.end(), 0.0);
            double inv_eps = 1.0 / eps;
            Vec3 last_sF_pose{0.0, 0.0, 0.0}, last_sM_pose{0.0, 0.0, 0.0};

            // Use a clean scratch overlay so intermediate stamps reflect the perturbed trajectory!
            trench.clear_overlay();
            trench.read_overlay = nullptr;
            air_tmp = comm_in_air;

            for (int sub = 0; sub < n_sub; ++sub) {
                const auto& rec = nom.substeps[sub];
                double inv_gh = 1.0 / rec.gh;

                SolePose pose1_p;
                hermite_pose(p0_p.p, p0_p.q, p0_p.v, p0_p.w, pp.p, pp.q, pp.v, pp.w, dt, rec.s_1,
                             pose1_p.p, pose1_p.q, pose1_p.v, pose1_p.w, pose1_p.a, pose1_p.dw);

                if (sub == 0 && has_state) {
                    // sub == 0 reads committed trench (overlay empty), sens_q == 0, sens_v == 0
                    Vec3 x1, y1, z1;
                    qaxes(pose1_p.q, x1, y1, z1);
                    assemble_body_load(rec.q1, pose1_p, x1, y1, z1, f_p_tmp);
                    Vec3 sF{0.0, 0.0, 0.0}, sM{0.0, 0.0, 0.0};
                    double pc = 0, pj = 0, pg = 0, tn = 0, td = 0, mn = 0, ms = 0;
                    const NodeQuad* qp1 = quads1[0].data();
                    for (int e = 0; e < beam.N - 1; ++e) {
                        double ef[6];
                        eval_element_snow(e, rec.q1, rec.dq1, pose1_p, x1, y1, z1, trench, rec.air_pre1[e] != 0,
                                          ef, sF, sM, pc, pj, pg, tn, td, mn, ms, &qp1[static_cast<size_t>(e) * n_sp]);
                        int base = 3 * e;
                        for (int k = 0; k < 6; ++k) f_p_tmp[base + k] += ef[k];
                    }
                    // r = Mddq + Cdq + Kq + G^T lam - (f_body + f_snow) => -dr/deps = +(f_p - f_0)/eps
                    for (int i = 0; i < nd; ++i) dr[i] = (f_p_tmp[i] - s0_f0[i]) * inv_eps;
                } else {
                    for (int i = 0; i < nd; ++i) {
                        q_til_p[i] = rec.q_in[i] + eps * sens_q[i];
                        v_til_p[i] = rec.dq_in[i] + eps * sens_v[i];
                    }
                    Vec3 sF, sM; double pc, pj, pg, tn, td, mn, ms;
                    const NodeQuad* q1ptr = (sub == 0 || !trench.memory) ? quads1[sub].data() : nullptr;
                    eval_stage_residual(rec.q1, q_til_p, v_til_p, rec.gh, rec.lam1, pose1_p, trench, air_tmp,
                                        rq_p, rl_p, dq_tmp, ddq_tmp, sF, sM, pc, pj, pg, tn, td, mn, ms, q1ptr);
                    for (int i = 0; i < nd; ++i) dr[i] = -(rq_p[i] - rec.rq1[i]) * inv_eps;
                }
                rec.fac1.solve(beam, dr, zero_rl, sens_q1, dlam);
                for (int i = 0; i < nd; ++i) sens_v1[i] = (sens_q1[i] - sens_q[i]) * inv_gh;

                // Stamp perturbed Stage 1 state into scratch overlay so Stage 2 sees exact d(trench)/d(p1)
                if (trench.memory) {
                    for (int i = 0; i < nd; ++i) q_stamp[i] = rec.q1[i] + eps * sens_q1[i];
                    stamp_ski(q_stamp, pose1_p, air_tmp, trench);
                }

                double c1 = (1.0 - kGamma) * rec.h_sub;
                double c2 = (1.0 - kGamma) / kGamma;
                for (int i = 0; i < nd; ++i) {
                    sens_q_til2[i] = sens_q[i] + c1 * sens_v1[i];
                    sens_v_til2[i] = sens_v[i] + c2 * (sens_v1[i] - sens_v[i]);
                }

                SolePose pose2_p;
                if (sub == n_sub - 1) pose2_p = pp;
                else hermite_pose(p0_p.p, p0_p.q, p0_p.v, p0_p.w, pp.p, pp.q, pp.v, pp.w, dt, rec.s_b,
                                  pose2_p.p, pose2_p.q, pose2_p.v, pose2_p.w, pose2_p.a, pose2_p.dw);

                for (int i = 0; i < nd; ++i) {
                    q_til_p[i] = rec.q_tilde2[i] + eps * sens_q_til2[i];
                    v_til_p[i] = rec.v_tilde2[i] + eps * sens_v_til2[i];
                }
                Vec3 sF, sM; double pc, pj, pg, tn, td, mn, ms;
                const NodeQuad* q2ptr = trench.memory ? nullptr : quads2[sub].data();
                eval_stage_residual(rec.q2, q_til_p, v_til_p, rec.gh, rec.lam2, pose2_p, trench, air_tmp,
                                    rq_p, rl_p, dq_tmp, ddq_tmp, sF, sM, pc, pj, pg, tn, td, mn, ms, q2ptr);
                if (sub == n_sub - 1) {
                    last_sF_pose = sF;
                    last_sM_pose = sM;
                }
                for (int i = 0; i < nd; ++i) dr[i] = -(rq_p[i] - rec.rq2[i]) * inv_eps;
                rec.fac2.solve(beam, dr, zero_rl, sens_q2, dlam);
                for (int i = 0; i < nd; ++i) sens_v2[i] = (sens_q2[i] - sens_q_til2[i]) * inv_gh;

                if (trench.memory && sub < n_sub - 1) {
                    for (int i = 0; i < nd; ++i) q_stamp[i] = rec.q2[i] + eps * sens_q2[i];
                    stamp_ski(q_stamp, pose2_p, air_tmp, trench);
                }

                sens_q.swap(sens_q2);
                sens_v.swap(sens_v2);
            }
            trench.clear_overlay();

            const auto& last = nom.substeps.back();
            double inv_gh = 1.0 / last.gh;
            for (int i = 0; i < nd; ++i) {
                qp_sole[i] = last.q2[i] + eps * sens_q[i];
                dqp_sole[i] = (qp_sole[i] - (last.q_tilde2[i] + eps * sens_q_til2[i])) * inv_gh;
                ddqp_sole[i] = (dqp_sole[i] - (last.v_tilde2[i] + eps * sens_v_til2[i])) * inv_gh;
            }
            // Exact snow force = sF_pose_p (q2 fixed, pose2_p & q_til_p perturbed) + eps * dFM_dq * sens_q (zero extra strip evals!)
            Vec3 sF_tot = last_sF_pose;
            Vec3 sM_tot = last_sM_pose;
            add_dFM_dq(sens_q, eps, sF_tot, sM_tot);
            Vec3 Fp, Mp;
            compute_sole_reaction(qp_sole, dqp_sole, ddqp_sole, pp, sF_tot, sM_tot, Fp, Mp, nullptr);
            out_dF = (Fp - nom.force) * inv_eps;
            out_dM = (Mp - nom.moment) * inv_eps;
        };

        const double eps_p = 1e-7;
        for (int col = 0; col < 6; ++col) {
            SolePose pp = p1;
            double ep = eps_p;
            if (col == 0) pp.p.x += ep;
            else if (col == 1) pp.p.y += ep;
            else if (col == 2) {
                // Step in the direction of vertical velocity (downward if sinking/settled) to stay on the active loading/unloading branch
                ep = (p1.v.z <= 0.0) ? -eps_p : eps_p;
                pp.p.z += ep;
            }
            else {
                Vec3 r{0.0, 0.0, 0.0};
                if (col == 3) r.x = ep;
                else if (col == 4) r.y = ep;
                else r.z = ep;
                pp.q = qnormalise(qmul(qexp(r), p1.q));
            }
            Vec3 dF, dM;
            compute_col_ift(pp, ep, dF, dM);
            fill_col(out.J_pose, col, dF, dM, 1.0);
        }

        const double eps_v = 1e-5;
        for (int col = 0; col < 6; ++col) {
            SolePose pp = p1;
            if (col == 0) pp.v.x += eps_v;
            else if (col == 1) pp.v.y += eps_v;
            else if (col == 2) pp.v.z += eps_v;
            else if (col == 3) pp.w.x += eps_v;
            else if (col == 4) pp.w.y += eps_v;
            else pp.w.z += eps_v;
            Vec3 dF, dM;
            compute_col_ift(pp, eps_v, dF, dM);
            fill_col(out.J_vel, col, dF, dM, 1.0);
        }

        // Ultra-fast J_acc: when has_state is true, a/dw ONLY affects last substep's Stage 2 f_body!
        const double eps_a = 1e-2;
        if (has_state) {
            const auto& last = nom.substeps.back();
            double inv_gh = 1.0 / last.gh;
            double inv_eps = 1.0 / eps_a;
            Vec3 xK, yK, zK;
            qaxes(p1.q, xK, yK, zK);
            std::vector<double> fb0, fb_p, dr(nd), sens_q2(nd), qp(nd), dqp(nd), ddqp(nd);
            assemble_body_load(last.q2, p1, xK, yK, zK, fb0);
            for (int col = 0; col < 6; ++col) {
                SolePose pp = p1;
                if (col == 0) pp.a.x += eps_a;
                else if (col == 1) pp.a.y += eps_a;
                else if (col == 2) pp.a.z += eps_a;
                else if (col == 3) pp.dw.x += eps_a;
                else if (col == 4) pp.dw.y += eps_a;
                else pp.dw.z += eps_a;
                assemble_body_load(last.q2, pp, xK, yK, zK, fb_p);
                for (int i = 0; i < nd; ++i) dr[i] = (fb_p[i] - fb0[i]) * inv_eps;
                last.fac2.solve(beam, dr, zero_rl, sens_q2, dlam);
                for (int i = 0; i < nd; ++i) {
                    qp[i] = last.q2[i] + eps_a * sens_q2[i];
                    dqp[i] = (qp[i] - last.q_tilde2[i]) * inv_gh;
                    ddqp[i] = (dqp[i] - last.v_tilde2[i]) * inv_gh;
                }
                Vec3 sF_tot = nom.snow_F, sM_tot = nom.snow_M;
                add_dFM_dq(sens_q2, eps_a, sF_tot, sM_tot);
                Vec3 Fp, Mp;
                compute_sole_reaction(qp, dqp, ddqp, pp, sF_tot, sM_tot, Fp, Mp, nullptr);
                fill_col(out.J_acc, col, (Fp - nom.force) * inv_eps, (Mp - nom.moment) * inv_eps, 1.0);
            }
        } else {
            for (int col = 0; col < 6; ++col) {
                SolePose pp = p1;
                if (col == 0) pp.a.x += eps_a;
                else if (col == 1) pp.a.y += eps_a;
                else if (col == 2) pp.a.z += eps_a;
                else if (col == 3) pp.dw.x += eps_a;
                else if (col == 4) pp.dw.y += eps_a;
                else pp.dw.z += eps_a;
                Vec3 dF, dM;
                compute_col_ift(pp, eps_a, dF, dM);
                fill_col(out.J_acc, col, dF, dM, 1.0);
            }
        }
        trench.read_overlay = nullptr;

        // Restore nominal overlay for commit()
        trench.overlay = std::move(saved_overlay);
        min_normal_force = std::min(min_normal_force, nom.min_n);
        max_side_ratio = std::max(max_side_ratio, nom.max_sr);
        return out;
    }

    void commit() {
        if (!has_pending) {
            throw std::runtime_error("commit without a trial");
        }
        has_state = true;
        comm_pose = pend_pose;
        comm_q = pend_q;
        comm_dq = pend_dq;
        comm_ddq = pend_ddq;
        comm_in_air = pend_in_air;
        trench.commit_overlay();
        has_pending = false;
    }
};


} // namespace core_b
