/**
 *  \file has_random_shuffle.cpp
 *  \brief Check if std::random_shuffle is available.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <algorithm>

int main(void) {
  int x[5];
  std::random_shuffle(&x[0], &x[4]);
  return 0;
}
