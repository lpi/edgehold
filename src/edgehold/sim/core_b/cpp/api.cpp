#include "beam.hpp"
#include "contact.hpp"
#include "solver.hpp"
#include "steady.hpp"
#include "trench.hpp"
#include "vec3.hpp"

#include <algorithm>
#include <cstring>

namespace {

core_b::SnowParams make_snow(double H, double S0, double S90, double rate_exp,
                             double Ku, double mu, double sidewall, int join_mode,
                             int n_tilt, const double* tilt_x_rad, const double* tilt_y_rad) {
    core_b::SnowParams s;
    s.H = H;
    s.S0 = S0;
    s.S90 = S90;
    s.rate_exp = rate_exp;
    s.Ku = Ku;
    s.mu = mu;
    s.sidewall = sidewall;
    s.join_mode = join_mode;
    s.n_tilt = std::min(n_tilt, 16);
    for (int i = 0; i < s.n_tilt; ++i) {
        s.tilt_x_rad[i] = tilt_x_rad[i];
        s.tilt_y_rad[i] = tilt_y_rad[i];
    }
    return s;
}

core_b::SkiParams make_ski(const double p[16]) {
    core_b::SkiParams s;
    s.tail = p[0];
    s.tip = p[1];
    s.waist = p[2];
    s.sidecut = p[3];
    s.EI_mid = p[4];
    s.EI_end = p[5];
    s.EI_flat = p[6];
    s.EI_power = p[7];
    s.GJ_over_EI = p[8];
    s.camber = p[9];
    s.shovel = p[10];
    s.shovel_rise = p[11];
    s.sidewall = p[12];
    s.mass = p[13];
    s.sole = p[14];
    s.damping = p[15];
    return s;
}

} // namespace

extern "C" {

void core_b_strip(double edge_rad, double load_per_m, double v_cross, double width,
                  double H, double S0, double S90, double rate_exp,
                  double Ku, double mu, double sidewall, int join_mode,
                  int n_tilt, const double* tilt_x_rad, const double* tilt_y_rad,
                  double* out_depth, double* out_side) {
    auto snow = make_snow(H, S0, S90, rate_exp, Ku, mu, sidewall, join_mode,
                          n_tilt, tilt_x_rad, tilt_y_rad);
    core_b::solve_strip(edge_rad, load_per_m, v_cross, width, snow, *out_depth, *out_side);
}

void core_b_strip_path(int n_pts, const double* edge_rad, const double* depth, const double* y_left,
                       double width,
                       double H, double S0, double S90, double rate_exp,
                       double Ku, double mu, double sidewall, int join_mode,
                       int n_tilt, const double* tilt_x_rad, const double* tilt_y_rad,
                       double* out_Fb, double* out_Fw, double* out_Mb) {
    auto snow = make_snow(H, S0, S90, rate_exp, Ku, mu, sidewall, join_mode,
                          n_tilt, tilt_x_rad, tilt_y_rad);
    core_b::StripTrench1D tr;
    for (int i = 0; i < n_pts; ++i) {
        tr.step_rest(edge_rad[i], depth[i], y_left[i], width, snow,
                     out_Fb[i], out_Fw[i], out_Mb[i]);
    }
}

void* core_b_create(const double ski_p[16],
                    double H, double S0, double S90, double rate_exp,
                    double Ku, double mu, int join_mode,
                    int n_tilt, const double* tilt_x_rad, const double* tilt_y_rad,
                    const double q_ws[4], core_b::BumpCallback bump_cb,
                    int nodes, int memory, double cell_size) {
    auto* c = new core_b::SkiCoreB();
    auto ski = make_ski(ski_p);
    auto snow = make_snow(H, S0, S90, rate_exp, Ku, mu, ski.sidewall, join_mode,
                          n_tilt, tilt_x_rad, tilt_y_rad);
    core_b::TerrainParams terrain;
    terrain.init({q_ws[0], q_ws[1], q_ws[2], q_ws[3]}, bump_cb);
    c->init(ski, snow, terrain, nodes, memory != 0, cell_size);
    return static_cast<void*>(c);
}

void core_b_destroy(void* handle) {
    delete static_cast<core_b::SkiCoreB*>(handle);
}

void core_b_trial(void* handle,
                  const double p[3], const double q[4],
                  const double v[3], const double w[3],
                  const double a[3], const double dw[3],
                  double dt, int compute_jac,
                  double out_force[3], double out_moment[3],
                  double out_J_pose[36], double out_J_vel[36], double out_J_acc[36],
                  double out_snow_force[3], double out_info[9]) {
    auto* c = static_cast<core_b::SkiCoreB*>(handle);
    core_b::SolePose pose;
    pose.p = {p[0], p[1], p[2]};
    pose.q = core_b::qnormalise({q[0], q[1], q[2], q[3]});
    pose.v = {v[0], v[1], v[2]};
    pose.w = {w[0], w[1], w[2]};
    pose.a = {a[0], a[1], a[2]};
    pose.dw = {dw[0], dw[1], dw[2]};

    core_b::TrialOutput r = c->trial(pose, dt, compute_jac != 0);

    out_force[0] = r.force.x; out_force[1] = r.force.y; out_force[2] = r.force.z;
    out_moment[0] = r.moment.x; out_moment[1] = r.moment.y; out_moment[2] = r.moment.z;
    out_snow_force[0] = r.snow_force.x; out_snow_force[1] = r.snow_force.y; out_snow_force[2] = r.snow_force.z;
    std::memcpy(out_J_pose, r.J_pose, 36 * sizeof(double));
    std::memcpy(out_J_vel, r.J_vel, 36 * sizeof(double));
    std::memcpy(out_J_acc, r.J_acc, 36 * sizeof(double));

    out_info[0] = r.info.depth;
    out_info[1] = r.info.attack;
    out_info[2] = r.info.slip;
    out_info[3] = r.info.grip_margin;
    out_info[4] = r.info.cut_J;
    out_info[5] = r.info.pack_J;
    out_info[6] = r.info.glide_J;
    out_info[7] = r.info.stored_J;
    out_info[8] = r.info.damping_J;
}

int core_b_commit(void* handle) {
    auto* c = static_cast<core_b::SkiCoreB*>(handle);
    if (!c->has_pending) return -1;
    c->commit();
    return 0;
}

void core_b_get_state(void* handle, double* out_q, double* out_dq, double* out_ddq) {
    auto* c = static_cast<core_b::SkiCoreB*>(handle);
    size_t n = static_cast<size_t>(c->beam.ndof);
    std::memcpy(out_q, c->comm_q.data(), n * sizeof(double));
    std::memcpy(out_dq, c->comm_dq.data(), n * sizeof(double));
    std::memcpy(out_ddq, c->comm_ddq.data(), n * sizeof(double));
}

void core_b_diagnostics(void* handle, double* out_min_normal, double* out_max_side_ratio,
                        double* out_compaction_work, double* out_omega1) {
    auto* c = static_cast<core_b::SkiCoreB*>(handle);
    *out_min_normal = c->min_normal_force;
    *out_max_side_ratio = c->max_side_ratio;
    *out_compaction_work = c->trench.total_compaction_work(c->snow.H, c->snow.S0);
    *out_omega1 = c->beam.omega1;
}

double core_b_compaction_slice(void* handle, double x0, double y0, double x1, double y1, int n_samples) {
    auto* c = static_cast<core_b::SkiCoreB*>(handle);
    return c->trench.cross_section_compaction_J_per_m(x0, y0, x1, y1, n_samples, c->snow.H, c->snow.S0);
}

void core_b_track_depth(void* handle, int n, const double* x, const double* y, double axis_y, double* out_z) {
    (void)axis_y;
    auto* c = static_cast<core_b::SkiCoreB*>(handle);
    for (int i = 0; i < n; ++i) out_z[i] = c->trench.eval_zmax_point(x[i], y[i]);
}

void core_b_beam_tests(const double ski_p[16], int nodes, double load_N,
                       double* out_deflection, double* out_omega1) {
    core_b::SkiBeam beam;
    beam.init(make_ski(ski_p), nodes);
    *out_deflection = beam.static_3pt_bend(load_N);
    *out_omega1 = beam.omega1;
}

void core_b_steady_carve(double edge, double load, double speed, double cop,
                         const double ski_p[16],
                         double H, double S0, double S90, double rate_exp,
                         double Ku, double mu, int join_mode,
                         int n_tilt, const double* tilt_x_rad, const double* tilt_y_rad,
                         int nodes, double strip_spacing,
                         double out_res[6],
                         double* out_x, double* out_w, double* out_tau, double* out_e, double* out_p) {
    auto ski = make_ski(ski_p);
    auto snow = make_snow(H, S0, S90, rate_exp, Ku, mu, ski.sidewall, join_mode,
                          n_tilt, tilt_x_rad, tilt_y_rad);
    auto r = core_b::solve_steady_carve(edge, load, speed, cop, ski, snow, nodes, strip_spacing);
    out_res[0] = r.radius;
    out_res[1] = r.depth;
    out_res[2] = r.twist_tip;
    out_res[3] = r.twist_tail;
    out_res[4] = r.outward_slip_ratio;
    out_res[5] = r.residual;
    size_t n = static_cast<size_t>(nodes);
    std::memcpy(out_x, r.x.data(), n * sizeof(double));
    std::memcpy(out_w, r.w.data(), n * sizeof(double));
    std::memcpy(out_tau, r.tau.data(), n * sizeof(double));
    std::memcpy(out_e, r.e.data(), n * sizeof(double));
    std::memcpy(out_p, r.p.data(), n * sizeof(double));
}

void core_b_steady_skid(double edge, double attack, double load, double speed,
                        const double ski_p[16],
                        double H, double S0, double S90, double rate_exp,
                        double Ku, double mu, int join_mode,
                        int n_tilt, const double* tilt_x_rad, const double* tilt_y_rad,
                        int nodes, double strip_spacing,
                        double out_res[5],
                        double* out_x, double* out_w, double* out_tau, double* out_e, double* out_p) {
    auto ski = make_ski(ski_p);
    auto snow = make_snow(H, S0, S90, rate_exp, Ku, mu, ski.sidewall, join_mode,
                          n_tilt, tilt_x_rad, tilt_y_rad);
    auto r = core_b::solve_steady_skid(edge, attack, load, speed, ski, snow, nodes, strip_spacing);
    out_res[0] = r.side;
    out_res[1] = r.brake;
    out_res[2] = r.yaw_moment;
    out_res[3] = r.depth;
    out_res[4] = r.residual;
    size_t n = static_cast<size_t>(nodes);
    std::memcpy(out_x, r.x.data(), n * sizeof(double));
    std::memcpy(out_w, r.w.data(), n * sizeof(double));
    std::memcpy(out_tau, r.tau.data(), n * sizeof(double));
    std::memcpy(out_e, r.e.data(), n * sizeof(double));
    std::memcpy(out_p, r.p.data(), n * sizeof(double));
}

} // extern "C"
