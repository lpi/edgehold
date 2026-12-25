#pragma once

#include <array>
#include <cmath>

namespace core_b {

constexpr double kGravity = 9.81;

struct Vec3 {
    double x = 0.0, y = 0.0, z = 0.0;

    Vec3() = default;
    Vec3(double x_, double y_, double z_) : x(x_), y(y_), z(z_) {}

    Vec3 operator+(const Vec3& o) const { return {x + o.x, y + o.y, z + o.z}; }
    Vec3 operator-(const Vec3& o) const { return {x - o.x, y - o.y, z - o.z}; }
    Vec3 operator-() const { return {-x, -y, -z}; }
    Vec3 operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec3 operator/(double s) const { return {x / s, y / s, z / s}; }
    Vec3& operator+=(const Vec3& o) { x += o.x; y += o.y; z += o.z; return *this; }
    Vec3& operator-=(const Vec3& o) { x -= o.x; y -= o.y; z -= o.z; return *this; }
    Vec3& operator*=(double s) { x *= s; y *= s; z *= s; return *this; }
};

inline Vec3 operator*(double s, const Vec3& v) { return {s * v.x, s * v.y, s * v.z}; }
inline double dot(const Vec3& a, const Vec3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(const Vec3& a, const Vec3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline double norm2(const Vec3& v) { return dot(v, v); }
inline double norm(const Vec3& v) { return std::sqrt(norm2(v)); }
inline Vec3 normalized(const Vec3& v) {
    double n = norm(v);
    return (n > 1e-15) ? (v / n) : Vec3{0.0, 0.0, 0.0};
}

// Quaternion [w, x, y, z], matching edgehold/frames.py
struct Quat {
    double w = 1.0, x = 0.0, y = 0.0, z = 0.0;

    Quat() = default;
    Quat(double w_, double x_, double y_, double z_) : w(w_), x(x_), y(y_), z(z_) {}
};

inline Quat qnormalise(const Quat& q) {
    double n = std::sqrt(q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z);
    if (n < 1e-15) return {1.0, 0.0, 0.0, 0.0};
    return {q.w / n, q.x / n, q.y / n, q.z / n};
}

inline Quat qconj(const Quat& q) { return {q.w, -q.x, -q.y, -q.z}; }

inline Quat qmul(const Quat& a, const Quat& b) {
    return {
        a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z,
        a.w * b.x + b.w * a.x + a.y * b.z - a.z * b.y,
        a.w * b.y + b.w * a.y + a.z * b.x - a.x * b.z,
        a.w * b.z + b.w * a.z + a.x * b.y - a.y * b.x
    };
}

inline Vec3 qrot(const Quat& q, const Vec3& v) {
    Vec3 u{q.x, q.y, q.z};
    Vec3 t = 2.0 * cross(u, v);
    return v + q.w * t + cross(u, t);
}

inline Quat qexp(const Vec3& r) {
    double a = norm(r);
    double half = 0.5 * a;
    double s = (a > 1e-8) ? (std::sin(half) / a) : (0.5 - a * a / 48.0);
    return {std::cos(half), s * r.x, s * r.y, s * r.z};
}

inline Vec3 qlog(const Quat& q_in) {
    Quat q = qnormalise(q_in);
    if (q.w < 0.0) {
        q = {-q.w, -q.x, -q.y, -q.z};
    }
    Vec3 u{q.x, q.y, q.z};
    double un = norm(u);
    if (un < 1e-12) {
        return 2.0 * u;
    }
    double a = 2.0 * std::atan2(un, q.w);
    return (a / un) * u;
}

// Extract columns of R_AB (B axes in A)
inline void qaxes(const Quat& q, Vec3& ex, Vec3& ey, Vec3& ez) {
    ex = qrot(q, {1.0, 0.0, 0.0});
    ey = qrot(q, {0.0, 1.0, 0.0});
    ez = qrot(q, {0.0, 0.0, 1.0});
}

// Build quaternion from orthonormal axes (ex, ey, ez)
inline Quat quat_from_axes(const Vec3& ex, const Vec3& ey, const Vec3& ez) {
    // Rotation matrix M has columns ex, ey, ez
    double m00 = ex.x, m01 = ey.x, m02 = ez.x;
    double m10 = ex.y, m11 = ey.y, m12 = ez.y;
    double m20 = ex.z, m21 = ey.z, m22 = ez.z;
    double tr = m00 + m11 + m22;
    Quat q;
    if (tr > 0.0) {
        double s = 2.0 * std::sqrt(tr + 1.0);
        q.w = 0.25 * s;
        q.x = (m21 - m12) / s;
        q.y = (m02 - m20) / s;
        q.z = (m10 - m01) / s;
    } else if (m00 > m11 && m00 > m22) {
        double s = 2.0 * std::sqrt(1.0 + m00 - m11 - m22);
        q.w = (m21 - m12) / s;
        q.x = 0.25 * s;
        q.y = (m01 + m10) / s;
        q.z = (m02 + m20) / s;
    } else if (m11 > m22) {
        double s = 2.0 * std::sqrt(1.0 + m11 - m00 - m22);
        q.w = (m02 - m20) / s;
        q.x = (m01 + m10) / s;
        q.y = 0.25 * s;
        q.z = (m12 + m21) / s;
    } else {
        double s = 2.0 * std::sqrt(1.0 + m22 - m00 - m11);
        q.w = (m10 - m01) / s;
        q.x = (m02 + m20) / s;
        q.y = (m12 + m21) / s;
        q.z = 0.25 * s;
    }
    return qnormalise(q);
}

// Cubic Hermite pose interpolation between (p0, q0, v0, w0) and (p1, q1, v1, w1) over [0, dt]
inline void hermite_pose(const Vec3& p0, const Quat& q0, const Vec3& v0, const Vec3& w0,
                         const Vec3& p1, const Quat& q1, const Vec3& v1, const Vec3& w1,
                         double dt, double s,
                         Vec3& ps, Quat& qs, Vec3& vs, Vec3& ws, Vec3& as, Vec3& dws) {
    double s2 = s * s;
    double s3 = s2 * s;
    double h00 = 2.0 * s3 - 3.0 * s2 + 1.0;
    double h10 = s3 - 2.0 * s2 + s;
    double h01 = -2.0 * s3 + 3.0 * s2;
    double h11 = s3 - s2;

    double dh00 = 6.0 * s2 - 6.0 * s;
    double dh10 = 3.0 * s2 - 4.0 * s + 1.0;
    double dh01 = -6.0 * s2 + 6.0 * s;
    double dh11 = 3.0 * s2 - 2.0 * s;

    double d2h00 = 12.0 * s - 6.0;
    double d2h10 = 6.0 * s - 4.0;
    double d2h01 = -12.0 * s + 6.0;
    double d2h11 = 6.0 * s - 2.0;

    double inv_dt = (dt > 1e-15) ? (1.0 / dt) : 0.0;
    double inv_dt2 = inv_dt * inv_dt;

    ps = h00 * p0 + (h10 * dt) * v0 + h01 * p1 + (h11 * dt) * v1;
    vs = (dh00 * inv_dt) * p0 + dh10 * v0 + (dh01 * inv_dt) * p1 + dh11 * v1;
    as = (d2h00 * inv_dt2) * p0 + (d2h10 * inv_dt) * v0 + (d2h01 * inv_dt2) * p1 + (d2h11 * inv_dt) * v1;

    // Rotation via relative world rotation vector phi = log(q1 * conj(q0))
    Vec3 phi = qlog(qmul(q1, qconj(q0)));
    Vec3 th = (h10 * dt) * w0 + h01 * phi + (h11 * dt) * w1;
    qs = qnormalise(qmul(qexp(th), q0));
    ws = dh10 * w0 + (dh01 * inv_dt) * phi + dh11 * w1;
    dws = (d2h10 * inv_dt) * w0 + (d2h01 * inv_dt2) * phi + (d2h11 * inv_dt) * w1;
}

} // namespace core_b
