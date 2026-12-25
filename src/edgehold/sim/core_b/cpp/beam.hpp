#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace core_b {

struct SkiParams {
    double tail = -0.75;
    double tip = 0.80;
    double waist = 0.068;
    double sidecut = 15.0;
    double EI_mid = 820.0;
    double EI_end = 60.0;
    double EI_flat = 0.10;
    double EI_power = 3.0;
    double GJ_over_EI = 0.36;
    double camber = 0.006;
    double shovel = 0.08;
    double shovel_rise = 0.04;
    double sidewall = 0.012;
    double mass = 1.6;
    double sole = 0.30;
    double damping = 0.01;

    double length() const { return tip - tail; }
    double rho() const { return mass / length(); }

    double EI(double x) const {
        double r = 0.0;
        if (x > 0.0) {
            double denom = tip - EI_flat;
            r = (denom > 1e-12) ? ((x - EI_flat) / denom) : 0.0;
        } else {
            double denom = -tail - EI_flat;
            r = (denom > 1e-12) ? ((-x - EI_flat) / denom) : 0.0;
        }
        r = std::clamp(r, 0.0, 1.0);
        return EI_end + (EI_mid - EI_end) * std::pow(1.0 - r, EI_power);
    }

    double GJ(double x) const { return GJ_over_EI * EI(x); }

    double half_width(double x) const {
        return 0.5 * waist + (x * x) / (2.0 * sidecut);
    }

    double half_width_dx(double x) const {
        return x / sidecut;
    }

    double rest_height(double x) const {
        double front = tip - shovel;
        double L_cam = std::min(-tail, front);
        double h = (L_cam > 1e-12) ? (-camber * std::pow(x / L_cam, 2)) : 0.0;
        if (shovel > 1e-12 && x > front) {
            double u = (x - front) / shovel;
            h += shovel_rise * u * u;
        }
        return h;
    }

    double rest_height_dx(double x) const {
        double front = tip - shovel;
        double L_cam = std::min(-tail, front);
        double dh = (L_cam > 1e-12) ? (-2.0 * camber * x / (L_cam * L_cam)) : 0.0;
        if (shovel > 1e-12 && x > front) {
            dh += 2.0 * shovel_rise * (x - front) / (shovel * shovel);
        }
        return dh;
    }

    double twist_inertia(double x) const {
        double W = 2.0 * half_width(x);
        return rho() * W * W / 12.0;
    }
};

// Banded matrix with half-bandwidth bw (stores entries |i - j| <= bw).
// Supports LU factorization with partial pivoting and fast back-substitution.
struct BandedMatrix {
    int n = 0;
    int bw = 0;
    int ld = 0; // 3 * bw + 1 for pivoted LU (kl = bw, ku = bw, extra bw for fill-in)
    std::vector<double> data;
    std::vector<int> piv;
    bool factored = false;

    void init(int n_, int bw_) {
        n = n_;
        bw = bw_;
        ld = 3 * bw + 1;
        data.assign(static_cast<size_t>(n) * ld, 0.0);
        piv.assign(n, 0);
        factored = false;
    }

    void zero() {
        std::fill(data.begin(), data.end(), 0.0);
        factored = false;
    }

    // Store A(i, j) at row index (2*bw + i - j) in column j (LAPACK DGBTRF layout)
    double& at(int i, int j) {
        return data[static_cast<size_t>(j) * ld + (2 * bw + i - j)];
    }

    double get(int i, int j) const {
        if (std::abs(i - j) > bw) return 0.0;
        return data[static_cast<size_t>(j) * ld + (2 * bw + i - j)];
    }

    void add(int i, int j, double val) {
        if (std::abs(i - j) <= bw) {
            at(i, j) += val;
        }
    }

    bool factorize() {
        for (int k = 0; k < n; ++k) {
            int max_i = std::min(n - 1, k + bw);
            int p = k;
            double best = std::abs(data[static_cast<size_t>(k) * ld + 2 * bw]);
            for (int i = k + 1; i <= max_i; ++i) {
                double v = std::abs(data[static_cast<size_t>(k) * ld + (2 * bw + i - k)]);
                if (v > best) {
                    best = v;
                    p = i;
                }
            }
            piv[k] = p;
            if (best < 1e-30) {
                return false;
            }
            int max_j = std::min(n - 1, k + 2 * bw);
            if (p != k) {
                for (int j = k; j <= max_j; ++j) {
                    std::swap(data[static_cast<size_t>(j) * ld + (2 * bw + k - j)],
                              data[static_cast<size_t>(j) * ld + (2 * bw + p - j)]);
                }
            }
            double diag = data[static_cast<size_t>(k) * ld + 2 * bw];
            for (int i = k + 1; i <= max_i; ++i) {
                double& mult = data[static_cast<size_t>(k) * ld + (2 * bw + i - k)];
                mult /= diag;
                double m = mult;
                if (m == 0.0) continue;
                for (int j = k + 1; j <= max_j; ++j) {
                    data[static_cast<size_t>(j) * ld + (2 * bw + i - j)] -=
                        m * data[static_cast<size_t>(j) * ld + (2 * bw + k - j)];
                }
            }
        }
        factored = true;
        return true;
    }

    void solve_inplace(double* b) const {
        // Forward substitution with row swaps
        for (int k = 0; k < n; ++k) {
            int p = piv[k];
            if (p != k) std::swap(b[k], b[p]);
            double bk = b[k];
            int max_i = std::min(n - 1, k + bw);
            for (int i = k + 1; i <= max_i; ++i) {
                b[i] -= data[static_cast<size_t>(k) * ld + (2 * bw + i - k)] * bk;
            }
        }
        // Back substitution
        for (int k = n - 1; k >= 0; --k) {
            int max_j = std::min(n - 1, k + 2 * bw);
            double sum = b[k];
            for (int j = k + 1; j <= max_j; ++j) {
                sum -= data[static_cast<size_t>(j) * ld + (2 * bw + k - j)] * b[j];
            }
            b[k] = sum / data[static_cast<size_t>(k) * ld + 2 * bw];
        }
    }
};

// Solve 3x3 linear system A x = b
inline bool solve3x3(const double A[3][3], const double b[3], double x[3]) {
    double M[3][4];
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) M[i][j] = A[i][j];
        M[i][3] = b[i];
    }
    for (int k = 0; k < 3; ++k) {
        int p = k;
        double best = std::abs(M[k][k]);
        for (int i = k + 1; i < 3; ++i) {
            if (std::abs(M[i][k]) > best) {
                best = std::abs(M[i][k]);
                p = i;
            }
        }
        if (best < 1e-30) return false;
        if (p != k) {
            for (int j = k; j < 4; ++j) std::swap(M[k][j], M[p][j]);
        }
        for (int i = k + 1; i < 3; ++i) {
            double f = M[i][k] / M[k][k];
            for (int j = k; j < 4; ++j) M[i][j] -= f * M[k][j];
        }
    }
    for (int i = 2; i >= 0; --i) {
        double s = M[i][3];
        for (int j = i + 1; j < 3; ++j) s -= M[i][j] * x[j];
        x[i] = s / M[i][i];
    }
    return true;
}

// 4-point Gauss-Legendre on [0, 1]
constexpr double kGL4X[4] = {
    0.06943184420297371, 0.33000947820757187,
    0.66999052179242813, 0.93056815579702629
};
constexpr double kGL4W[4] = {
    0.17392742256872693, 0.32607257743127307,
    0.32607257743127307, 0.17392742256872693
};

// Hermite cubic shape functions on xi in [0, 1] for element length h:
// N = [N_w0, N_th0, N_w1, N_th1]
inline void hermite_N(double xi, double h, double N[4]) {
    double xi2 = xi * xi;
    double xi3 = xi2 * xi;
    N[0] = 1.0 - 3.0 * xi2 + 2.0 * xi3;
    N[1] = h * (xi - 2.0 * xi2 + xi3);
    N[2] = 3.0 * xi2 - 2.0 * xi3;
    N[3] = h * (-xi2 + xi3);
}

inline void hermite_dN(double xi, double h, double dN[4]) {
    double xi2 = xi * xi;
    dN[0] = (-6.0 * xi + 6.0 * xi2) / h;
    dN[1] = 1.0 - 4.0 * xi + 3.0 * xi2;
    dN[2] = (6.0 * xi - 6.0 * xi2) / h;
    dN[3] = -2.0 * xi + 3.0 * xi2;
}

inline void hermite_d2N(double xi, double h, double d2N[4]) {
    double h2 = h * h;
    d2N[0] = (-6.0 + 12.0 * xi) / h2;
    d2N[1] = (-4.0 + 6.0 * xi) / h;
    d2N[2] = (6.0 - 12.0 * xi) / h2;
    d2N[3] = (-2.0 + 6.0 * xi) / h;
}

// Interleaved FE beam model: DOFs per node i are [3*i+0: w_i, 3*i+1: theta_i, 3*i+2: tau_i].
// Total DOFs = 3*N. Stiffness and mass matrices have half-bandwidth 5.
struct SkiBeam {
    SkiParams ski;
    int N = 41;
    int ndof = 123;
    double he = 0.0;
    std::vector<double> x;
    std::vector<double> half_w;
    std::vector<double> half_w_dx;
    std::vector<double> h0;
    std::vector<double> h0_dx;
    std::vector<double> nodal_len; // trapezoidal integration weight per node

    // Sparse banded storage for K and M (half-bandwidth 5, dense row-major in band [i][j - i + 5])
    static constexpr int kBW = 5;
    std::vector<double> K_band; // ndof * (2*kBW + 1)
    std::vector<double> M_band;

    // 3 constraint rows G[c][dof] for c in {0: mean w under sole, 1: slope w under sole, 2: tau(0)}
    std::array<std::vector<double>, 3> G;

    double omega1 = 0.0; // first free-free bending mode, rad/s
    double beta = 0.0;   // Rayleigh stiffness damping factor 2*zeta/omega1

    // Boot-center interpolation index & fraction (x = 0)
    int boot_elem = 0;
    double boot_xi = 0.0;

    void init(const SkiParams& ski_, int nodes_) {
        ski = ski_;
        N = std::max(3, nodes_);
        ndof = 3 * N;
        he = ski.length() / (N - 1);

        x.resize(N);
        half_w.resize(N);
        half_w_dx.resize(N);
        h0.resize(N);
        h0_dx.resize(N);
        nodal_len.resize(N);
        for (int i = 0; i < N; ++i) {
            x[i] = ski.tail + i * he;
            half_w[i] = ski.half_width(x[i]);
            half_w_dx[i] = ski.half_width_dx(x[i]);
            h0[i] = ski.rest_height(x[i]);
            h0_dx[i] = ski.rest_height_dx(x[i]);
            nodal_len[i] = (i == 0 || i == N - 1) ? (0.5 * he) : he;
        }

        // Locate x = 0
        boot_elem = 0;
        boot_xi = 0.0;
        for (int e = 0; e < N - 1; ++e) {
            if (x[e] <= 0.0 && x[e + 1] >= 0.0) {
                boot_elem = e;
                boot_xi = (0.0 - x[e]) / he;
                break;
            }
        }

        // Assemble K and M
        const int stride = 2 * kBW + 1;
        K_band.assign(static_cast<size_t>(ndof) * stride, 0.0);
        M_band.assign(static_cast<size_t>(ndof) * stride, 0.0);

        auto add_KM = [&](std::vector<double>& B, int r, int c, double v) {
            if (std::abs(r - c) <= kBW) {
                B[static_cast<size_t>(r) * stride + (c - r + kBW)] += v;
            }
        };

        double rho = ski.rho();
        for (int e = 0; e < N - 1; ++e) {
            double xa = x[e];
            int bdof[4] = {3 * e, 3 * e + 1, 3 * (e + 1), 3 * (e + 1) + 1};
            int tdof[2] = {3 * e + 2, 3 * (e + 1) + 2};

            for (int gp = 0; gp < 4; ++gp) {
                double xi = kGL4X[gp];
                double wt = kGL4W[gp] * he;
                double xp = xa + xi * he;
                double EI_val = ski.EI(xp);
                double GJ_val = ski.GJ(xp);
                double Jt_val = ski.twist_inertia(xp);

                double N_h[4], d2N_h[4];
                hermite_N(xi, he, N_h);
                hermite_d2N(xi, he, d2N_h);

                for (int a = 0; a < 4; ++a) {
                    for (int b = 0; b < 4; ++b) {
                        add_KM(K_band, bdof[a], bdof[b], wt * EI_val * d2N_h[a] * d2N_h[b]);
                        add_KM(M_band, bdof[a], bdof[b], wt * rho * N_h[a] * N_h[b]);
                    }
                }

                double Nt[2] = {1.0 - xi, xi};
                double dNt[2] = {-1.0 / he, 1.0 / he};
                for (int a = 0; a < 2; ++a) {
                    for (int b = 0; b < 2; ++b) {
                        add_KM(K_band, tdof[a], tdof[b], wt * GJ_val * dNt[a] * dNt[b]);
                        add_KM(M_band, tdof[a], tdof[b], wt * Jt_val * Nt[a] * Nt[b]);
                    }
                }
            }
        }

        // Assemble sole constraints G (SPEC 4.4)
        for (int c = 0; c < 3; ++c) G[c].assign(ndof, 0.0);
        double a_sole = 0.5 * ski.sole;
        double Ls = ski.sole;
        if (Ls > 1e-12) {
            for (int e = 0; e < N - 1; ++e) {
                double lo = std::max(x[e], -a_sole);
                double hi = std::min(x[e + 1], a_sole);
                if (hi <= lo + 1e-15) continue;
                int bdof[4] = {3 * e, 3 * e + 1, 3 * (e + 1), 3 * (e + 1) + 1};
                double seg_len = hi - lo;
                for (int gp = 0; gp < 4; ++gp) {
                    double xp = lo + kGL4X[gp] * seg_len;
                    double wt = kGL4W[gp] * seg_len;
                    double xi = (xp - x[e]) / he;
                    double N_h[4];
                    hermite_N(xi, he, N_h);
                    for (int a = 0; a < 4; ++a) {
                        G[0][bdof[a]] += (wt / Ls) * N_h[a];
                        G[1][bdof[a]] += (12.0 * wt / (Ls * Ls * Ls)) * xp * N_h[a];
                    }
                }
            }
        } else {
            // Point constraint at x = 0
            double N_h[4], dN_h[4];
            hermite_N(boot_xi, he, N_h);
            hermite_dN(boot_xi, he, dN_h);
            int bdof[4] = {3 * boot_elem, 3 * boot_elem + 1, 3 * (boot_elem + 1), 3 * (boot_elem + 1) + 1};
            for (int a = 0; a < 4; ++a) {
                G[0][bdof[a]] = N_h[a];
                G[1][bdof[a]] = dN_h[a];
            }
        }
        // tau(0) = 0
        G[2][3 * boot_elem + 2] = 1.0 - boot_xi;
        G[2][3 * (boot_elem + 1) + 2] = boot_xi;

        // Compute first free-free bending mode omega1
        omega1 = compute_first_free_free_mode();
        beta = (omega1 > 1e-12) ? (2.0 * ski.damping / omega1) : 0.0;
    }

    // Matrix-vector multiply for K_band or M_band
    void matvec(const std::vector<double>& B, const std::vector<double>& v, std::vector<double>& out) const {
        const int stride = 2 * kBW + 1;
        out.assign(ndof, 0.0);
        for (int i = 0; i < ndof; ++i) {
            int j0 = std::max(0, i - kBW);
            int j1 = std::min(ndof - 1, i + kBW);
            double s = 0.0;
            const double* row = &B[static_cast<size_t>(i) * stride];
            for (int j = j0; j <= j1; ++j) {
                s += row[j - i + kBW] * v[j];
            }
            out[i] = s;
        }
    }

    double quadform(const std::vector<double>& B, const std::vector<double>& v) const {
        const int stride = 2 * kBW + 1;
        double total = 0.0;
        for (int i = 0; i < ndof; ++i) {
            int j0 = std::max(0, i - kBW);
            int j1 = std::min(ndof - 1, i + kBW);
            double s = 0.0;
            const double* row = &B[static_cast<size_t>(i) * stride];
            for (int j = j0; j <= j1; ++j) {
                s += row[j - i + kBW] * v[j];
            }
            total += v[i] * s;
        }
        return total;
    }

    // Evaluate w, w', tau, tau' at element e, local coordinate xi in [0, 1]
    void eval_elem(const std::vector<double>& q, int e, double xi,
                   double& w, double& dw, double& tau, double& dtau) const {
        double N_h[4], dN_h[4];
        hermite_N(xi, he, N_h);
        hermite_dN(xi, he, dN_h);
        int i0 = 3 * e;
        int i1 = 3 * (e + 1);
        double q0 = q[i0], q1 = q[i0 + 1], q2 = q[i1], q3 = q[i1 + 1];
        w = N_h[0] * q0 + N_h[1] * q1 + N_h[2] * q2 + N_h[3] * q3;
        dw = dN_h[0] * q0 + dN_h[1] * q1 + dN_h[2] * q2 + dN_h[3] * q3;
        tau = (1.0 - xi) * q[i0 + 2] + xi * q[i1 + 2];
        dtau = (q[i1 + 2] - q[i0 + 2]) / he;
    }

    // Compute first nonzero free-free bending angular frequency (rad/s) via shifted deflated inverse iteration
    double compute_first_free_free_mode() const {
        int nb = 2 * N;
        BandedMatrix Kw, Mw, Kreg;
        Kw.init(nb, 3);
        Mw.init(nb, 3);
        Kreg.init(nb, 3);

        const int stride = 2 * kBW + 1;
        auto get_band = [&](const std::vector<double>& B, int r, int c) {
            if (std::abs(r - c) > kBW) return 0.0;
            return B[static_cast<size_t>(r) * stride + (c - r + kBW)];
        };

        // Scale shift safely using a small fraction of nominal first mode
        double L = ski.length();
        double w_est = 22.37 * std::sqrt(ski.EI_end / (ski.rho() * std::pow(L, 4)));
        double sigma = std::max(1.0, 0.05 * w_est * w_est);

        for (int i = 0; i < N; ++i) {
            for (int j = std::max(0, i - 1); j <= std::min(N - 1, i + 1); ++j) {
                for (int a = 0; a < 2; ++a) {
                    for (int b = 0; b < 2; ++b) {
                        int ri = 2 * i + a, cj = 2 * j + b;
                        double kv = get_band(K_band, 3 * i + a, 3 * j + b);
                        double mv = get_band(M_band, 3 * i + a, 3 * j + b);
                        Kw.at(ri, cj) = kv;
                        Mw.at(ri, cj) = mv;
                        Kreg.at(ri, cj) = kv + sigma * mv;
                    }
                }
            }
        }
        Kreg.factorize();

        auto m_mul = [&](const std::vector<double>& v) {
            std::vector<double> r(nb, 0.0);
            for (int i = 0; i < nb; ++i) {
                int j0 = std::max(0, i - 3), j1 = std::min(nb - 1, i + 3);
                double s = 0.0;
                for (int j = j0; j <= j1; ++j) s += Mw.get(i, j) * v[j];
                r[i] = s;
            }
            return r;
        };
        auto k_mul = [&](const std::vector<double>& v) {
            std::vector<double> r(nb, 0.0);
            for (int i = 0; i < nb; ++i) {
                int j0 = std::max(0, i - 3), j1 = std::min(nb - 1, i + 3);
                double s = 0.0;
                for (int j = j0; j <= j1; ++j) s += Kw.get(i, j) * v[j];
                r[i] = s;
            }
            return r;
        };
        auto dotv = [](const std::vector<double>& a, const std::vector<double>& b) {
            double s = 0.0;
            for (size_t i = 0; i < a.size(); ++i) s += a[i] * b[i];
            return s;
        };

        // Rigid body modes u0 (translation), u1 (rotation)
        std::vector<double> u0(nb, 0.0), u1(nb, 0.0);
        double xmid = 0.5 * (ski.tail + ski.tip);
        for (int i = 0; i < N; ++i) {
            u0[2 * i] = 1.0;
            u1[2 * i] = x[i] - xmid;
            u1[2 * i + 1] = 1.0;
        }
        auto mu0 = m_mul(u0);
        double n0 = std::sqrt(dotv(u0, mu0));
        for (double& v : u0) v /= n0;
        mu0 = m_mul(u0);

        double c01 = dotv(u1, mu0);
        for (int i = 0; i < nb; ++i) u1[i] -= c01 * u0[i];
        auto mu1 = m_mul(u1);
        double n1 = std::sqrt(dotv(u1, mu1));
        for (double& v : u1) v /= n1;
        mu1 = m_mul(u1);

        // Initial guess: quadratic bending mode
        std::vector<double> v(nb, 0.0);
        for (int i = 0; i < N; ++i) {
            double dx = x[i] - xmid;
            v[2 * i] = dx * dx;
            v[2 * i + 1] = 2.0 * dx;
        }
        auto deflate_and_norm = [&](std::vector<double>& vec) {
            double c0 = dotv(vec, mu0);
            double c1 = dotv(vec, mu1);
            for (int i = 0; i < nb; ++i) vec[i] -= c0 * u0[i] + c1 * u1[i];
            auto mv = m_mul(vec);
            double nm = std::sqrt(std::max(1e-30, dotv(vec, mv)));
            for (double& val : vec) val /= nm;
        };
        deflate_and_norm(v);

        double lam = 0.0;
        for (int it = 0; it < 40; ++it) {
            std::vector<double> rhs = m_mul(v);
            Kreg.solve_inplace(rhs.data());
            v = rhs;
            deflate_and_norm(v);
            auto kv = k_mul(v);
            auto mv = m_mul(v);
            lam = dotv(v, kv) / std::max(1e-30, dotv(v, mv));
        }
        return std::sqrt(std::max(0.0, lam));
    }

    // 3-point bend static test (simply supported at ends w(0)=w(N-1)=0, central load F at midspan).
    // Returns maximum deflection (at midspan).
    double static_3pt_bend(double load_N) const {
        int nb = 2 * N;
        BandedMatrix Kw;
        Kw.init(nb, 3);
        const int stride = 2 * kBW + 1;
        auto get_band = [&](int r, int c) {
            if (std::abs(r - c) > kBW) return 0.0;
            return K_band[static_cast<size_t>(r) * stride + (c - r + kBW)];
        };
        for (int i = 0; i < N; ++i) {
            for (int j = std::max(0, i - 1); j <= std::min(N - 1, i + 1); ++j) {
                for (int a = 0; a < 2; ++a) {
                    for (int b = 0; b < 2; ++b) {
                        Kw.at(2 * i + a, 2 * j + b) = get_band(3 * i + a, 3 * j + b);
                    }
                }
            }
        }
        // Apply Dirichlet BCs w_0 = 0 (dof 0) and w_{N-1} = 0 (dof 2*(N-1))
        auto pin = [&](int d) {
            for (int j = std::max(0, d - 3); j <= std::min(nb - 1, d + 3); ++j) {
                Kw.at(d, j) = 0.0;
                Kw.at(j, d) = 0.0;
            }
            Kw.at(d, d) = 1.0;
        };
        pin(0);
        pin(2 * (N - 1));
        Kw.factorize();

        // Apply point load at midspan x_mid = 0.5*(tail + tip) using exact Hermite shape functions
        double xmid = 0.5 * (ski.tail + ski.tip);
        std::vector<double> rhs(nb, 0.0);
        for (int e = 0; e < N - 1; ++e) {
            if (x[e] <= xmid && xmid <= x[e + 1]) {
                double xi = (xmid - x[e]) / he;
                double N_h[4];
                hermite_N(xi, he, N_h);
                rhs[2 * e] += load_N * N_h[0];
                rhs[2 * e + 1] += load_N * N_h[1];
                rhs[2 * (e + 1)] += load_N * N_h[2];
                rhs[2 * (e + 1) + 1] += load_N * N_h[3];
                break;
            }
        }
        rhs[0] = 0.0;
        rhs[2 * (N - 1)] = 0.0;
        Kw.solve_inplace(rhs.data());

        // Evaluate deflection at xmid
        for (int e = 0; e < N - 1; ++e) {
            if (x[e] <= xmid && xmid <= x[e + 1]) {
                double xi = (xmid - x[e]) / he;
                double N_h[4];
                hermite_N(xi, he, N_h);
                return N_h[0] * rhs[2 * e] + N_h[1] * rhs[2 * e + 1] +
                       N_h[2] * rhs[2 * (e + 1)] + N_h[3] * rhs[2 * (e + 1) + 1];
            }
        }
        return 0.0;
    }
};

} // namespace core_b
