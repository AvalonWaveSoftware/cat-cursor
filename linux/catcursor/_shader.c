/*
 * Cat Cursor native SDF character & superhero spark renderer (C99).
 * Direct 1:1 port of Cat Cursor v1.3 Metal shaders (Sources/Renderer.swift & Sources/Powers.swift).
 * Outputs premultiplied BGRA32 (Qt QImage::Format_ARGB32_Premultiplied on little-endian).
 */

#include <math.h>
#include <stdint.h>
#include <string.h>

typedef struct { float x, y; } f2;
typedef struct { float x, y, z; } f3;
typedef struct { float x, y, z, w; } f4;

typedef struct {
    f4 a, b, sh, up, info;
} Prim;

typedef struct {
    f4 view, headC, headF, headL, headU;
    f4 fur, fur2, eye, pupil, outline, lineC, inner, acc;
    f4 p1, p2, p3;
} Uniforms;

typedef struct {
    f4 ab, color, shape;
} Spark;

static inline float clampf(float x, float lo, float hi) {
    return x < lo ? lo : (x > hi ? hi : x);
}
static inline float mixf(float a, float b, float t) {
    return a + (b - a) * t;
}
static inline f3 mix3(f3 a, f3 b, float t) {
    return (f3){ a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t };
}
static inline float smoothstep(float e0, float e1, float x) {
    float t = clampf((x - e0) / (e1 - e0), 0.0f, 1.0f);
    return t * t * (3.0f - 2.0f * t);
}
static inline float stepf(float e, float x) {
    return x < e ? 0.0f : 1.0f;
}
static inline float fractf(float x) {
    return x - floorf(x);
}
static inline float dot2(f2 a, f2 b) { return a.x * b.x + a.y * b.y; }
static inline float dot3(f3 a, f3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline float len2(f2 a) { return sqrtf(a.x * a.x + a.y * a.y); }
static inline float cross2(f2 a, f2 b) { return a.x * b.y - a.y * b.x; }

static inline float cone(f2 p, f2 a, f2 b, float ra, float rb) {
    f2 ba = { b.x - a.x, b.y - a.y };
    float l2 = ba.x * ba.x + ba.y * ba.y;
    float dr = ra - rb;
    if (l2 <= dr * dr + 1e-4f) {
        float da = sqrtf((p.x - a.x)*(p.x - a.x) + (p.y - a.y)*(p.y - a.y)) - ra;
        float db = sqrtf((p.x - b.x)*(p.x - b.x) + (p.y - b.y)*(p.y - b.y)) - rb;
        return da < db ? da : db;
    }
    float l = sqrtf(l2);
    float invl = 1.0f / l;
    f2 d = { ba.x * invl, ba.y * invl };
    f2 q = { p.x - a.x, p.y - a.y };
    f2 w = { fabsf(cross2(d, q)), dot2(d, q) };
    float s = dr * invl;
    float c = sqrtf(fmaxf(0.0f, 1.0f - s * s));
    float k = -s * w.x + c * w.y;
    if (k < 0.0f) return sqrtf(w.x * w.x + w.y * w.y) - ra;
    if (k > c * l) return sqrtf(w.x * w.x + (w.y - l) * (w.y - l)) - rb;
    return c * w.x + s * w.y - ra;
}

static inline float smin(float a, float b, float k) {
    if (k < 0.01f) return a < b ? a : b;
    float h = fmaxf(k - fabsf(a - b), 0.0f) / k;
    return (a < b ? a : b) - h * h * k * 0.25f;
}

static inline float cover(float d, float aa) {
    return clampf(0.5f - d / aa, 0.0f, 1.0f);
}

static inline float hash2(f2 p) {
    return fractf(sinf(p.x * 41.3f + p.y * 289.1f) * 43758.5f);
}

static inline f4 shade_pixel(f2 at, const Uniforms *u, const Prim *pr, int n, float off_x, float off_y) {
    float s = u->view.x;
    float aa = 1.3f / s;
    f2 p = { at.x / s + off_x, (u->view.y - at.y) / s + off_y };

    float D = 1e3f, best = -1e4f, nearest = 1e3f, S = 1e3f;
    float dh = 1e3f, headZ = -1e4f, dl = 1e3f, legZ = -1e4f;
    float dEar = 1e3f, dEar2 = 1e3f, contact = 1e3f;
    int win = 0, near_i = 0;
    float wt = 0.0f, nt = 0.0f;
    f3 nrm = { 0.0f, 0.0f, 1.0f };

    for (int i = 0; i < n; i++) {
        const Prim *q = &pr[i];
        f2 qa = { q->a.x, q->a.y };
        f2 qb = { q->b.x, q->b.y };
        float d = cone(p, qa, qb, q->a.w, q->b.w);
        D = smin(D, d, q->up.w);
        f2 ba = { qb.x - qa.x, qb.y - qa.y };
        float denom = ba.x * ba.x + ba.y * ba.y;
        float t = clampf(((p.x - qa.x) * ba.x + (p.y - qa.y) * ba.y) / (denom > 1e-3f ? denom : 1e-3f), 0.0f, 1.0f);
        float r = mixf(q->a.w, q->b.w, t);
        float z = mixf(q->a.z, q->b.z, t);
        int part = (int)q->info.x;
        if (d < nearest) { nearest = d; near_i = i; nt = t; }
        if (d < 0.0f) {
            float ox = p.x - mixf(qa.x, qb.x, t);
            float oy = p.y - mixf(qa.y, qb.y, t);
            float h = sqrtf(fmaxf(r * r - (ox * ox + oy * oy), 0.0f));
            float zz = z + h;
            if (zz > best) {
                best = zz; win = i; wt = t;
                float invr = r > 1e-5f ? 1.0f / r : 1.0f;
                nrm = (f3){ ox * invr, oy * invr, h * invr };
            }
        }
        if (part == 2) { if (d < dh) { dh = d; headZ = z; } }
        if ((part == 4 || part == 6) && d > 0.0f && d < dl) { dl = d; legZ = z; }
        if (part == 8) {
            if (q->info.w > 0.0f) { if (d < dEar) dEar = d; }
            else { if (d < dEar2) dEar2 = d; }
        }
        f2 pg = { p.x, p.y * 2.1f };
        f2 sa = { q->sh.x, q->sh.y * 2.1f };
        f2 sb = { q->sh.z, q->sh.w * 2.1f };
        float ds = cone(pg, sa, sb, q->a.w * 0.85f, q->b.w * 0.85f);
        S = smin(S, ds, 6.0f);
        if (part == 7 && ds < contact) contact = ds;
    }

    float ow = u->p1.y;
    float inside = cover(D, aa);
    float rim = cover(D - ow, aa);
    float shadow = u->p3.x * (0.85f * smoothstep(9.0f, -12.0f, S) + 0.75f * smoothstep(8.0f, -5.0f, contact));
    float halo = 0.10f * smoothstep(ow + 3.5f, ow, D);
    float bg_a = shadow > halo ? shadow : halo;
    if (inside < 1e-4f && rim < 1e-4f) {
        return (f4){ 0.0f, 0.0f, 0.0f, bg_a };
    }

    if (best < -9e3f) { win = near_i; wt = nt; }
    const Prim *w = &pr[win];
    int part = (int)w->info.x;
    int pat = (int)u->p1.x;
    float T = mixf(w->info.y, w->info.z, wt);
    float dorsal = dot3(nrm, (f3){ w->up.x, w->up.y, w->up.z });

    f3 vF = { u->headF.x, u->headF.y, u->headF.z };
    f3 vL = { u->headL.x, u->headL.y, u->headL.z };
    f3 vU = { u->headU.x, u->headU.y, u->headU.z };
    f2 hq = { (p.x - u->headC.x) / u->headC.w, (p.y - u->headC.y) / u->headC.w };
    float hh = 1.0f - dot2(hq, hq);
    f3 hv = { hq.x, hq.y, sqrtf(fmaxf(hh, 0.0f)) };
    float f = dot3(hv, vF), l = dot3(hv, vL), uu = dot3(hv, vU);
    int isHead = (part == 2 || part == 12);

    f3 col = { u->fur.x, u->fur.y, u->fur.z };
    f3 fur2 = { u->fur2.x, u->fur2.y, u->fur2.z };
    f3 inner = { u->inner.x, u->inner.y, u->inner.z };
    f3 acc = { u->acc.x, u->acc.y, u->acc.z };
    f3 eye = { u->eye.x, u->eye.y, u->eye.z };
    f3 pupil = { u->pupil.x, u->pupil.y, u->pupil.z };
    f3 lineC = { u->lineC.x, u->lineC.y, u->lineC.z };
    float m = 0.0f;

    if (part <= 9 || part == 12) {
        if (pat == 1) {
            float wv = 0.04f * sinf(dorsal * 5.0f);
            if (part == 0 || part == 1) {
                float b = fabsf(fractf((T + (part == 1 ? 0.1f : 0.0f) + wv) * 3.4f) - 0.5f) * 2.0f;
                m = smoothstep(0.0f, 0.12f, b - mixf(1.02f, 0.60f, clampf(dorsal * 0.75f + 0.55f, 0.0f, 1.0f)));
            } else if (part == 9) {
                float b = fabsf(fractf(T * 5.5f) - 0.5f) * 2.0f;
                m = smoothstep(0.0f, 0.15f, b - 0.5f);
            } else if (part >= 3 && part <= 6) {
                float b = fabsf(fractf(T * 4.0f + 0.2f) - 0.5f) * 2.0f;
                m = smoothstep(0.0f, 0.15f, b - 0.72f) * stepf(0.2f, T);
            } else if (part == 2 && hh > 0.0f) {
                for (int k = -1; k <= 1; k++) {
                    float len_k = k == 0 ? 0.30f : 0.42f;
                    float mk = (1.0f - smoothstep(0.03f, 0.065f, fabsf(l - k * 0.2f))) * smoothstep(len_k, len_k + 0.08f, uu);
                    if (mk > m) m = mk;
                }
                if (fabsf(l) > 0.72f) {
                    float d2 = fminf(fabsf(uu - 0.02f), fabsf(uu + 0.24f));
                    float mk = 1.0f - smoothstep(0.03f, 0.06f, d2);
                    if (mk > m) m = mk;
                }
            }
        } else if (pat == 2) {
            if (part == 0) m = smoothstep(0.12f, 0.2f, -dorsal - 0.1f);
            if (part == 1) m = smoothstep(0.0f, 0.1f, -dorsal - 0.15f);
            if (part == 7) m = 1.0f;
            if (part == 4 || part == 6) m = smoothstep(0.72f, 0.76f, T);
            if (part == 9) m = smoothstep(0.74f, 0.76f, T);
            if (part == 2 && hh > 0.0f && f > 0.0f) {
                float m1 = smoothstep(0.0f, 0.06f, 0.50f - len2((f2){ l * 0.95f, uu + 0.52f }));
                float m2 = smoothstep(0.0f, 0.03f, 0.10f - fabsf(l) - fmaxf(0.0f, uu) * 0.12f) * stepf(uu, 0.7f) * stepf(-0.5f, uu) * (u->p3.z == 1.0f ? 0.0f : 1.0f);
                m = m1 > m2 ? m1 : m2;
            }
            if (part == 12) m = stepf(dorsal, 0.25f);
        } else if (pat == 3) {
            if (part == 0) m = stepf(0.42f, sinf(T * 6.5f + 1.2f) * 0.7f + dorsal * 0.75f);
            if (part == 2 && hh > 0.0f) m = stepf(0.0f, l * 1.1f + uu * 0.55f - 0.28f + 0.06f * sinf(uu * 9.0f));
            if (part == 8) m = w->info.w > 0.0f ? 1.0f : 0.0f;
            if (part == 9) m = stepf(0.35f, T);
            if (part == 5) m = stepf(T, 0.3f);
            if (u->p3.z == 4.0f && part == 8) m = 1.0f;
        } else if (pat == 4) {
            if (part >= 7 && part <= 9) m = 1.0f;
            if (part == 4 || part == 6) m = smoothstep(0.45f, 1.0f, T);
            if (part == 2 && hh > 0.0f) m = 1.0f - smoothstep(0.45f, 0.95f, len2((f2){ l, uu + 0.22f }) + (f < 0.0f ? 1.0f : 0.0f));
            if (part == 12) m = 1.0f;
        } else if (pat == 5) {
            f2 g = part == 2 ? (f2){ l * 2.6f + 7.0f, uu * 2.6f + 7.0f } : (f2){ T * 4.0f + part * 3.1f, dorsal * 2.1f + 9.0f };
            f2 c = { floorf(g.x), floorf(g.y) };
            f2 o = { g.x - c.x - 0.5f, g.y - c.y - 0.5f };
            float r = hash2(c);
            m = r > 0.3f ? 1.0f - smoothstep(0.2f, 0.28f, len2((f2){ o.x - (r - 0.5f) * 0.3f, o.y - (r - 0.5f) * 0.3f })) : 0.0f;
            if (part == 2 && f > 0.3f && uu < 0.25f) m = 0.0f;
            if (part == 7) m = 0.0f;
        } else if (pat >= 6) {
            if (part <= 1 || (part >= 3 && part <= 7)) m = 1.0f;
            if (part == 2 && hh > 0.0f && f > 0.0f) {
                float se = aa / u->headC.w;
                if (pat == 6) {
                    float d1 = fabsf(uu - 0.03f) - 0.27f + 0.10f * fabsf(l) - 0.05f * smoothstep(0.12f, 0.0f, fabsf(l));
                    float d2 = fabsf(l) - 0.93f;
                    m = cover(d1 > d2 ? d1 : d2, se * 1.5f);
                } else {
                    m = 1.0f - cover(len2((f2){ l * 0.92f, uu + 0.62f }) - 0.46f, se * 1.5f);
                }
            } else if (part == 2 && pat == 7) {
                m = 1.0f;
            }
            if (part == 2 && pat == 6 && hh > 0.0f && f <= 0.0f) {
                m = 1.0f - smoothstep(0.08f, 0.12f, fabsf(uu - 0.03f));
            }
            if (part == 8 && pat == 7) m = 1.0f;
        }

        col = mix3(col, fur2, clampf(m, 0.0f, 1.0f));
        if (pat >= 6) {
            float ac = part == 7 ? 1.0f : ((part == 4 || part == 6) ? smoothstep(0.70f, 0.74f, T) : (part == 0 ? 1.0f - smoothstep(0.055f, 0.075f, fabsf(T - 0.30f)) : 0.0f));
            col = mix3(col, acc, ac);
        }
        if (u->p3.z == 1.0f && part == 7 && pat < 6) col = inner;
        if (u->p3.z == 3.0f && part == 12) col = fur2;
        if (part == 8 && u->p3.z != 4.0f) {
            float de = w->info.w > 0.0f ? dEar : dEar2;
            float low = u->p3.z == 3.0f ? 1.0f : smoothstep(0.12f, 0.5f, T);
            col = mix3(col, inner, cover(de + 2.9f, aa * 2.0f) * smoothstep(0.15f, 0.4f, vF.z) * low);
        }
    } else if (part == 10) {
        float k = mixf(0.86f, 1.0f, clampf(nrm.y + 0.7f, 0.0f, 1.0f));
        col = (f3){ acc.x * k, acc.y * k, acc.z * k };
    } else if (part == 11) {
        if (u->p2.z < 5.0f && u->p3.w == 1.0f) {
            float k = mixf(0.8f, 1.05f, clampf(nrm.y + 0.7f, 0.0f, 1.0f));
            col = (f3){ 0.95f * k, 0.75f * k, 0.25f * k };
        } else {
            float k = mixf(0.9f, 1.0f, clampf(nrm.y + 0.8f, 0.0f, 1.0f));
            col = (f3){ 0.985f * k, 0.98f * k, 0.96f * k };
        }
    }

    /* Ground shading */
    float gt = smoothstep(-3.0f, -0.6f, (p.y - u->headC.y) / u->headC.w);
    col.x *= mixf(0.945f, 1.0f, gt);
    col.y *= mixf(0.925f, 1.0f, gt);
    col.z *= mixf(0.90f, 1.0f, gt);

    /* Overlap creases */
    if (!isHead && part != 8 && part < 10 && headZ > best && dh > 0.0f) {
        f2 dp = { p.x - u->headC.x, p.y - u->headC.y };
        float dl1 = len2(dp);
        f2 dv = { -vF.x, -0.45f };
        float dl2 = len2(dv);
        float ddot = (dl1 > 1e-5f && dl2 > 1e-5f) ? (dp.x * dv.x + dp.y * dv.y) / (dl1 * dl2) : 0.0f;
        float k = cover(fabsf(dh - 0.5f) - 0.3f, aa) * 0.85f * smoothstep(0.12f, 0.4f, vF.z) * smoothstep(-0.35f, 0.75f, ddot);
        col = mix3(col, lineC, k);
    }
    if (part < 8 && !isHead && legZ + 2.0f > best && dl < 2.0f) {
        col = mix3(col, lineC, cover(fabsf(dl - 0.4f) - 0.25f, aa) * 0.55f);
    }

    /* Face */
    if (isHead && hh > 0.0f && f > 0.0f) {
        float es = 0.245f * u->p2.w, ex = 0.43f;
        f2 e = { (fabsf(l) - ex) / es, (uu - 0.03f) / es };
        float fw = fmaxf(aa / u->headC.w / es * 1.1f / fmaxf(0.3f, fabsf(f)), 0.02f);
        if (fabsf(l) < 1.0f) {
            int mode = (int)u->p1.z;
            float open = u->p1.w;
            if (mode == 0 && open < 0.25f) mode = 2;
            if (mode == 0) {
                f2 g = { e.x, e.y / mixf(0.4f, 1.0f, open) };
                float r = len2(g);
                col = mix3(col, eye, cover(r - 1.0f, fw));
                col = mix3(col, pupil, cover(r - u->p3.y, fw));
                float gl = u->p3.y > 0.8f ? 0.24f : 0.15f;
                col = mix3(col, (f3){ 1.0f, 1.0f, 1.0f }, cover(len2((f2){ g.x + 0.24f, g.y - 0.30f }) - gl, fw));
            } else if (mode == 3) {
                float r = len2(e);
                float a = atan2f(e.y, e.x) / 6.28318f * (l > 0.0f ? 1.0f : -1.0f);
                float sp = fabsf(fractf(r * 2.1f - a - u->view.w * 1.5f) - 0.5f) * 2.0f;
                col = mix3(col, eye, cover(r - 1.05f, fw) * smoothstep(0.35f, 0.6f, sp));
            } else {
                float sg = mode == 1 ? 1.0f : -1.0f;
                f2 g = { e.x, e.y * sg + 0.45f };
                float arc = fmaxf(fabsf(len2(g) - 1.0f) - 0.17f, -(g.y - 0.25f));
                float d_ef = fabsf(eye.x - u->fur.x) + fabsf(eye.y - u->fur.y) + fabsf(eye.z - u->fur.z);
                f3 ec = (d_ef > 0.5f && u->p3.y < 0.8f) ? eye : pupil;
                float d_ec = fabsf(ec.x - u->fur.x) + fabsf(ec.y - u->fur.y) + fabsf(ec.z - u->fur.z);
                if (d_ec < 0.3f) ec = eye;
                col = mix3(col, ec, cover(arc, fw));
            }
        }
        float fa = aa / u->headC.w * 1.2f;
        if (u->p2.x > 0.03f) {
            float k = u->p2.x;
            f2 g = { l, uu + 0.42f };
            float mth = fmaxf(len2((f2){ g.x / 0.20f, g.y / (0.30f * k) }) - 1.0f, (g.y - 0.12f * k) / 0.2f) * 0.2f;
            col = mix3(col, (f3){ 0.66f, 0.13f, 0.18f }, cover(mth, fa));
            float tng = fmaxf(mth, (len2((f2){ g.x / 0.13f, (g.y + 0.22f * k) / 0.12f }) - 1.0f) * 0.12f);
            col = mix3(col, (f3){ 0.95f, 0.50f, 0.52f }, cover(tng, fa));
            float tooth = fmaxf(fabsf(fabsf(l) - 0.09f) - 0.035f * clampf((g.y + 0.02f) / (0.12f * k), 0.0f, 1.0f), -g.y - 0.02f);
            col = mix3(col, (f3){ 1.0f, 1.0f, 1.0f }, cover(fmaxf(tooth, mth), fa) * stepf(0.4f, k));
        }
        if (u->p2.y >= 0.0f) {
            f2 g = { l, uu - 0.52f };
            float r = len2(g);
            float a = atan2f(g.x, g.y) / 6.28318f;
            float cell = floorf(a * 8.0f + 0.5f);
            float ca = cell / 8.0f * 6.28318f;
            f2 c = { sinf(ca) * 0.155f, cosf(ca) * 0.155f };
            float on = fractf(cell / 8.0f - u->p2.y);
            float lum_s = (u->fur.x + u->fur.y + u->fur.z) * 0.33f > 0.5f ? 0.1f : 1.0f;
            f3 sc = { lum_s, lum_s, lum_s };
            col = mix3(col, sc, cover(len2((f2){ g.x - c.x, g.y - c.y }) - 0.036f, fa) * mixf(0.15f, 1.0f, on * on) * stepf(r, 0.3f));
        }
    }

    if ((u->p2.z > 0.0f || u->p3.z == 1.0f || u->p3.z == 4.0f) && isHead && vF.z > -0.25f) {
        float reach = u->p3.z == 1.0f ? 1.34f : (u->p3.z == 4.0f ? 1.36f : (u->p3.z == 3.0f ? 1.12f : 0.97f));
        f2 c = { u->headC.x + (vF.x * reach - vU.x * (reach > 1.05f ? 0.24f : 0.26f)) * u->headC.w,
                 u->headC.y + (vF.y * reach - vU.y * (reach > 1.05f ? 0.24f : 0.26f)) * u->headC.w };
        f2 g = { (p.x - c.x) / u->headC.w, (p.y - c.y) / u->headC.w };
        f3 nc = reach > 1.05f ? (f3){ 0.1f, 0.07f, 0.07f } : (f3){ 0.93f, 0.50f, 0.55f };
        float w2 = (reach > 1.05f ? 0.15f : 0.085f) * fmaxf(0.55f, fabsf(vF.z));
        float h2 = reach > 1.05f ? 0.11f : 0.06f;
        col = mix3(col, nc, cover((len2((f2){ g.x / w2, g.y / h2 }) - 1.0f) * h2, aa / u->headC.w));
    }

    f4 c = { 0.0f, 0.0f, 0.0f, bg_a };
    float ir = 1.0f - rim;
    c.x = c.x * ir + u->outline.x * rim;
    c.y = c.y * ir + u->outline.y * rim;
    c.z = c.z * ir + u->outline.z * rim;
    c.w = c.w * ir + rim;
    float ii = 1.0f - inside;
    c.x = c.x * ii + col.x * inside;
    c.y = c.y * ii + col.y * inside;
    c.z = c.z * ii + col.z * inside;
    c.w = c.w * ii + inside;
    return c;
}

static inline uint32_t pack_bgra(f4 c) {
    uint32_t b = (uint32_t)(clampf(c.z, 0.0f, 1.0f) * 255.0f + 0.5f);
    uint32_t g = (uint32_t)(clampf(c.y, 0.0f, 1.0f) * 255.0f + 0.5f);
    uint32_t r = (uint32_t)(clampf(c.x, 0.0f, 1.0f) * 255.0f + 0.5f);
    uint32_t a = (uint32_t)(clampf(c.w, 0.0f, 1.0f) * 255.0f + 0.5f);
    return (a << 24) | (r << 16) | (g << 8) | b;
}

void render_character(
    const float *u_in,
    const float *prims_in,
    int prim_count,
    int width,
    int height,
    float scale,
    float off_x,
    float off_y,
    uint8_t *out_bgra
) {
    if (width <= 0 || height <= 0 || prim_count <= 0) return;
    Uniforms u;
    memcpy(&u, u_in, sizeof(Uniforms));
    u.view.x = scale;
    u.view.y = (float)height;
    u.view.z = (float)prim_count;

    const Prim *pr = (const Prim *)prims_in;
    memset(out_bgra, 0, (size_t)width * (size_t)height * 4);

    /* Tight bounding box in canvas units (including shadow, outline & halo) */
    float min_x = 1e9f, min_y = 1e9f, max_x = -1e9f, max_y = -1e9f;
    float pad = u.p1.y + 16.0f;
    for (int i = 0; i < prim_count; i++) {
        float ra = pr[i].a.w + pad;
        float rb = pr[i].b.w + pad;
        if (pr[i].a.x - ra < min_x) min_x = pr[i].a.x - ra;
        if (pr[i].a.x + ra > max_x) max_x = pr[i].a.x + ra;
        if (pr[i].a.y - ra < min_y) min_y = pr[i].a.y - ra;
        if (pr[i].a.y + ra > max_y) max_y = pr[i].a.y + ra;

        if (pr[i].b.x - rb < min_x) min_x = pr[i].b.x - rb;
        if (pr[i].b.x + rb > max_x) max_x = pr[i].b.x + rb;
        if (pr[i].b.y - rb < min_y) min_y = pr[i].b.y - rb;
        if (pr[i].b.y + rb > max_y) max_y = pr[i].b.y + rb;

        if (pr[i].sh.x - ra < min_x) min_x = pr[i].sh.x - ra;
        if (pr[i].sh.x + ra > max_x) max_x = pr[i].sh.x + ra;
        if (pr[i].sh.y - ra * 0.6f < min_y) min_y = pr[i].sh.y - ra * 0.6f;
        if (pr[i].sh.y + ra * 0.6f > max_y) max_y = pr[i].sh.y + ra * 0.6f;

        if (pr[i].sh.z - rb < min_x) min_x = pr[i].sh.z - rb;
        if (pr[i].sh.z + rb > max_x) max_x = pr[i].sh.z + rb;
        if (pr[i].sh.w - rb * 0.6f < min_y) min_y = pr[i].sh.w - rb * 0.6f;
        if (pr[i].sh.w + rb * 0.6f > max_y) max_y = pr[i].sh.w + rb * 0.6f;
    }

    int x0 = (int)floorf((min_x - off_x) * scale);
    int x1 = (int)ceilf((max_x - off_x) * scale);
    int y0 = (int)floorf(height - (max_y - off_y) * scale);
    int y1 = (int)ceilf(height - (min_y - off_y) * scale);
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > width) x1 = width;
    if (y1 > height) y1 = height;
    if (x0 >= x1 || y0 >= y1) return;

    uint32_t *dst = (uint32_t *)out_bgra;

    /* Evaluate in 2x2 quads so we can compute exact fwidth and 4x supersample sharp coat edges */
    for (int y = y0; y < y1; y += 2) {
        int has_y1 = (y + 1 < y1);
        for (int x = x0; x < x1; x += 2) {
            int has_x1 = (x + 1 < x1);
            f4 c00 = shade_pixel((f2){ x + 0.5f, y + 0.5f }, &u, pr, prim_count, off_x, off_y);
            f4 c10 = has_x1 ? shade_pixel((f2){ x + 1.5f, y + 0.5f }, &u, pr, prim_count, off_x, off_y) : c00;
            f4 c01 = has_y1 ? shade_pixel((f2){ x + 0.5f, y + 1.5f }, &u, pr, prim_count, off_x, off_y) : c00;
            f4 c11 = (has_x1 && has_y1) ? shade_pixel((f2){ x + 1.5f, y + 1.5f }, &u, pr, prim_count, off_x, off_y) : c00;

            float er = fabsf(c10.x - c00.x) + fabsf(c01.x - c00.x);
            float eg = fabsf(c10.y - c00.y) + fabsf(c01.y - c00.y);
            float eb = fabsf(c10.z - c00.z) + fabsf(c01.z - c00.z);
            float emax = er > eg ? (er > eb ? er : eb) : (eg > eb ? eg : eb);

            if (emax >= 0.06f) {
                int coords[4][2] = { {x, y}, {x+1, y}, {x, y+1}, {x+1, y+1} };
                int valid[4] = { 1, has_x1, has_y1, has_x1 && has_y1 };
                for (int q = 0; q < 4; q++) {
                    if (!valid[q]) continue;
                    float px = coords[q][0] + 0.5f;
                    float py = coords[q][1] + 0.5f;
                    f4 s0 = shade_pixel((f2){ px - 0.125f, py - 0.375f }, &u, pr, prim_count, off_x, off_y);
                    f4 s1 = shade_pixel((f2){ px + 0.375f, py - 0.125f }, &u, pr, prim_count, off_x, off_y);
                    f4 s2 = shade_pixel((f2){ px - 0.375f, py + 0.125f }, &u, pr, prim_count, off_x, off_y);
                    f4 s3 = shade_pixel((f2){ px + 0.125f, py + 0.375f }, &u, pr, prim_count, off_x, off_y);
                    f4 avg = { (s0.x + s1.x + s2.x + s3.x) * 0.25f,
                               (s0.y + s1.y + s2.y + s3.y) * 0.25f,
                               (s0.z + s1.z + s2.z + s3.z) * 0.25f,
                               (s0.w + s1.w + s2.w + s3.w) * 0.25f };
                    dst[coords[q][1] * width + coords[q][0]] = pack_bgra(avg);
                }
            } else {
                dst[y * width + x] = pack_bgra(c00);
                if (has_x1) dst[y * width + (x + 1)] = pack_bgra(c10);
                if (has_y1) dst[(y + 1) * width + x] = pack_bgra(c01);
                if (has_x1 && has_y1) dst[(y + 1) * width + (x + 1)] = pack_bgra(c11);
            }
        }
    }
}

void render_sparks(
    const float *sparks_in,
    int spark_count,
    float view_x,
    float view_y,
    float view_w,
    float view_h,
    int width,
    int height,
    uint8_t *out_bgra
) {
    if (width <= 0 || height <= 0) return;
    memset(out_bgra, 0, (size_t)width * (size_t)height * 4);
    if (spark_count <= 0 || view_w <= 0.0f || view_h <= 0.0f) return;

    const Spark *sp = (const Spark *)sparks_in;
    float sx = (float)width / view_w;
    float sy = (float)height / view_h;
    float aa = sqrtf((1.0f / sx) * (1.0f / sx) + (1.0f / sy) * (1.0f / sy)) * 0.7f;

    for (int i = 0; i < spark_count; i++) {
        Spark q = sp[i];
        f2 a = { q.ab.x, q.ab.y };
        f2 b = { q.ab.z, q.ab.w };
        float r = q.shape.x > q.shape.y ? q.shape.x : q.shape.y;
        int kind = (int)q.shape.z;
        float pad = (kind == 0) ? (r * 4.0f + 3.0f) : (r * 1.5f + 2.0f);

        float min_wx = fminf(a.x, b.x) - pad;
        float max_wx = fmaxf(a.x, b.x) + pad;
        float min_wy = fminf(a.y, b.y) - pad;
        float max_wy = fmaxf(a.y, b.y) + pad;

        int x0 = (int)floorf((min_wx - view_x) * sx);
        int x1 = (int)ceilf((max_wx - view_x) * sx);
        int y0 = (int)floorf((view_y + view_h - max_wy) * sy);
        int y1 = (int)ceilf((view_y + view_h - min_wy) * sy);
        if (x0 < 0) x0 = 0;
        if (y0 < 0) y0 = 0;
        if (x1 > width) x1 = width;
        if (y1 > height) y1 = height;
        if (x0 >= x1 || y0 >= y1) continue;

        float A = q.color.w;
        f3 col = { q.color.x, q.color.y, q.color.z };
        float cs = cosf(q.shape.w), sn = sinf(q.shape.w);
        float rx = fmaxf(q.shape.x, 0.01f);
        float e = aa / rx;
        f2 ba = { b.x - a.x, b.y - a.y };
        float ba_len2 = fmaxf(dot2(ba, ba), 1e-4f);

        for (int py = y0; py < y1; py++) {
            float wy = view_y + view_h - (py + 0.5f) / sy;
            uint8_t *row = out_bgra + (size_t)py * width * 4;
            for (int px = x0; px < x1; px++) {
                float wx = view_x + (px + 0.5f) / sx;
                f4 src = { 0.0f, 0.0f, 0.0f, 0.0f };

                if (kind == 0) {
                    float t = clampf(((wx - a.x) * ba.x + (wy - a.y) * ba.y) / ba_len2, 0.0f, 1.0f);
                    float w = mixf(q.shape.x, q.shape.y, t);
                    float d = len2((f2){ wx - a.x - ba.x * t, wy - a.y - ba.y * t });
                    float edge = clampf(0.5f - (d - w * 1.25f - 0.5f) / aa, 0.0f, 1.0f);
                    float glow = 0.34f * expf(-d * d / (w * w * 5.0f + 2.0f)) * stepf(0.05f, w);
                    float al = fmaxf(edge, glow) * A;
                    src = (f4){ col.x * al, col.y * al, col.z * al, al };
                } else if (kind == 7) {
                    float t = clampf(((wx - a.x) * ba.x + (wy - a.y) * ba.y) / ba_len2, 0.0f, 1.0f);
                    float d = len2((f2){ wx - a.x - ba.x * t, wy - a.y - ba.y * t });
                    float al = clampf(0.5f - (d - mixf(q.shape.x, q.shape.y, t) * 0.55f) / aa, 0.0f, 1.0f) * A;
                    src = (f4){ al, al, al, al };
                } else {
                    f2 qp = { (wx - a.x) / rx, (wy - a.y) / rx };
                    f2 g = { qp.x * cs + qp.y * sn, -qp.x * sn + qp.y * cs };
                    if (kind == 1) {
                        float d = len2((f2){ qp.x * (1.0f + fmaxf(0.0f, qp.y) * 0.55f), qp.y * (qp.y > 0.0f ? 0.78f : 1.0f) });
                        float al = smoothstep(1.0f, 0.72f, d) * A;
                        float ht = smoothstep(0.62f, 0.1f, len2((f2){ qp.x, qp.y + 0.22f }));
                        f3 fc = mix3(col, (f3){ 1.0f, 0.96f, 0.72f }, ht);
                        src = (f4){ fc.x * al, fc.y * al, fc.z * al, al };
                    } else if (kind == 2) {
                        float s6 = 3.14159265f / 3.0f;
                        float an = atan2f(g.y, g.x);
                        an = fabsf(fractf(an / s6 + 0.5f) - 0.5f) * s6;
                        float lg = len2(g);
                        f2 h = { lg * cosf(an), lg * sinf(an) };
                        float d = fmaxf(h.y - 0.09f, h.x - 1.0f);
                        f2 nv = { h.x - 0.52f, h.y };
                        float d2 = fmaxf(fabsf(nv.y - nv.x) - 0.09f, fmaxf(nv.x - 0.26f, -nv.x));
                        if (d2 < d) d = d2;
                        float in1 = clampf(0.5f - d / e, 0.0f, 1.0f);
                        float rim = clampf(0.5f - (d - 0.13f) / e, 0.0f, 1.0f) * 0.85f;
                        float al = fmaxf(in1, rim) * A;
                        f3 fc = mix3(col, (f3){ 1.0f, 1.0f, 1.0f }, in1);
                        src = (f4){ fc.x * al, fc.y * al, fc.z * al, al };
                    } else if (kind == 3) {
                        float d = (sqrtf(fabsf(g.x)) + sqrtf(fabsf(g.y))) - 1.0f;
                        float al = clampf(0.5f - d / (e * 1.5f + 0.02f), 0.0f, 1.0f);
                        float glow = 0.25f * expf(-dot2(g, g) * 5.0f);
                        float k = fmaxf(al, glow) * A;
                        f3 fc = mix3(col, (f3){ 1.0f, 1.0f, 1.0f }, smoothstep(-0.35f, -0.75f, d));
                        src = (f4){ fc.x * k, fc.y * k, fc.z * k, k };
                    } else if (kind == 4) {
                        f2 h = { qp.x, qp.y / 0.5f };
                        float d = fabsf(len2(h) - 0.86f) - 0.09f;
                        float al = clampf(0.5f - d / (e * 1.6f), 0.0f, 1.0f) * A * 0.9f;
                        src = (f4){ col.x * al, col.y * al, col.z * al, al };
                    } else if (kind == 5) {
                        float d1 = len2((f2){ g.x - 0.25f, g.y - 0.1f }) / 0.72f;
                        float d2 = len2((f2){ g.x + 0.32f, g.y - 0.08f }) / 0.62f;
                        float d3 = len2((f2){ g.x, g.y + 0.28f }) / 0.66f;
                        float d = fminf(d1, fminf(d2, d3));
                        float al = smoothstep(1.0f, 0.55f, d) * A;
                        src = (f4){ col.x * al, col.y * al, col.z * al, al };
                    } else {
                        float d = fmaxf(fmaxf(fabsf(g.x), fabsf(g.y)), (fabsf(g.x) + fabsf(g.y)) * 0.72f) - 0.8f;
                        float inn = clampf(0.5f - (d + 0.16f) / e, 0.0f, 1.0f);
                        float all = clampf(0.5f - d / e, 0.0f, 1.0f) * A;
                        float sh = qp.y > 0.0f ? 1.12f : 0.85f;
                        f3 fc = mix3((f3){ 0.98f, 0.97f, 0.95f }, (f3){ col.x * sh, col.y * sh, col.z * sh }, inn);
                        src = (f4){ fc.x * all, fc.y * all, fc.z * all, all };
                    }
                }

                if (src.w <= 1e-4f) continue;
                uint8_t *pix = row + px * 4;
                float inv = 1.0f - clampf(src.w, 0.0f, 1.0f);
                float db = pix[0] * (1.0f / 255.0f);
                float dg = pix[1] * (1.0f / 255.0f);
                float dr = pix[2] * (1.0f / 255.0f);
                float da = pix[3] * (1.0f / 255.0f);
                pix[0] = (uint8_t)(clampf(src.z + db * inv, 0.0f, 1.0f) * 255.0f + 0.5f);
                pix[1] = (uint8_t)(clampf(src.y + dg * inv, 0.0f, 1.0f) * 255.0f + 0.5f);
                pix[2] = (uint8_t)(clampf(src.x + dr * inv, 0.0f, 1.0f) * 255.0f + 0.5f);
                pix[3] = (uint8_t)(clampf(src.w + da * inv, 0.0f, 1.0f) * 255.0f + 0.5f);
            }
        }
    }
}
