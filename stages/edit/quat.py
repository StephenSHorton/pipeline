"""Quaternions as numpy arrays [x, y, z, w] (glTF's order), vectorised over leading axes. No model, no state."""
from __future__ import annotations

import numpy as np

I = np.array([0.0, 0.0, 0.0, 1.0])


def norm(q):
    q = np.asarray(q, float)
    return q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)


def mul(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz], -1)


def inv(q):
    q = np.asarray(q, float)
    return q * np.array([-1.0, -1.0, -1.0, 1.0])


def mat(q):
    x, y, z, w = np.moveaxis(norm(q), -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
                     np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
                     np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def rot(q, v):
    """v turned by q (broadcast)."""
    return np.einsum("...ab,...b->...a", mat(q), np.asarray(v, float))


def axis(ax, ang):
    """Turn by ang radians (scalar or array) about the axis ax."""
    ax = np.asarray(ax, float)
    ax = ax / np.linalg.norm(ax)
    ang = np.asarray(ang, float)[..., None]
    return np.concatenate([ax * np.sin(ang / 2), np.cos(ang / 2)], -1)


def between(a, b):
    """The shortest turn taking direction a to direction b (broadcast)."""
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
    b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-12)
    c = np.cross(a, b)
    d = np.sum(a * b, -1, keepdims=True)
    q = np.concatenate([c, 1 + d], -1)
    # opposite directions: any axis at right angles
    opp = (1 + d[..., 0]) < 1e-9
    if np.any(opp):
        alt = np.cross(a, [1.0, 0.0, 0.0])
        alt = np.where(np.linalg.norm(alt, axis=-1, keepdims=True) < 1e-6, np.cross(a, [0.0, 1.0, 0.0]), alt)
        q = np.where(opp[..., None], np.concatenate([alt, np.zeros_like(d)], -1), q)
    return norm(q)


def slerp(a, b, t):
    a = norm(a)
    b = norm(b).copy()
    d = np.sum(a * b, -1)
    b = np.where((d < 0)[..., None], -b, b)
    d = np.abs(d)
    t = np.asarray(t, float)[..., None]
    th = np.arccos(np.clip(d, -1, 1))[..., None]
    s = np.sin(th)
    small = s < 1e-6
    w0 = np.where(small, 1 - t, np.sin((1 - t) * th) / np.where(small, 1, s))
    w1 = np.where(small, t, np.sin(t * th) / np.where(small, 1, s))
    return norm(w0 * a + w1 * b)


def angle(q):
    """The turn's size in radians, 0 to pi."""
    w = np.abs(norm(q)[..., 3])
    return 2 * np.arccos(np.clip(w, 0, 1))


def continuous(q):
    """Flip signs along the first axis (time) so neighbouring keys never take the long way round."""
    q = np.array(q, float)
    for f in range(1, len(q)):
        flip = np.sum(q[f] * q[f - 1], -1) < 0
        q[f][flip] *= -1
    return q


def from_mat(R):
    """Rotation matrices (..., 3, 3) to quaternions."""
    R = np.asarray(R, float)
    m00, m11, m22 = R[..., 0, 0], R[..., 1, 1], R[..., 2, 2]
    t = m00 + m11 + m22
    q = np.zeros(R.shape[:-2] + (4,))
    c0 = t > 0
    s = np.sqrt(np.maximum(t + 1, 1e-12)) * 2
    q0 = np.stack([(R[..., 2, 1] - R[..., 1, 2]) / s, (R[..., 0, 2] - R[..., 2, 0]) / s, (R[..., 1, 0] - R[..., 0, 1]) / s, 0.25 * s], -1)
    c1 = ~c0 & (m00 > m11) & (m00 > m22)
    s1 = np.sqrt(np.maximum(1 + m00 - m11 - m22, 1e-12)) * 2
    q1 = np.stack([0.25 * s1, (R[..., 0, 1] + R[..., 1, 0]) / s1, (R[..., 0, 2] + R[..., 2, 0]) / s1, (R[..., 2, 1] - R[..., 1, 2]) / s1], -1)
    c2 = ~c0 & ~c1 & (m11 > m22)
    s2 = np.sqrt(np.maximum(1 + m11 - m00 - m22, 1e-12)) * 2
    q2 = np.stack([(R[..., 0, 1] + R[..., 1, 0]) / s2, 0.25 * s2, (R[..., 1, 2] + R[..., 2, 1]) / s2, (R[..., 0, 2] - R[..., 2, 0]) / s2], -1)
    s3 = np.sqrt(np.maximum(1 + m22 - m00 - m11, 1e-12)) * 2
    q3 = np.stack([(R[..., 0, 2] + R[..., 2, 0]) / s3, (R[..., 1, 2] + R[..., 2, 1]) / s3, 0.25 * s3, (R[..., 1, 0] - R[..., 0, 1]) / s3], -1)
    q = np.where(c0[..., None], q0, np.where(c1[..., None], q1, np.where(c2[..., None], q2, q3)))
    return norm(q)


def frame(d, side):
    """A frame as a matrix whose columns are the direction d, the side axis made square to it, and their cross
    product."""
    d = np.asarray(d, float)
    d = d / np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-12)
    s = np.asarray(side, float) - d * np.sum(np.asarray(side, float) * d, -1, keepdims=True)
    s = s / np.maximum(np.linalg.norm(s, axis=-1, keepdims=True), 1e-12)
    return np.stack([d, s, np.cross(d, s)], -1)


def aim(d0, side0, d1, side1):
    """The world turn that takes a bone lying along d0 (its side along side0) to lie along d1 (side along side1)."""
    return from_mat(frame(d1, side1) @ np.swapaxes(frame(d0, side0), -1, -2))
