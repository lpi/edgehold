#pragma once

#include "beam.hpp"
#include "contact.hpp"
#include "trench.hpp"
#include "vec3.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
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
    double ds_dx = 1.0;  // SPEC 4.4, loaded edge length per metre along the ski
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
    struct PrevStripCache {
        bool valid = false;
        Vec3 r_R0{0.0, 0.0, 0.0}, r_L0{0.0, 0.0, 0.0}, n_b0{0.0, 0.0, 1.0};
        double n_rR0 = 0.0, n_rL0 = 0.0, nb_n0 = 1.0, s0 = 1.0, a0 = 0.0;
    };
    struct PrevStageState {
        bool valid = false;
        SolePose pose;
        Vec3 x_K{1.0, 0.0, 0.0}, y_K{0.0, 1.0, 0.0}, z_K{0.0, 0.0, 1.0};
        const std::vector<double>* q = nullptr;
        const PrevStripCache* strip_cache = nullptr;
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

    void precompute_prev_strips(const PrevStageState& prev, const SolePose& pose, const Vec3& x_K,
                                std::vector<PrevStripCache>& cache) const {
        size_t n_tot = pre_strips.size();
        cache.resize(n_tot);
        if (!prev.valid || !prev.q) {
            for (auto& c : cache) c.valid = false;
            return;
        }
        for (size_t idx = 0; idx < n_tot; ++idx) {
            PrevStripCache& pc = cache[idx];
            Vec3 r_axis_cur = pose.p + pre_strips[idx].xp * x_K;
            double xp0 = dot(r_axis_cur - prev.pose.p, prev.x_K);
            if (xp0 < beam.ski.tail - 1e-9 || xp0 > beam.ski.tip + 1e-9) {
                pc.valid = false;
                continue;
            }
            xp0 = std::clamp(xp0, beam.ski.tail, beam.ski.tip);
            int e0 = std::clamp(static_cast<int>(std::floor((xp0 - beam.x[0]) / beam.he)), 0, beam.N - 2);
            double xi0 = std::clamp((xp0 - beam.x[e0]) / beam.he, 0.0, 1.0);
            double w0, dw0, tau0, dtau0;
            beam.eval_elem(*prev.q, e0, xi0, w0, dw0, tau0, dtau0);
            double b0 = beam.ski.half_width(xp0);
            double h0_0 = beam.ski.rest_height(xp0);
            Vec3 r_c0 = prev.pose.p + xp0 * prev.x_K + (w0 + h0_0) * prev.z_K;
            double ct0 = std::cos(tau0), st0 = std::sin(tau0);
            Vec3 c0_0 = ct0 * prev.y_K + st0 * prev.z_K;
            pc.r_R0 = r_c0 - b0 * c0_0;
            pc.r_L0 = r_c0 + b0 * c0_0;
            pc.n_rR0 = dot(terrain.n, pc.r_R0);
            pc.n_rL0 = dot(terrain.n, pc.r_L0);
            double nc0_0 = dot(terrain.n, c0_0);
            pc.s0 = (nc0_0 >= 0.0) ? 1.0 : -1.0;
            pc.a0 = std::asin(std::clamp(std::abs(nc0_0), 0.0, 1.0));
            Vec3 rc_dx0 = prev.x_K + (dw0 + beam.ski.rest_height_dx(xp0)) * prev.z_K;
            pc.n_b0 = normalized(cross(rc_dx0, c0_0));
            pc.nb_n0 = std::max(0.0, dot(terrain.n, pc.n_b0));
            pc.valid = true;
        }
    }

    // Build exact Eulerian swept-path base and wall profiles for a strip between `prev` and current geometry
    void build_swept_strip(const PrevStageState* prev, const Vec3& r_axis_cur, const Vec3& r_e_cur,
                           const Vec3& u_base, double h_surf_cur, double e, double a, double s,
                           double n_dot_nb, double tan_eff, double W,
                           SweptStripData& out, const PrevStripCache* pc = nullptr) const {
        out.has_base = false;
        out.has_wall = false;
        Vec3 r_R0, r_L0, n_b0;
        double z_R0, z_L0, nb_n0, s0, a0;

        if (pc) {
            if (!pc->valid) return;
            r_R0 = pc->r_R0; r_L0 = pc->r_L0; n_b0 = pc->n_b0;
            z_R0 = h_surf_cur - pc->n_rR0;
            z_L0 = h_surf_cur - pc->n_rL0;
            nb_n0 = pc->nb_n0; s0 = pc->s0; a0 = pc->a0;
        } else {
            if (!prev || !prev->valid || !prev->q) return;
            double xp0 = dot(r_axis_cur - prev->pose.p, prev->x_K);
            if (xp0 < beam.ski.tail - 1e-9 || xp0 > beam.ski.tip + 1e-9) return;
            xp0 = std::clamp(xp0, beam.ski.tail, beam.ski.tip);

            int e0 = std::clamp(static_cast<int>(std::floor((xp0 - beam.x[0]) / beam.he)), 0, beam.N - 2);
            double xi0 = std::clamp((xp0 - beam.x[e0]) / beam.he, 0.0, 1.0);
            double w0, dw0, tau0, dtau0;
            beam.eval_elem(*prev->q, e0, xi0, w0, dw0, tau0, dtau0);

            double b0 = beam.ski.half_width(xp0);
            double h0_0 = beam.ski.rest_height(xp0);
            Vec3 r_c0 = prev->pose.p + xp0 * prev->x_K + (w0 + h0_0) * prev->z_K;
            double ct0 = std::cos(tau0), st0 = std::sin(tau0);
            Vec3 c0_0 = ct0 * prev->y_K + st0 * prev->z_K;

            r_R0 = r_c0 - b0 * c0_0;
            r_L0 = r_c0 + b0 * c0_0;
            z_R0 = h_surf_cur - dot(terrain.n, r_R0);
            z_L0 = h_surf_cur - dot(terrain.n, r_L0);
            double nc0_0 = dot(terrain.n, c0_0);
            s0 = (nc0_0 >= 0.0) ? 1.0 : -1.0;
            a0 = std::asin(std::clamp(std::abs(nc0_0), 0.0, 1.0));
            Vec3 rc_dx0 = prev->x_K + (dw0 + beam.ski.rest_height_dx(xp0)) * prev->z_K;
            n_b0 = normalized(cross(rc_dx0, c0_0));
            nb_n0 = std::max(0.0, dot(terrain.n, n_b0));
        }

        if (z_R0 <= 0.0 && z_L0 <= 0.0 && e <= 0.0) return;

        double yR0 = dot(r_R0 - r_e_cur, u_base);
        double yL0 = dot(r_L0 - r_e_cur, u_base);
        double ca = std::cos(a), sa = std::sin(a);

        double yR1, zR1, yL1, zL1;
        if (s > 0.0) {
            yR1 = 0.0; zR1 = e;
            yL1 = W * ca; zL1 = e - W * sa;
        } else {
            yL1 = 0.0; zL1 = e;
            yR1 = W * ca; zR1 = e - W * sa;
        }

        bool rot = (std::abs(s * a - s0 * a0) > 1e-3);

        double move = std::abs(yR1 - yR0) + std::abs(zR1 - z_R0) + std::abs(yL1 - yL0) + std::abs(zL1 - z_L0);
        if (move < 1e-10) return;

        // 1. Base swept path in current base coordinate r = y_rel / cos(a)
        if (ca > kFlatTol) {
            double inv_ca = 1.0 / ca;
            out.base_r.clear();
            stamp_swept_base_2d(out.base_r, yR0 * inv_ca, z_R0, yL0 * inv_ca, z_L0,
                                yR1 * inv_ca, zR1, yL1 * inv_ca, zL1, rot, false);
            out.has_base = (out.base_r.n_segs > 0);
        }

        // 2. Wall swept path in local outward coordinate y_rel (current edge at 0)
        if (snow.sidewall > 0.0) {
            out.wall_z.clear();
            double nb_u0 = dot(n_b0, u_base);

            double e_w0 = (s > 0.0) ? z_R0 : z_L0;
            double y_w0 = (s > 0.0) ? yR0 : yL0;
            double zt0 = e_w0 - snow.sidewall * nb_n0;
            double yt0 = y_w0 + snow.sidewall * nb_u0;

            double zt1 = e - snow.sidewall * n_dot_nb;
            double yt1 = -snow.sidewall * n_dot_nb * tan_eff;

            if (s0 == s) {
                stamp_swept_wall_2d(out.wall_z, e_w0, y_w0, zt0, yt0, e, 0.0, zt1, yt1, rot, false);
            } else {
                double t_f = (a0 + a > 1e-12) ? (a0 / (a0 + a)) : 0.5;
                double e_wm = e_w0 + t_f * (e - e_w0);
                double y_wm = y_w0 + t_f * (0.0 - y_w0);
                double ztm = e_wm - snow.sidewall * std::max(0.0, (1.0 - t_f) * nb_n0 + t_f * n_dot_nb);
                double ytm = y_wm + snow.sidewall * ((1.0 - t_f) * nb_u0 - t_f * n_dot_nb * tan_eff);
                stamp_swept_wall_2d(out.wall_z, e_wm, y_wm, ztm, ytm, e, 0.0, zt1, yt1, true, false);
            }
            out.has_wall = !out.wall_z.empty();
        }
    }

    // Evaluate snow contact at a precomputed strip along the ski
    StripEval eval_point_pre(const PrecompStrip& ps, double w, double dw, double tau, double dtau,
                             double w_dot, double tau_dot,
                             const SolePose& pose, const Vec3& x_K, const Vec3& y_K, const Vec3& z_K,
                             const WorldTrench& tr, bool was_in_air,
                             const NodeQuad* cached_quad = nullptr,
                             const PrevStageState* prev_stage = nullptr,
                             const PrevStripCache* prev_pc = nullptr) const {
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
        out.ds_dx = norm(t_raw);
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

        // Exact 3-D sidewall depth gradient n.n_b and outward wall slope tan_eff (SPEC 4.2 & 4.3 Law 2.3)
        double n_dot_nb = std::max(0.0, dot(terrain.n, n_b));
        double tan_eff = (n_dot_nb >= kFlatTol) ? (-dot(n_b, u_base) / n_dot_nb) : 0.0;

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

        // Swept path within the current substep (SPEC 4.3 Law 2.3: remembered BEFORE evaluating forces!)
        SweptStripData swept;
        const SweptStripData* sw_ptr = nullptr;
        if (tr.memory && ((prev_pc && prev_pc->valid) || (prev_stage && prev_stage->valid))) {
            build_swept_strip(prev_stage, r_axis, r_e, u_base, h_surf, e, a, s, n_dot_nb, tan_eff, W, swept, prev_pc);
            if (swept.has_base || swept.has_wall) sw_ptr = &swept;
        }

        // Lookup WorldTrench at the wetted base midpoint r_mid (guaranteed stamped on all 4 surrounding nodes!)
        double sa = std::sin(a), ca = std::cos(a);
        double w_wet_est = (a < kFlatTol || sa < 1e-12) ? W : std::min(W, e / sa);
        double lx = ex_s + 0.5 * w_wet_est * ca * ux;
        double ly = ey_s + 0.5 * w_wet_est * ca * uy;

        double Fb = 0.0, Mb = 0.0, wetted = 0.0, Fw = 0.0, Mw = 0.0;
        tr.query_contact(lx, ly, ex_s, ey_s, ux, uy, e, a, n_dot_nb, tan_eff, W, S, was_in_air, v_t, snow,
                         Fb, Mb, wetted, Fw, Mw, cached_quad, sw_ptr);
        double r_b_cop = (Fb > 1e-15) ? (Mb / Fb) : 0.0;
        out.Fb = Fb;
        out.wetted = wetted;
        out.Fw = Fw;
        out.Fw_other = 0.0;

        // Traction & glide friction (SPEC 4.2 Law 2.3)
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

        // Points of application relative to sole origin (exact M1 - M2 moment for inner & outer sidewalls!)
        Vec3 d_b = d_e + (s * r_b_cop) * c;
        out.m_sole = cross(d_b, f_b + f_T + f_g) + cross(d_e, f_w) + Mw * cross(n_b, n_w);

        // Generalized beam forces (exact virtual work on w and tau, exact M1 - M2 on sidewall!)
        out.Q_w = dot(out.f_total, z_K);
        double alpha_b = s * (r_b_cop - b);
        double alpha_w = -s * b;
        out.Q_tau = dot(f_b + f_T + f_g, alpha_b * dc0_dtau) +
                    dot(f_w, alpha_w * dc0_dtau) - Mw * dot(n_w, c0);

        // Power dissipated by snow at exact application points (for energy_balance & cut_J/pack_J/glide_J)
        Vec3 u_b = pose.v + cross(pose.w, d_b) + w_dot * z_K + (alpha_b * tau_dot) * dc0_dtau;
        Vec3 u_we = pose.v + cross(pose.w, d_e) + w_dot * z_K + (alpha_w * tau_dot) * dc0_dtau;
        double P_wall = -(dot(f_w, u_we) + Mw * dot(n_w, cross(pose.w, n_b) - tau_dot * c0));

        double P_cross = -dot(f_b + f_T, u_b) + P_wall;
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

    void prefetch_quads(const std::vector<double>& q, const SolePose& pose,
                        const Vec3& x_K, const Vec3& y_K, const Vec3& z_K,
                        const WorldTrench& tr, std::vector<NodeQuad>& quads) const {
        int n_elem = beam.N - 1;
        quads.resize(static_cast<size_t>(n_elem) * n_sp);
        if (!tr.memory) {
            for (auto& qd : quads) qd.valid = false;
            return;
        }
        for (int e = 0; e < n_elem; ++e) {
            for (int k = 0; k < n_sp; ++k) {
                size_t idx = static_cast<size_t>(e) * n_sp + k;
                const PrecompStrip& ps = pre_strips[idx];
                double w, dw, tau, dtau;
                beam.eval_elem(q, e, ps.xi, w, dw, tau, dtau);
                Vec3 r_c = pose.p + ps.xp * x_K + (w + ps.h0) * z_K;
                Vec3 c0 = std::cos(tau) * y_K + std::sin(tau) * z_K;
                double nc0 = dot(terrain.n, c0);
                double s = (nc0 >= 0.0) ? 1.0 : -1.0;
                Vec3 r_e = r_c - (s * ps.b) * c0;
                double ex_s = dot(r_e, terrain.x_s);
                double ey_s = dot(r_e, terrain.y_s);
                double depth = terrain.surface_height(ex_s, ey_s) - dot(terrain.n, r_e);
                if (depth <= 0.0) {
                    quads[idx].valid = false;
                    continue;
                }
                double a0 = std::asin(std::clamp(std::abs(nc0), 0.0, 1.0));
                double sa0 = std::sin(a0), ca0 = std::cos(a0);
                double W = 2.0 * ps.b;
                double w_wet = (a0 < kFlatTol || sa0 < 1e-12) ? W : std::min(W, depth / sa0);
                Vec3 nw = s * c0;
                Vec3 c_par = nw - dot(nw, terrain.n) * terrain.n;
                double c_par_n = norm(c_par);
                Vec3 ub = (c_par_n > 1e-10) ? (c_par / c_par_n) : (s * terrain.y_s);
                double lx = ex_s + 0.5 * w_wet * ca0 * dot(ub, terrain.x_s);
                double ly = ey_s + 0.5 * w_wet * ca0 * dot(ub, terrain.y_s);
                quads[idx] = tr.fetch_quad(lx, ly);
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
                           const NodeQuad* elem_quads = nullptr,
                           const PrevStageState* prev_stage = nullptr) const {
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
        const PrevStripCache* pc_base = (prev_stage && prev_stage->strip_cache)
                                            ? &prev_stage->strip_cache[static_cast<size_t>(e) * n_sp]
                                            : nullptr;

        for (int k = 0; k < n_sp; ++k) {
            const PrecompStrip& ps = pbase[k];
            double xi = ps.xi;
            double w, dw, tau, dtau;
            double w_dot, dw_dot, tau_dot, dtau_dot;
            beam.eval_elem(q, e, xi, w, dw, tau, dtau);
            beam.eval_elem(dq, e, xi, w_dot, dw_dot, tau_dot, dtau_dot);

            StripEval se = eval_point_pre(ps, w, dw, tau, dtau, w_dot, tau_dot,
                                          pose, x_K, y_K, z_K, tr, was_in_air,
                                          elem_quads ? &elem_quads[k] : nullptr,
                                          prev_stage, pc_base ? &pc_base[k] : nullptr);
            if (se.e <= 0.0) continue;
            const double Lq = ps.Lq * se.ds_dx;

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

    // Stamp the ski's current pose & swept path onto all world nodes covering the wetted snow footprint [r_e, r_top].
    // Projects each node (px, py) to its exact longitudinal station xi in [0, 1] along element e so a deeper strip
    // NEVER pre-stamps ahead of itself! Caches the last quantized xi to avoid redundant geometry/swept recomputation.
    void stamp_ski(const std::vector<double>& q, const SolePose& pose,
                   std::vector<uint8_t>& in_air_flags, WorldTrench& tr,
                   const PrevStageState* prev_stage = nullptr) const {
        if (!tr.memory) return;
        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);
        double hc = tr.cell_size;
        double pad = 1.01 * hc;

        double vx = dot(pose.v, x_K);
        int e_start = (vx >= 0.0) ? (beam.N - 2) : 0;
        int e_end = (vx >= 0.0) ? -1 : (beam.N - 1);
        int e_step = (vx >= 0.0) ? -1 : 1;

        for (int e = e_start; e != e_end; e += e_step) {
            bool was_air = (in_air_flags[e] != 0);
            bool any_contact = false;

            // Compute element endpoint contact footprint [r_e, r_top] in snow plane
            double min_x = 1e30, max_x = -1e30, min_y = 1e30, max_y = -1e30;
            bool end_contact = false;
            for (int end = 0; end < 2; ++end) {
                int idx = e + end;
                double xp = beam.x[idx];
                double b = beam.half_w[idx];
                double W = 2.0 * b;
                double wv = q[3 * idx], tauv = q[3 * idx + 2];
                Vec3 r_c = pose.p + xp * x_K + (wv + beam.h0[idx]) * z_K;
                Vec3 c0 = std::cos(tauv) * y_K + std::sin(tauv) * z_K;
                double nc0 = dot(terrain.n, c0);
                double s = (nc0 >= 0.0) ? 1.0 : -1.0;
                Vec3 r_e = r_c - (s * b) * c0;
                double ex = dot(r_e, terrain.x_s), ey = dot(r_e, terrain.y_s);
                double dep = terrain.surface_height(ex, ey) - dot(terrain.n, r_e);
                if (dep > -2e-3) end_contact = true;
                double a0 = std::asin(std::clamp(std::abs(nc0), 0.0, 1.0));
                double sa0 = std::sin(a0);
                double w_wet = (dep <= 0.0) ? 0.0 : ((a0 < kFlatTol || sa0 < 1e-12) ? W : std::min(W, dep / sa0));
                Vec3 r_top = r_e + (s * w_wet) * c0;
                double tx = dot(r_top, terrain.x_s), ty = dot(r_top, terrain.y_s);
                min_x = std::min({min_x, ex, tx});
                max_x = std::max({max_x, ex, tx});
                min_y = std::min({min_y, ey, ty});
                max_y = std::max({max_y, ey, ty});
            }
            if (!end_contact) {
                in_air_flags[e] = 1;
                continue;
            }

            Vec3 r0 = pose.p + beam.x[e] * x_K;
            Vec3 r1 = pose.p + beam.x[e + 1] * x_K;
            double ax0 = dot(r0, terrain.x_s), ay0 = dot(r0, terrain.y_s);
            double ax1 = dot(r1, terrain.x_s), ay1 = dot(r1, terrain.y_s);
            double adx = ax1 - ax0, ady = ay1 - ay0;
            double len2 = adx * adx + ady * ady;
            double inv_len2 = (len2 > 1e-20) ? (1.0 / len2) : 0.0;

            int32_t ix0 = static_cast<int32_t>(std::floor((min_x - pad) / hc));
            int32_t ix1 = static_cast<int32_t>(std::ceil((max_x + pad) / hc));
            int32_t iy0 = static_cast<int32_t>(std::floor((min_y - pad) / hc));
            int32_t iy1 = static_cast<int32_t>(std::ceil((max_y + pad) / hc));

            // Small per-element cache for quantized longitudinal station xi (avoids recomputing geometry/swept across lateral iy!)
            double last_xi = -1.0;
            double c_ex = 0, c_ey = 0, c_tx = 0, c_ty = 0, c_ux = 0, c_uy = 0;
            double c_depth = 0, c_a = 0, c_nb = 0, c_tan = 0, c_W = 0;
            SweptStripData c_swept;
            const SweptStripData* c_sw_ptr = nullptr;

            for (int32_t ix = ix0; ix <= ix1; ++ix) {
                double px = ix * hc;
                for (int32_t iy = iy0; iy <= iy1; ++iy) {
                    double py = iy * hc;
                    double t = (inv_len2 > 0.0) ? (((px - ax0) * adx + (py - ay0) * ady) * inv_len2) : 0.5;
                    if (t < -1e-9 || t > 1.0 + 1e-9) continue;
                    double xi = std::clamp(t, 0.0, 1.0);

                    if (last_xi < 0.0 || std::abs(xi - last_xi) > 1e-4) {
                        last_xi = xi;
                        double xp = beam.x[e] + xi * beam.he;
                        double b = beam.ski.half_width(xp);
                        c_W = 2.0 * b;
                        double w, dw, tau, dtau;
                        beam.eval_elem(q, e, xi, w, dw, tau, dtau);
                        double b_dx = beam.ski.half_width_dx(xp);
                        double h0 = beam.ski.rest_height(xp);
                        double h0_dx = beam.ski.rest_height_dx(xp);

                        Vec3 r_axis = pose.p + xp * x_K;
                        Vec3 r_c = r_axis + (w + h0) * z_K;
                        double ct = std::cos(tau), st = std::sin(tau);
                        Vec3 c0 = ct * y_K + st * z_K;
                        Vec3 dc0 = -st * y_K + ct * z_K;
                        double nc0 = dot(terrain.n, c0);
                        double s = (nc0 >= 0.0) ? 1.0 : -1.0;
                        Vec3 r_e = r_c - (s * b) * c0;
                        c_ex = dot(r_e, terrain.x_s);
                        c_ey = dot(r_e, terrain.y_s);
                        double h_surf = terrain.surface_height(c_ex, c_ey);
                        c_depth = h_surf - dot(terrain.n, r_e);
                        if (c_depth <= 0.0) continue;

                        double a0 = std::asin(std::clamp(std::abs(nc0), 0.0, 1.0));
                        double sa0 = std::sin(a0);
                        double w0 = (a0 < kFlatTol || sa0 < 1e-12) ? c_W : std::min(c_W, c_depth / sa0);
                        double kappa = std::min(1.0, 4.0 * (1.0 - w0 / c_W));

                        Vec3 rc_dx = x_K + (dw + h0_dx) * z_K;
                        Vec3 tv = normalized(rc_dx - (s * kappa) * (b_dx * c0 + b * dtau * dc0));
                        Vec3 c = normalized(c0 - dot(c0, tv) * tv);
                        double nc = dot(terrain.n, c);
                        s = (nc >= 0.0) ? 1.0 : -1.0;
                        c_a = std::asin(std::clamp(std::abs(nc), 0.0, 1.0));
                        double ca = std::cos(c_a), sa = std::sin(c_a);
                        double w_wet = (c_a < kFlatTol || sa < 1e-12) ? c_W : std::min(c_W, c_depth / sa);

                        Vec3 n_b = cross(tv, c);
                        Vec3 n_w = s * c;
                        Vec3 c_par = n_w - dot(n_w, terrain.n) * terrain.n;
                        double c_par_n = norm(c_par);
                        Vec3 nt = cross(terrain.n, tv);
                        Vec3 m = (norm(nt) > 1e-12) ? ((-s / norm(nt)) * nt) : (-s * terrain.y_s);
                        Vec3 u_base = (c_par_n > 1e-10) ? (c_par / c_par_n) : (-m);
                        c_ux = dot(u_base, terrain.x_s);
                        c_uy = dot(u_base, terrain.y_s);
                        c_tx = c_ex + w_wet * ca * c_ux;
                        c_ty = c_ey + w_wet * ca * c_uy;
                        c_nb = std::max(0.0, dot(terrain.n, n_b));
                        c_tan = (c_nb >= kFlatTol) ? (-dot(n_b, u_base) / c_nb) : 0.0;

                        c_sw_ptr = nullptr;
                        if (prev_stage && prev_stage->valid) {
                            build_swept_strip(prev_stage, r_axis, r_e, u_base, h_surf, c_depth, c_a, s, c_nb, c_tan, c_W, c_swept);
                            if (c_swept.has_base || c_swept.has_wall) c_sw_ptr = &c_swept;
                        }
                    }
                    if (c_depth <= 0.0) continue;

                    double seg_dx = c_tx - c_ex, seg_dy = c_ty - c_ey;
                    double seg_l2 = seg_dx * seg_dx + seg_dy * seg_dy;
                    double u_proj = (seg_l2 > 1e-20) ? std::clamp(((px - c_ex) * seg_dx + (py - c_ey) * seg_dy) / seg_l2, 0.0, 1.0) : 0.0;
                    double cx_s = c_ex + u_proj * seg_dx;
                    double cy_s = c_ey + u_proj * seg_dy;
                    if (std::abs(px - cx_s) > pad || std::abs(py - cy_s) > pad) continue;

                    any_contact = true;
                    tr.stamp_node(ix, iy, c_ex, c_ey, c_ux, c_uy, c_depth, c_a, c_nb, c_tan,
                                  c_W, snow.sidewall, was_air, c_sw_ptr);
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
                             const NodeQuad* cached_quads = nullptr,
                             const PrevStageState* prev_stage = nullptr) const {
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
                              cached_quads ? &cached_quads[static_cast<size_t>(e) * n_sp] : nullptr,
                              prev_stage);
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
                                 std::vector<double>* dFM_dq_out = nullptr,
                                 const PrevStageState* prev_stage = nullptr) const {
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
                              ef0, sF0, sM0, dc, dp, dg, tn, td, lmn, lms, eq, prev_stage);

            int base = 3 * e;
            // Full edge normal velocity including (pose.w x d_e) and twist rate (fixes rolling-state sign bug!)
            auto edge_vn = [&](int idx) {
                double xp = beam.x[idx];
                double b = beam.half_w[idx];
                double wv = q_tmp[3 * idx], tauv = q_tmp[3 * idx + 2];
                double wd = dq_tmp[3 * idx], td_v = dq_tmp[3 * idx + 2];
                double ct = std::cos(tauv), st = std::sin(tauv);
                Vec3 c0 = ct * y_K + st * z_K;
                Vec3 dc0 = -st * y_K + ct * z_K;
                double s_loc = (dot(terrain.n, c0) >= 0.0) ? 1.0 : -1.0;
                Vec3 d_e = xp * x_K + (wv + beam.h0[idx]) * z_K - (s_loc * b) * c0;
                Vec3 u_e = pose.v + cross(pose.w, d_e) + wd * z_K - (s_loc * b * td_v) * dc0;
                return dot(u_e, terrain.n);
            };
            double vn0 = edge_vn(e);
            double vn1 = edge_vn(e + 1);
            double ew0 = (vn0 <= 0.0) ? -1e-9 : 1e-9;
            double ew1 = (vn1 <= 0.0) ? -1e-9 : 1e-9;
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
                                  ef1, sF1, sM1, dc, dp, dg, tn, td, lmn, lms, eq, prev_stage);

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
                            bool need_dFM = false,
                            const PrevStageState* prev_stage = nullptr) const {
        StageResult sr;
        sr.q = q_init;
        double lam[3] = {0.0, 0.0, 0.0};

        // Pre-fetch 4 bilinear trench node pointers AND previous-stage strip cache ONCE per stage!
        Vec3 x_K, y_K, z_K;
        qaxes(pose.q, x_K, y_K, z_K);
        std::vector<NodeQuad> quads;
        prefetch_quads(sr.q, pose, x_K, y_K, z_K, tr, quads);
        const NodeQuad* qptr = quads.data();

        std::vector<PrevStripCache> prev_cache;
        PrevStageState prev_local;
        const PrevStageState* prev_use = prev_stage;
        if (tr.memory && prev_stage && prev_stage->valid) {
            precompute_prev_strips(*prev_stage, pose, x_K, prev_cache);
            prev_local = *prev_stage;
            prev_local.strip_cache = prev_cache.data();
            prev_use = &prev_local;
        }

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
                            sr.min_n, sr.max_sr, qptr, prev_use);
        double cur_norm = res_norm(rq, rlam);

        static const bool prof = (std::getenv("CORE_B_PROF") != nullptr);
        int n_it = 0, n_jac = 0, n_res = 1, n_ls = 0;
        double lm_damp = 0.0;
        for (int it = 0; it < 40; ++it) {
            if (cur_norm < 1e-8) break;
            ++n_it;
            if (!fac_fresh) {
                ++n_jac;
                assemble_stage_jacobian(sr.q, q_tilde, gh, pose, tr, in_air, A, qptr,
                                        need_dFM ? &dFM_cur : nullptr, prev_use);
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
                                    rq_t, rlam_t, dq_t, ddq_t, sF, sM, pc, pp, pg, tn, td, mn, ms, qptr, prev_use);
                ++n_res; ++n_ls;
                double nrm = res_norm(rq_t, rlam_t);
                if (nrm < best_norm || (ls == 0 && nrm < 1e-8)) {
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
                lm_damp = (lm_damp == 0.0) ? 1e-4 : std::min(1e4, lm_damp * 10.0);
                fac_fresh = false;
                if (lm_damp >= 1e4) break;
                continue;
            }
            double step_sz = 0.0;
            for (size_t i = 0; i < sr.q.size(); ++i) step_sz = std::max(step_sz, std::abs(best_q[i] - sr.q[i]));
            sr.q = std::move(best_q);
            for (int c = 0; c < 3; ++c) lam[c] = best_lam[c];
            bool fast_drop = (lm_damp == 0.0 && best_norm < 0.15 * cur_norm);
            cur_norm = best_norm;
            if (alpha >= 0.5) lm_damp *= 0.1;
            if (lm_damp < 1e-7) lm_damp = 0.0;
            if (!fast_drop) fac_fresh = false;
            if (cur_norm < 1e-8 || (step_sz < 1e-13 && cur_norm < 1e-5)) break;
        }
        if (prof) {
            std::fprintf(stderr, "  [stage] it=%2d jac=%2d res=%3d ls=%3d norm=%.2e\n", n_it, n_jac, n_res, n_ls, cur_norm);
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
                                        need_dFM ? &dFM_cur : nullptr, prev_use);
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

        std::vector<double> q_tilde2, v_tilde2;
        std::vector<double> q2, dq2, rq2;
        double lam2[3] = {};
        FactoredBordered fac2;
        std::vector<uint8_t> air_pre2;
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

        // Keep per-substep travel <= 12.5 mm (exact analytical swept path inside every substep!)
        double travel = norm(p1.p - p0.p);
        int n_sub = 1;
        if (tr.memory && travel > 0.0125) {
            n_sub = std::min(16, static_cast<int>(std::ceil(travel / 0.0125)));
        }

        std::vector<double> q_cur = q_start;
        std::vector<double> dq_cur = dq_start;
        std::vector<uint8_t> air_cur = comm_in_air;
        SolePose pose_cur = p0;

        double total_cut_J = 0.0, total_pack_J = 0.0, total_glide_J = 0.0, total_damp_J = 0.0;
        double step_min_n = 0.0, step_max_sr = 0.0;

        StageResult s2_last;
        double h_sub = dt / n_sub;
        double gh = kGamma * h_sub;
        if (keep_factors) res.substeps.reserve(n_sub);

        double t_solve = 0.0, t_stamp = 0.0;
        static const bool prof_step = (std::getenv("CORE_B_PROF") != nullptr);
        using clk = std::chrono::steady_clock;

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
            }

            // Interpolate poses at Stage 1 and Stage 2
            SolePose pose1, pose2;
            interp_pose(p0.p, p0.q, p0.v, p0.w, p0.a, p0.dw, p1.p, p1.q, p1.v, p1.w, dt, s_1,
                        pose1.p, pose1.q, pose1.v, pose1.w, pose1.a, pose1.dw);
            if (sub == n_sub - 1) {
                pose2 = p1; // Exact proposed end-of-step pose, vel, AND acc!
            } else {
                interp_pose(p0.p, p0.q, p0.v, p0.w, p0.a, p0.dw, p1.p, p1.q, p1.v, p1.w, dt, s_b,
                            pose2.p, pose2.q, pose2.v, pose2.w, pose2.a, pose2.dw);
            }

            // Previous state for Stage 1 swept path (skip on very first extrapolated t=0 substep)
            PrevStageState prev1;
            prev1.valid = (has_state || sub > 0);
            prev1.pose = pose_cur;
            qaxes(prev1.pose.q, prev1.x_K, prev1.y_K, prev1.z_K);
            prev1.q = &q_cur;

            // Stage 1: q_tilde = q_cur, v_tilde = dq_cur
            auto ts0 = clk::now();
            StageResult s1 = solve_stage(q_cur, q_cur, dq_cur, gh, pose1, tr, air_cur,
                                         keep_factors, false, &prev1);
            auto ts1 = clk::now();
            // Stamp true solved state + swept path at s_1
            if (tr.memory) {
                stamp_ski(s1.q, pose1, air_cur, tr, &prev1);
            }
            auto ts2 = clk::now();
            t_solve += std::chrono::duration<double, std::milli>(ts1 - ts0).count();
            t_stamp += std::chrono::duration<double, std::milli>(ts2 - ts1).count();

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
            }

            PrevStageState prev2;
            prev2.valid = true;
            prev2.pose = pose1;
            qaxes(prev2.pose.q, prev2.x_K, prev2.y_K, prev2.z_K);
            prev2.q = &s1.q;

            bool is_last_sub = (sub == n_sub - 1);
            auto ts3 = clk::now();
            StageResult s2 = solve_stage(s1.q, q_tilde2, v_tilde2, gh, pose2, tr, air_cur,
                                         keep_factors, keep_factors && is_last_sub, &prev2);
            auto ts4 = clk::now();

            if (keep_factors) {
                rec.q2 = s2.q;
                rec.dq2 = s2.dq;
                rec.rq2 = std::move(s2.rq);
                for (int c = 0; c < 3; ++c) rec.lam2[c] = s2.lam[c];
                rec.fac2 = std::move(s2.fac);
                res.substeps.push_back(std::move(rec));
            }

            // Stamp true solved state + swept path at s_b
            if (tr.memory && (record_overlay || !is_last_sub)) {
                stamp_ski(s2.q, pose2, air_cur, tr, &prev2);
            }
            auto ts5 = clk::now();
            t_solve += std::chrono::duration<double, std::milli>(ts4 - ts3).count();
            t_stamp += std::chrono::duration<double, std::milli>(ts5 - ts4).count();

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
            pose_cur = pose2;
            if (sub == n_sub - 1) {
                s2_last = std::move(s2);
            }
        }
        if (prof_step) {
            std::fprintf(stderr, " [step] n_sub=%d solve=%.1fms stamp=%.1fms ov=%zu comm=%zu\n",
                         n_sub, t_solve, t_stamp, tr.overlay.size(), tr.committed.size());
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

        // Fast multi-substep Implicit Function Theorem sensitivity
        int nd = beam.ndof;
        int n_sub = static_cast<int>(nom.substeps.size());
        std::vector<double> rq_p, dq_tmp, ddq_tmp, q_til_p(nd), v_til_p(nd);
        double rl_p[3], zero_rl[3] = {0.0, 0.0, 0.0}, dlam[3];

        // Pre-fetch NodeQuad pointers for sub == 0 Stage 1 (committed trench only, overlay empty!)
        std::vector<NodeQuad> quads1_0;
        std::vector<double> s0_f0;
        PrevStageState prev0_nom;
        if (has_state && n_sub > 0) {
            const auto& rec0 = nom.substeps[0];
            SolePose pose1;
            interp_pose(p0.p, p0.q, p0.v, p0.w, p0.a, p0.dw, p1.p, p1.q, p1.v, p1.w, dt, rec0.s_1,
                        pose1.p, pose1.q, pose1.v, pose1.w, pose1.a, pose1.dw);
            Vec3 x1, y1, z1;
            qaxes(pose1.q, x1, y1, z1);
            trench.read_overlay = nullptr;
            prefetch_quads(rec0.q1, pose1, x1, y1, z1, trench, quads1_0);
            prev0_nom.valid = true;
            prev0_nom.pose = p0;
            qaxes(p0.q, prev0_nom.x_K, prev0_nom.y_K, prev0_nom.z_K);
            prev0_nom.q = &q_start;

            assemble_body_load(rec0.q1, pose1, x1, y1, z1, s0_f0);
            Vec3 sF{0.0, 0.0, 0.0}, sM{0.0, 0.0, 0.0};
            double pc = 0, pj = 0, pg = 0, tn = 0, td = 0, mn = 0, ms = 0;
            const NodeQuad* qp0 = quads1_0.data();
            for (int e = 0; e < beam.N - 1; ++e) {
                double ef[6];
                eval_element_snow(e, rec0.q1, rec0.dq1, pose1, x1, y1, z1, trench, rec0.air_pre1[e] != 0,
                                  ef, sF, sM, pc, pj, pg, tn, td, mn, ms, &qp0[static_cast<size_t>(e) * n_sp], &prev0_nom);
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
        std::vector<double> qp_sole(nd), dqp_sole(nd), ddqp_sole(nd), f_p_tmp(nd), q_stamp(nd), q_prev_p(nd);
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

            trench.clear_overlay();
            trench.read_overlay = nullptr;
            air_tmp = comm_in_air;
            SolePose pose_prev_p = p0_p;
            q_prev_p = q_start;

            for (int sub = 0; sub < n_sub; ++sub) {
                const auto& rec = nom.substeps[sub];
                double inv_gh = 1.0 / rec.gh;

                SolePose pose1_p;
                interp_pose(p0_p.p, p0_p.q, p0_p.v, p0_p.w, p0_p.a, p0_p.dw, pp.p, pp.q, pp.v, pp.w, dt, rec.s_1,
                            pose1_p.p, pose1_p.q, pose1_p.v, pose1_p.w, pose1_p.a, pose1_p.dw);

                PrevStageState prev1_p;
                prev1_p.valid = true;
                prev1_p.pose = pose_prev_p;
                qaxes(pose_prev_p.q, prev1_p.x_K, prev1_p.y_K, prev1_p.z_K);
                prev1_p.q = &q_prev_p;

                if (sub == 0 && has_state) {
                    Vec3 x1, y1, z1;
                    qaxes(pose1_p.q, x1, y1, z1);
                    assemble_body_load(rec.q1, pose1_p, x1, y1, z1, f_p_tmp);
                    Vec3 sF{0.0, 0.0, 0.0}, sM{0.0, 0.0, 0.0};
                    double pc = 0, pj = 0, pg = 0, tn = 0, td = 0, mn = 0, ms = 0;
                    const NodeQuad* qp1 = quads1_0.data();
                    for (int e = 0; e < beam.N - 1; ++e) {
                        double ef[6];
                        eval_element_snow(e, rec.q1, rec.dq1, pose1_p, x1, y1, z1, trench, rec.air_pre1[e] != 0,
                                          ef, sF, sM, pc, pj, pg, tn, td, mn, ms, &qp1[static_cast<size_t>(e) * n_sp], &prev1_p);
                        int base = 3 * e;
                        for (int k = 0; k < 6; ++k) f_p_tmp[base + k] += ef[k];
                    }
                    for (int i = 0; i < nd; ++i) dr[i] = (f_p_tmp[i] - s0_f0[i]) * inv_eps;
                } else {
                    for (int i = 0; i < nd; ++i) {
                        q_til_p[i] = rec.q_in[i] + eps * sens_q[i];
                        v_til_p[i] = rec.dq_in[i] + eps * sens_v[i];
                    }
                    Vec3 sF, sM; double pc, pj, pg, tn, td, mn, ms;
                    eval_stage_residual(rec.q1, q_til_p, v_til_p, rec.gh, rec.lam1, pose1_p, trench, air_tmp,
                                        rq_p, rl_p, dq_tmp, ddq_tmp, sF, sM, pc, pj, pg, tn, td, mn, ms, nullptr, &prev1_p);
                    for (int i = 0; i < nd; ++i) dr[i] = -(rq_p[i] - rec.rq1[i]) * inv_eps;
                }
                rec.fac1.solve(beam, dr, zero_rl, sens_q1, dlam);
                for (int i = 0; i < nd; ++i) sens_v1[i] = (sens_q1[i] - sens_q[i]) * inv_gh;

                for (int i = 0; i < nd; ++i) q_stamp[i] = rec.q1[i] + eps * sens_q1[i];
                if (trench.memory) {
                    stamp_ski(q_stamp, pose1_p, air_tmp, trench, &prev1_p);
                }

                double c1 = (1.0 - kGamma) * rec.h_sub;
                double c2 = (1.0 - kGamma) / kGamma;
                for (int i = 0; i < nd; ++i) {
                    sens_q_til2[i] = sens_q[i] + c1 * sens_v1[i];
                    sens_v_til2[i] = sens_v[i] + c2 * (sens_v1[i] - sens_v[i]);
                }

                SolePose pose2_p;
                if (sub == n_sub - 1) pose2_p = pp;
                else interp_pose(p0_p.p, p0_p.q, p0_p.v, p0_p.w, p0_p.a, p0_p.dw, pp.p, pp.q, pp.v, pp.w, dt, rec.s_b,
                                 pose2_p.p, pose2_p.q, pose2_p.v, pose2_p.w, pose2_p.a, pose2_p.dw);

                PrevStageState prev2_p;
                prev2_p.valid = true;
                prev2_p.pose = pose1_p;
                qaxes(pose1_p.q, prev2_p.x_K, prev2_p.y_K, prev2_p.z_K);
                prev2_p.q = &q_stamp;

                for (int i = 0; i < nd; ++i) {
                    q_til_p[i] = rec.q_tilde2[i] + eps * sens_q_til2[i];
                    v_til_p[i] = rec.v_tilde2[i] + eps * sens_v_til2[i];
                }
                Vec3 sF, sM; double pc, pj, pg, tn, td, mn, ms;
                eval_stage_residual(rec.q2, q_til_p, v_til_p, rec.gh, rec.lam2, pose2_p, trench, air_tmp,
                                    rq_p, rl_p, dq_tmp, ddq_tmp, sF, sM, pc, pj, pg, tn, td, mn, ms, nullptr, &prev2_p);
                if (sub == n_sub - 1) {
                    last_sF_pose = sF;
                    last_sM_pose = sM;
                }
                for (int i = 0; i < nd; ++i) dr[i] = -(rq_p[i] - rec.rq2[i]) * inv_eps;
                rec.fac2.solve(beam, dr, zero_rl, sens_q2, dlam);
                for (int i = 0; i < nd; ++i) sens_v2[i] = (sens_q2[i] - sens_q_til2[i]) * inv_gh;

                if (sub < n_sub - 1) {
                    for (int i = 0; i < nd; ++i) q_prev_p[i] = rec.q2[i] + eps * sens_q2[i];
                    if (trench.memory) {
                        stamp_ski(q_prev_p, pose2_p, air_tmp, trench, &prev2_p);
                    }
                    pose_prev_p = pose2_p;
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
        trench.commit_overlay(dot(comm_pose.p, terrain.x_s), dot(comm_pose.p, terrain.y_s), true, 4.5);
        has_pending = false;
    }
};


} // namespace core_b
