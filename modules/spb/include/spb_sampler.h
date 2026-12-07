/**
 *  \file IMP/spb/spb_sampler.h
 *  \brief SPB Sampler.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#ifndef IMPSPB_SPB_SAMPLER_H
#define IMPSPB_SPB_SAMPLER_H

#include <IMP/Pointer.h>
#include <IMP/Particle.h>
#include <IMP/core/MonteCarlo.h>
#include <IMP/spb/spb_main.h>
#include <IMP/spb/spb_config.h>

IMPSPB_BEGIN_NAMESPACE

IMPSPBEXPORT IMP::Pointer<core::MonteCarlo> setup_SPBMonteCarlo(
    Model *m, core::MonteCarloMovers &mvs, double temp,
    spb::SPBParameters myparam);

IMPSPBEXPORT void add_BallMover(Particles ps, double dx,
                                     core::MonteCarloMovers &mvs);

IMPSPBEXPORT void add_PbcBoxedMover(Particles ps, double dx,
                                         algebra::Vector3Ds centers,
                                         algebra::Transformation3Ds trs,
                                         core::MonteCarloMovers &mvs,
                                         Particle *SideXY, Particle *SideZ);

IMPSPBEXPORT void add_PbcBoxedRigidBodyMover(
    Particles ps, double dx, double dang, algebra::Vector3Ds centers,
    algebra::Transformation3Ds trs, core::MonteCarloMovers &mvs,
    Particle *SideXY, Particle *SideZ);

IMPSPBEXPORT void add_NuisanceMover(Particle *p, double dp,
                                         core::MonteCarloMovers &mvs);

IMPSPB_END_NAMESPACE

#endif /* IMPSPB_SPB_SAMPLER_H */
