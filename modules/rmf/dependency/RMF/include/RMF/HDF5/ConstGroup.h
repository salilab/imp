/**
 *  \file RMF/HDF5/ConstGroup.h
 *  \brief Read-only access to an HDF5 group.
 *
 *  Copyright 2007-2022 IMP Inventors. All rights reserved.
 *
 */

#ifndef RMF_HDF5_CONST_GROUP_H
#define RMF_HDF5_CONST_GROUP_H

#include "RMF/config.h"
#include "Object.h"
#include "DataSetD.h"
#include "ConstAttributes.h"
#include "DataSetCreationPropertiesD.h"

RMF_ENABLE_WARNINGS namespace RMF {
  namespace HDF5 {

  typedef ConstAttributes<Object> ConstGroupAttributes;
#ifndef RMF_DOXYGEN
  typedef std::vector<ConstGroupAttributes> ConstGroupAttributesList;
#endif

  /** Wrap an HDF5 Group. See
      \external{https://docs.hdfgroup.org/releases/hdf5/v1_14/v1_14_4/documentation/doxygen/group___h5_g.html,
      the HDF5 manual} for more information.
   */
  class RMFEXPORT ConstGroup : public ConstAttributes<Object> {
    typedef ConstAttributes<Object> P;
    friend class ConstFile;
    unsigned int get_number_of_links() const {
      H5G_info_t info;
      RMF_HDF5_CALL(H5Gget_info(get_handle(), &info));
      unsigned int n = info.nlinks;
      return n;
    }
#ifndef SWIG
   protected:
    ConstGroup(std::shared_ptr<SharedHandle> h);
#endif
   public:
    ConstGroup() {};
    RMF_SHOWABLE(ConstGroup, "Group " << get_name());

    // create from an existing group
    ConstGroup(ConstGroup parent, std::string name);
    template <class TypeTraits, unsigned int D>
    ConstDataSetD<TypeTraits, D> get_child_data_set(std::string name) const {
      DataSetAccessPropertiesD<TypeTraits, D> props;
      return ConstDataSetD<TypeTraits, D>(get_shared_handle(), name, props);
    }
    template <class TypeTraits, unsigned int D>
    ConstDataSetD<TypeTraits, D> get_child_data_set(
        std::string name, DataSetAccessPropertiesD<TypeTraits, D> props) const {
      return ConstDataSetD<TypeTraits, D>(get_shared_handle(), name, props);
    }

#define RMF_HDF5_DATA_SET_CONST_METHODS_D(                               \
    lcname, UCName, PassValue, ReturnValue, PassValues, ReturnValues, D) \
  ConstDataSetD<UCName##Traits, D> get_child_##lcname##_data_set_##D##d( \
      std::string name,                                                  \
      DataSetAccessPropertiesD<UCName##Traits, D> props) const {         \
    return get_child_data_set<UCName##Traits, D>(name, props);           \
  }                                                                      \
  ConstDataSetD<UCName##Traits, D> get_child_##lcname##_data_set_##D##d( \
      std::string name) const {                                          \
    return get_child_data_set<UCName##Traits, D>(name);                  \
  }

#define RMF_HDF5_DATA_SET_CONST_METHODS(lcname, UCName, PassValue,             \
                                        ReturnValue, PassValues, ReturnValues) \
  RMF_HDF5_DATA_SET_CONST_METHODS_D(lcname, UCName, PassValue, ReturnValue,    \
                                    PassValues, ReturnValues, 1);              \
  RMF_HDF5_DATA_SET_CONST_METHODS_D(lcname, UCName, PassValue, ReturnValue,    \
                                    PassValues, ReturnValues, 2);              \
  RMF_HDF5_DATA_SET_CONST_METHODS_D(lcname, UCName, PassValue, ReturnValue,    \
                                    PassValues, ReturnValues, 3)

    /** \name Untemplated methods
        When using Python, you must call the non-templated methods listed
        below.
        @{
     */
    RMF_HDF5_FOREACH_TYPE(RMF_HDF5_DATA_SET_CONST_METHODS);
    /** @} */

    unsigned int get_number_of_children() const;
    std::string get_child_name(unsigned int i) const;
    bool get_has_child(std::string name) const;
    bool get_child_is_group(unsigned int i) const;
    bool get_child_is_data_set(unsigned int i) const;
    ConstGroup get_child_group(unsigned int i) const;

    //! Get the child group with the given name, without checks.
    /** Verify that the group exists using get_has_child()
        and that it's a group using get_child_is_group(). */
    ConstGroup get_child_group(std::string name) const;

    //! Return true if the named child is a group, without checks.
    /** Verify that the child exists using get_has_child(). */
    bool get_child_is_group(std::string name) const;
  };

  } /* namespace HDF5 */
} /* namespace RMF */

RMF_DISABLE_WARNINGS

#endif /* RMF_HDF5_CONST_GROUP_H */
