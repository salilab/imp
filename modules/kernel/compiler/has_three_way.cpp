/**
 *  \file has_three_way.cpp
 *  \brief Check if the compiler supports the three-way comparison (<=>) operator.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <memory>
int main(void) {
  int A = 1, B = 2;
  return (A <=> B) < 0;
}
