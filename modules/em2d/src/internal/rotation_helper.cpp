/**
 *  \file rotation_helper.cpp
 *  \brief Functions related with rotations in em2d.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
*/

#include "IMP/em2d/internal/rotation_helper.h"
#include <IMP/constants.h>
#include <cmath>

IMPEM2D_BEGIN_INTERNAL_NAMESPACE

namespace {
int next(int axis) {
  axis += 1;
  if (axis > 3) {
    return 1;
  } else {
    return axis;
  }
}

int previous(int axis) {
  axis -= 1;
  if (axis == 0) {
    return 3;
  } else {
    return axis;
  }
}

DoubleMatrix quaternion_to_matrix(const algebra::VectorD<4> &v) {
  DoubleMatrix M(3, 3);
  M(0, 0) = v[0] * v[0] + v[1] * v[1] - v[2] * v[2] - v[3] * v[3];
  M(0, 1) = 2 * (v[1] * v[2] - v[0] * v[3]);
  M(0, 2) = 2 * (v[1] * v[3] + v[0] * v[2]);
  M(1, 0) = 2 * (v[1] * v[2] + v[0] * v[3]);
  M(1, 1) = v[0] * v[0] - v[1] * v[1] + v[2] * v[2] - v[3] * v[3];
  M(1, 2) = 2 * (v[2] * v[3] - v[0] * v[1]);
  M(2, 0) = 2 * (v[1] * v[3] - v[0] * v[2]);
  M(2, 1) = 2 * (v[2] * v[3] + v[0] * v[1]);
  M(2, 2) = v[0] * v[0] - v[1] * v[1] - v[2] * v[2] + v[3] * v[3];
  return M;
}

} // anonymous namespace

void spherical_even_distribution(const unsigned long N,
                                 algebra::SphericalVector3Ds &vs) {
  vs.resize(N);
  double ratio = (1 + sqrt(5.)) / 2;  // golden ratio
  double increment = 2 * PI / ratio;  // how much to increment the longitude
  double dz = 2. / static_cast<double>(N);  // unit sphere has diameter 2
  for (unsigned i = 0; i < N; ++i) {
    double z = i * dz - 1 + dz / 2.;  //  z location of each band/point
    double radius = sqrt(1 - z * z);
    double az = i * increment;  // azimuth
    double x = radius * cos(az);
    double y = radius * sin(az);
    algebra::Vector3D v(x, y, z);
    vs[i] = algebra::SphericalVector3D(v);
  }
}

void semispherical_even_distribution(const unsigned long N,
                                     algebra::SphericalVector3Ds &vs) {
  vs.resize(0);
  algebra::SphericalVector3Ds temp(2 * N);
  spherical_even_distribution(2 * N, temp);
  for (unsigned long i = 0; i < 2 * N; ++i) {
    if (temp[i][1] < (PI / 2)) {
      vs.push_back(temp[i]);
    }
  }
  // Check
  if (vs.size() < N) {
    IMP_WARN("semispherical_even_distribution: less than N points "
             "created." << std::endl);
  }
}

algebra::Rotation3D get_rotation_from_projection_direction(
    const algebra::SphericalVector3D &v) {
  // The rotation is obtained after inverting the zenith angle vs[1] in the
  // direction of the y-axis that would result after rotating an azimuth v[2]
  algebra::Vector3D axis(-sin(v[2]), cos(v[2]), 0);
  // return get_rotation_in_radians_about_axis(axis,-v[1]);
  return algebra::get_rotation_about_axis(axis, -v[1]);
}

// Herter, T. Computers & Graphics Volume 17, Issue 5, September-October 1993
algebra::Vector3D get_euler_angles_from_rotation(const algebra::Rotation3D &R,
                                                 int a1, int a2) {
  algebra::VectorD<4> q = R.get_quaternion();
  DoubleMatrix M = quaternion_to_matrix(q);
  // Only treat as degenerate (gimbal lock) if sin(theta) is so small that
  // phi and psi cannot be separately determined
  double epsilon = 1e-8;
  double theta, phi, psi, cos_auxiliar_angle, sin_auxiliar_angle;
  bool positive_orientation = true;
  int c = 0;
  if (a2 == next(a1)) {
    positive_orientation = true;
    a2 = next(a1);
    c = next(a2);
  } else if (a2 == previous(a1)) {
    positive_orientation = false;
    a2 = previous(a1);
    c = previous(a2);
  }
  // Adjust indices for C++ matrix access
  a1 -= 1;
  a2 -= 1;
  c -= 1;

  double sin_theta = std::hypot(M(a2, a1), M(c, a1));
  theta = std::atan2(sin_theta, M(a1, a1));
  if (sin_theta > epsilon) {
    cos_auxiliar_angle = M(a1, c);
    if (!positive_orientation) {
      cos_auxiliar_angle = -cos_auxiliar_angle;
    }
    phi = atan2(M(a1, a2), cos_auxiliar_angle);
    sin_auxiliar_angle = M(a2, a1);
    cos_auxiliar_angle = M(c, a1);
    if (positive_orientation) {
      cos_auxiliar_angle = -cos_auxiliar_angle;
    }
  } else {
    phi = 0.0;
    cos_auxiliar_angle = M(a2, a2);
    sin_auxiliar_angle = M(c, a2);
    if (!positive_orientation) {
      sin_auxiliar_angle = -sin_auxiliar_angle;
    }
  }
  psi = atan2(sin_auxiliar_angle, cos_auxiliar_angle);
  algebra::Vector3D euler_angles(phi, theta, psi);
  return euler_angles;
}

IMPEM2D_END_INTERNAL_NAMESPACE
