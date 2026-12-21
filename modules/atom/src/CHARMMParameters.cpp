/**
 * \file CHARMMParameters.cpp \brief access to CHARMMParameters
 *  force field parameters.
 *
 * Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */
#include <IMP/atom/CHARMMParameters.h>
#include <IMP/atom/CHARMMAtom.h>
#include <IMP/atom/charmm_segment_topology.h>
#include <IMP/atom/angle_decorators.h>
#include <IMP/constants.h>
#include <IMP/atom/internal/charmm_helpers.h>
#include <IMP/log_macros.h>
#include <boost/algorithm/string.hpp>
#include <boost/assign.hpp>
#include <boost/version.hpp>
#include <boost/unordered_map.hpp>
#include <istream>
#include <map>

IMPATOM_BEGIN_NAMESPACE

namespace {
// Report any error reading from the stream. Running out of input sets both
// eofbit and failbit, but is not an error.
void check_stream_read(const std::istream &in, const TextInput &input_file) {
  if (in.bad() || (in.fail() && !in.eof())) {
    IMP_THROW("Error reading from " << input_file.get_name(), IOException);
  }
}

CHARMMResidueTopologyBase *get_residue(
    Pointer<CHARMMIdealResidueTopology> &residue,
    Pointer<CHARMMPatch> &patch) {
  if (residue) {
    return residue;
  } else {
    return patch;
  }
}

// Map CHARMM HSD residue type to PDB HIS
std::string get_residue_name(std::string residue_name,
                             bool translate_names_to_pdb) {
  if (translate_names_to_pdb && residue_name == "HSD") {
    return "HIS";
  } else {
    return residue_name;
  }
}

#define IMP_GAN_INSERT(res, atoms)                     \
  {                                                    \
    ResidueMap tmp = boost::assign::map_list_of atoms; \
    map[res] = tmp;                                    \
  }

std::string get_atom_name(std::string atom_name,
                          CHARMMResidueTopologyBase *residue,
                          bool translate_names_to_pdb) {
  if (!translate_names_to_pdb) {
    return atom_name;
  }
  typedef std::map<std::string, std::string> ResidueMap;
  typedef std::map<std::string, ResidueMap> ResiduesMap;
  static ResiduesMap map;
  static bool map_init = false;
  // Initialize map on first call
  if (!map_init) {
    map_init = true;
    // certain boost/compiler combinations are not happy with straight-forward
    // initialization. The problem is hard to consistently replicate.
    IMP_GAN_INSERT("ALA", ("HN", "H"));
    IMP_GAN_INSERT("ARG", ("HN", "H")("HB1", "HB2")("HB2", "HB3")("HD1", "HD2")(
                              "HD2", "HD3")("HG1", "HG2")("HG2", "HG3"));
    IMP_GAN_INSERT("ASN", ("HN", "H")("HB1", "HB2")("HB2", "HB3"));
    map["ASP"] = map["ASN"];
    IMP_GAN_INSERT("CYS", ("HN", "H")("HB1", "HB2")("HB2", "HB3")("HG1", "HG"));
    IMP_GAN_INSERT("GLU", ("HN", "H")("HB1", "HB2")("HB2", "HB3")("HG1", "HG2")(
                              "HG2", "HG3"));
    map["GLN"] = map["GLU"];
    IMP_GAN_INSERT("GLY", ("HN", "H")("HA1", "HA2")("HA2", "HA3"));
    IMP_GAN_INSERT("ILE",
                   ("HN", "H")("CD", "CD1")("HG11", "HG12")("HG12", "HG13")(
                       "HD1", "HD11")("HD2", "HD12")("HD3", "HD13"));
    IMP_GAN_INSERT("LEU", ("HN", "H")("HB1", "HB2")("HB2", "HB3")("CD1", "CD2")(
                              "CD2", "CD1")("HD11", "HD21")("HD12", "HD22")(
                              "HD13", "HD23")("HD21", "HD11")("HD22", "HD12")(
                              "HD23", "HD13"));
    IMP_GAN_INSERT("LYS", ("HN", "H")("HB1", "HB2")("HB2", "HB3")("HG1", "HG2")(
                              "HG2", "HG3")("HD1", "HD2")("HD2", "HD3")(
                              "HE1", "HE2")("HE2", "HE3"));
    IMP_GAN_INSERT("MET", ("HN", "H")("HB1", "HB2")("HB2", "HB3")("HG1", "HG2")(
                              "HG2", "HG3"));
    IMP_GAN_INSERT("PRO", ("HB1", "HB2")("HB2", "HB3")("HG1", "HG2")(
                              "HG2", "HG3")("HD1", "HD2")("HD2", "HD3"));
    IMP_GAN_INSERT("SER", ("HN", "H")("HG1", "HG")("HB1", "HB2")("HB2", "HB3"));
    IMP_GAN_INSERT("VAL", ("HN", "H"));
    map["THR"] = map["VAL"];
    IMP_GAN_INSERT("PHE", ("HN", "H")("HB1", "HB2")("HB2", "HB3"));
    map["TRP"] = map["TYR"] = map["HIS"] = map["PHE"];
    IMP_GAN_INSERT("TIP3", ("OH2", "O"));
    IMP_GAN_INSERT("CAL", ("CAL", "CA"));
    IMP_GAN_INSERT("ALA", ("HN", "H"));
    IMP_GAN_INSERT("NTER", ("HT1", "H")("HT2", "H2")("HT3", "H3"));
    IMP_GAN_INSERT("CTER", ("OT1", "O")("OT2", "OXT"));
    IMP_GAN_INSERT("GLYP", ("HT1", "H")("HT2", "H2")("HT3", "H3")("HA1", "HA2")(
                               "HA2", "HA3"));
    IMP_GAN_INSERT("PROP",
                   ("HN1", "H1")("HN2", "H2")("HD1", "HD2")("HD2", "HD3"));
    IMP_GAN_INSERT("DISU", ("1HB1", "1HB2")("1HB2", "1HB3")("2HB1", "2HB2")(
                               "2HB2", "2HB3")("1HG1", "1HG")("2HG1", "2HG"));
  }

  // Look up residue type
  ResiduesMap::iterator resit = map.find(residue->get_type());
  if (resit != map.end()) {
    // Look up atom name
    ResidueMap::iterator atit = resit->second.find(atom_name);
    if (atit != resit->second.end()) {
      return atit->second;
    }
  }
  return atom_name;
}
template <class It>
Strings get_atom_names(It first, It last, CHARMMResidueTopologyBase *residue,
                       bool translate_names_to_pdb) {
  Strings ret;
  for (It str = first; str != last; ++str) {
    ret.push_back(get_atom_name(*str, residue, translate_names_to_pdb));
  }
  return ret;
}

bool excess_patch_bond(const Strings &atom_names,
                       const CHARMMResidueTopologyBase *residue,
                       bool translate_names_to_pdb) {
  if (translate_names_to_pdb) {
    std::string restyp = residue->get_type();
    if (restyp == "NTER" || restyp == "GLYP") {
      return atom_names[0] == "H" || atom_names[1] == "H";
    } else if (restyp == "CTER") {
      return atom_names[0] == "O" || atom_names[1] == "O";
    }
  }
  return false;
}

bool excess_patch_removal(const std::string &atom_name,
                          const CHARMMPatch *patch,
                          bool translate_names_to_pdb) {
  if (translate_names_to_pdb) {
    std::string restyp = patch->get_type();
    if (restyp == "NTER" || restyp == "GLYP") {
      return atom_name == "HN";
    } else if (restyp == "CTER") {
      return atom_name == "O";
    }
  }
  return false;
}

// Split a topology file line into fields, ignoring any trailing comment
Strings split_line(const std::string &line) {
  std::string no_comment = line.substr(0, line.find('!'));
  boost::trim(no_comment);
  Strings split_results;
  boost::split(split_results, no_comment, boost::is_any_of(" \t"),
               boost::token_compress_on);
  return split_results;
}

// Check that a line contains a keyword followed by groups of num fields
void check_field_groups(const Strings &fields, unsigned int num,
                        const std::string &line) {
  if ((fields.size() - 1) % num != 0) {
    IMP_THROW("Expected fields in groups of " << num << " in line: " << line,
              ValueException);
  }
}

void parse_dele_line(std::string line, CHARMMPatch *patch,
                     bool translate_names_to_pdb) {
  Strings split_results = split_line(line);
  if (split_results.size() < 3) return;

  // Only DELE ATOM supported for now
  if (split_results[1] == "ATOM") {
    for (unsigned int i = 2; i < split_results.size(); ++i) {
      std::string atom_name =
          get_atom_name(split_results[i], patch, translate_names_to_pdb);
      if (!excess_patch_removal(atom_name, patch, translate_names_to_pdb)) {
        patch->add_removed_atom(atom_name);
      }
    }
  }
}

void parse_angle_line(std::string line, CHARMMResidueTopologyBase *residue,
                      bool translate_names_to_pdb) {
  Strings split_results = split_line(line);
  check_field_groups(split_results, 3, line);

  for (unsigned int i = 1; i < split_results.size(); i += 3) {
    residue->add_angle(get_atom_names(split_results.begin() + i,
                                      split_results.begin() + i + 3, residue,
                                      translate_names_to_pdb));
  }
}

void parse_dihedral_line(std::string line, CHARMMResidueTopologyBase *residue,
                         bool translate_names_to_pdb) {
  Strings split_results = split_line(line);
  check_field_groups(split_results, 4, line);

  for (unsigned int i = 1; i < split_results.size(); i += 4) {
    residue->add_dihedral(get_atom_names(split_results.begin() + i,
                                         split_results.begin() + i + 4, residue,
                                         translate_names_to_pdb));
  }
}

void parse_improper_line(std::string line, CHARMMResidueTopologyBase *residue,
                         bool translate_names_to_pdb) {
  Strings split_results = split_line(line);
  check_field_groups(split_results, 4, line);

  for (unsigned int i = 1; i < split_results.size(); i += 4) {
    residue->add_improper(get_atom_names(split_results.begin() + i,
                                         split_results.begin() + i + 4, residue,
                                         translate_names_to_pdb));
  }
}

void parse_internal_coordinate_line(std::string line,
                                    CHARMMResidueTopologyBase *residue,
                                    bool translate_names_to_pdb) {
  Vector<std::string> split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 10) return;  // IC line has at least 10 fields

  Strings atom_names =
      get_atom_names(split_results.begin() + 1, split_results.begin() + 5,
                     residue, translate_names_to_pdb);
  // Improper IC entries have a leading * on the third atom name
  bool improper = false;
  if (atom_names[2][0] == '*') {
    improper = true;
    atom_names[2] = atom_names[2].substr(1);
  }
  CHARMMInternalCoordinate ic(
      atom_names, atof(split_results[5].c_str()),
      atof(split_results[6].c_str()), atof(split_results[7].c_str()),
      atof(split_results[8].c_str()), atof(split_results[9].c_str()), improper);
  residue->add_internal_coordinate(ic);
}

void parse_mass_line(std::string line,
                     std::map<std::string, Element> &elements) {
  Vector<std::string> split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 5) return;  // MASS line has at least 5 fields

  Element e = get_element_table().get_element(split_results[4]);
  if (e != UNKNOWN_ELEMENT) {
    elements[split_results[2]] = e;
  }
}

Element get_element_for_type(std::string name,
                             const std::map<std::string, Element> &elements) {
  if (elements.find(name) == elements.end()) {
    return UNKNOWN_ELEMENT;
  } else {
    return elements.find(name)->second;
  }
}

void parse_patch_line(std::string line, std::string &first, std::string &last,
                      bool translate_names_to_pdb) {
  const std::string FIRST = "FIRS";
  const std::string LAST = "LAST";

  Strings split_results = split_line(line);
  check_field_groups(split_results, 2, line);
  for (unsigned int i = 1; i < split_results.size(); i += 2) {
    if (split_results[i].substr(0, FIRST.length()) == FIRST) {
      first = split_results[i + 1];
      if (first == "NONE") {
        first = "";
      } else {
        first = get_residue_name(first, translate_names_to_pdb);
      }
    } else if (split_results[i].substr(0, LAST.length()) == LAST) {
      last = split_results[i + 1];
      if (last == "NONE") {
        last = "";
      } else {
        last = get_residue_name(last, translate_names_to_pdb);
      }
    }
  }
}

typedef std::map<Particle *, Vector<IMP::atom::Bond>> BondMap;

// Build a simple mapping from Particles to bonds that connect them.
// Note
// that we cannot use the existing such mapping (the bond graph) in the
// Bonded particles, since bonds may be a subset of all bonds.
void make_bond_map(const Particles &bonds, BondMap &particle_bonds) {
  for (Particles::const_iterator it = bonds.begin(); it != bonds.end();
       ++it) {
    IMP::atom::Bond bd = IMP::atom::Bond(*it);
    Particle *p1 = bd.get_bonded(0).get_particle();
    Particle *p2 = bd.get_bonded(1).get_particle();
    particle_bonds[p1].push_back(bd);
    particle_bonds[p2].push_back(bd);
  }
}

Particle *get_other_end_of_bond(Particle *p, Bond bd) {
  Particle *p1 = bd.get_bonded(0).get_particle();
  Particle *p2 = bd.get_bonded(1).get_particle();
  return p1 == p ? p2 : p1;
}
}

CHARMMParameters::CHARMMParameters(TextInput top_file,
                                   TextInput par_file,
                                   bool translate_names_to_pdb) {
  // Parameter objects are not designed to be added into other containers
  set_was_used(true);
  read_topology_file(top_file, translate_names_to_pdb);

  if (par_file != TextInput()) {
    read_parameter_file(par_file);
  }
}

void CHARMMParameters::read_topology_file(TextInput input_file,
                                          bool translate_names_to_pdb) {
  IMP_OBJECT_LOG;
  const String MASS_LINE = "MASS";
  const String DEFA_LINE = "DEFA";
  const String PATC_LINE = "PATC";
  const String RESI_LINE = "RESI";
  const String PRES_LINE = "PRES";
  const String ATOM_LINE = "ATOM";
  const String DELE_LINE = "DELE";
  const String BOND_LINE = "BOND";
  const String BOND_LINE2 = "DOUBLE";
  const String ANGLE_LINE = "ANGL";
  const String ANGLE_LINE2 = "THET";
  const String DIHEDRAL_LINE = "DIHE";
  const String DIHEDRAL_LINE2 = "PHI";
  const String IMPROPER_LINE = "IMPR";
  const String IMPROPER_LINE2 = "IMPH";
  const String IC_LINE = "IC";
  const String IC_LINE2 = "BILD";
  std::string first_patch = "", last_patch = "";
  Pointer<CHARMMIdealResidueTopology> residue;
  Pointer<CHARMMPatch> patch;

  ResidueType curr_res_type;
  std::istream &in = input_file.get_stream();
  String line;
  while (std::getline(in, line)) {
    boost::trim(line);  // remove all spaces
                        // skip comments or empty lines
    if (line[0] == '!' || line[0] == '*' || line.length() == 0) continue;

    // read residue line
    if (line.substr(0, RESI_LINE.length()) == RESI_LINE) {
      if (residue) {
        add_residue_topology(residue.release());
      } else if (patch) {
        add_patch(patch.release());
      }
      curr_res_type = parse_residue_line(line, translate_names_to_pdb);
      ResidueType rt(curr_res_type.get_string());
      residue = new CHARMMIdealResidueTopology(rt);
      residue->set_default_first_patch(first_patch);
      residue->set_default_last_patch(last_patch);

      // handle patch residues
    } else if (line.substr(0, PRES_LINE.length()) == PRES_LINE) {
      if (residue) {
        add_residue_topology(residue.release());
      } else if (patch) {
        add_patch(patch.release());
      }
      Strings split_results;
      boost::split(split_results, line, boost::is_any_of(" \t"),
                   boost::token_compress_on);
      if (split_results.size() < 3) {
        IMP_THROW("Invalid PRES line: " << line, ValueException);
      }
      patch = new CHARMMPatch(
          get_residue_name(split_results[1], translate_names_to_pdb));

      // handle MASS line
    } else if (line.substr(0, MASS_LINE.length()) == MASS_LINE) {
      parse_mass_line(line, atom_type_to_element_);

      // handle DEFA line
    } else if (line.substr(0, DEFA_LINE.length()) == DEFA_LINE) {
      parse_patch_line(line, first_patch, last_patch, translate_names_to_pdb);

      // handle PATC line
    } else if (line.substr(0, PATC_LINE.length()) == PATC_LINE && residue) {
      std::string first = residue->get_default_first_patch();
      std::string last = residue->get_default_last_patch();
      parse_patch_line(line, first, last, translate_names_to_pdb);
      residue->set_default_first_patch(first);
      residue->set_default_last_patch(last);

      // read DELE line
    } else if (line.substr(0, DELE_LINE.length()) == DELE_LINE && patch) {
      parse_dele_line(line, patch, translate_names_to_pdb);

      // read atom line
    } else if (line.substr(0, ATOM_LINE.length()) == ATOM_LINE &&
               (residue || patch)) {
      parse_atom_line(line, curr_res_type, get_residue(residue, patch),
                      translate_names_to_pdb);

      // read bond line
    } else if ((line.substr(0, BOND_LINE.length()) == BOND_LINE ||
                line.substr(0, BOND_LINE2.length()) == BOND_LINE2) &&
               (residue || patch)) {
      parse_bond_line(line, curr_res_type, get_residue(residue, patch),
                      translate_names_to_pdb);

      // read angle line
    } else if ((line.substr(0, ANGLE_LINE.length()) == ANGLE_LINE ||
                line.substr(0, ANGLE_LINE2.length()) == ANGLE_LINE2) &&
               (residue || patch)) {
      parse_angle_line(line, get_residue(residue, patch),
                       translate_names_to_pdb);
      // read dihedral line
    } else if ((line.substr(0, DIHEDRAL_LINE.length()) == DIHEDRAL_LINE ||
                line.substr(0, DIHEDRAL_LINE2.length()) == DIHEDRAL_LINE2) &&
               (residue || patch)) {
      parse_dihedral_line(line, get_residue(residue, patch),
                          translate_names_to_pdb);
      // read improper line
    } else if ((line.substr(0, IMPROPER_LINE.length()) == IMPROPER_LINE ||
                line.substr(0, IMPROPER_LINE2.length()) == IMPROPER_LINE2) &&
               (residue || patch)) {
      parse_improper_line(line, get_residue(residue, patch),
                          translate_names_to_pdb);
      // read internal coordinate line
    } else if ((line.substr(0, IC_LINE.length()) == IC_LINE ||
                line.substr(0, IC_LINE2.length()) == IC_LINE2) &&
               (residue || patch)) {
      parse_internal_coordinate_line(line, get_residue(residue, patch),
                                     translate_names_to_pdb);
    }
  }
  check_stream_read(in, input_file);
  if (residue) {
    add_residue_topology(residue);
  } else if (patch) {
    add_patch(patch);
  }
}

ResidueType CHARMMParameters::parse_residue_line(const String &line,
                                                 bool translate_names_to_pdb) {
  Strings split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 3) {
    IMP_THROW("Invalid RESI line: " << line, ValueException);
  }
  String curr_residue =
      get_residue_name(split_results[1], translate_names_to_pdb);
  if (ResidueType::get_key_exists(curr_residue)) {
    return ResidueType(curr_residue);
  } else {
    // assume CHARMM is correct
    return ResidueType(ResidueType::add_key(curr_residue));
  }
}

void CHARMMParameters::parse_atom_line(const String &line,
                                       ResidueType curr_res_type,
                                       CHARMMResidueTopologyBase *residue,
                                       bool translate_names_to_pdb) {
  Strings split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 4) return;  // ATOM line has at least 4 fields

  CHARMMAtomTopology atom(
      get_atom_name(split_results[1], residue, translate_names_to_pdb));
  atom.set_charmm_type(split_results[2]);
  atom.set_charge(atof(split_results[3].c_str()));
  residue->add_atom(atom);

  // Patches do not belong to any single residue type, so AtomTypes for
  // their atoms are only created when the patch is applied
  if (CHARMMPatch *patch = dynamic_cast<CHARMMPatch *>(residue)) {
    patch->set_atom_element(
        atom.get_name(),
        get_element_for_type(split_results[2], atom_type_to_element_));
    return;
  }

  AtomType imp_atom_type;
  std::string imp_atom_name = atom.get_name();
  // really need Residue.get_is_protein() and friends here
  if (curr_res_type.get_index() >= HOH.get_index()) {
    imp_atom_name = "HET:" + imp_atom_name;
  }
  if (AtomType::get_key_exists(imp_atom_name)) {
    imp_atom_type = AtomType(imp_atom_name);
  } else {
    imp_atom_type = add_atom_type(
        imp_atom_name,
        get_element_for_type(split_results[2], atom_type_to_element_));
  }
  // save in map
  if (atom_res_type_2_force_field_atom_type_.find(curr_res_type) ==
      atom_res_type_2_force_field_atom_type_.end()) {
    atom_res_type_2_force_field_atom_type_[curr_res_type] = AtomTypeMap();
  }
  atom_res_type_2_force_field_atom_type_[curr_res_type].insert(std::make_pair(
      imp_atom_type,
      std::make_pair(atom.get_charmm_type(), atom.get_charge())));
}

void CHARMMParameters::parse_bond_line(const String &line,
                                       ResidueType curr_res_type,
                                       CHARMMResidueTopologyBase *residue,
                                       bool translate_names_to_pdb) {
  Strings split_results = split_line(line);
  check_field_groups(split_results, 2, line);

  // Patches do not belong to any single residue type, so their bonds should
  // only be added to the patch itself
  bool is_patch = dynamic_cast<CHARMMPatch *>(residue) != nullptr;
  Vector<Bond> bonds;
  for (unsigned int i = 1; i < split_results.size(); i += 2) {
    Strings atom_names =
        get_atom_names(split_results.begin() + i, split_results.begin() + i + 2,
                       residue, translate_names_to_pdb);
    if (excess_patch_bond(atom_names, residue, translate_names_to_pdb)) {
      continue;
    }
    residue->add_bond(atom_names);
    if (is_patch) continue;
    // + connects to the next residue
    if (atom_names[0][0] == '+' || atom_names[1][0] == '+') continue;
    // skip 2-residue patch bonds
    if (atom_names[0][0] == '1' || atom_names[0][0] == '2' ||
        atom_names[1][0] == '1' || atom_names[1][0] == '2') {
      continue;
    }
    // Ignore bonds to non-existent atoms
    if (AtomType::get_key_exists(atom_names[0]) &&
        AtomType::get_key_exists(atom_names[1])) {
      AtomType imp_atom_type1 = AtomType(atom_names[0]);
      AtomType imp_atom_type2 = AtomType(atom_names[1]);
      Bond bond(imp_atom_type1, imp_atom_type2);
      bonds.push_back(bond);
    }
  }

  if (is_patch) return;

  if (residue_bonds_.find(curr_res_type) == residue_bonds_.end()) {
    residue_bonds_[curr_res_type] = bonds;
  } else {
    residue_bonds_[curr_res_type].insert(residue_bonds_[curr_res_type].end(),
                                         bonds.begin(), bonds.end());
  }
}

void CHARMMParameters::parse_nonbonded_parameters_line(String line) {
  Strings split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 4)
    return;  // non-bonded line has at least 4 fields

  String charmm_atom_type = split_results[0];
  float epsilon = atof(split_results[2].c_str());
  float radius = atof(split_results[3].c_str());
  force_field_2_vdW_[charmm_atom_type] = std::make_pair(epsilon, radius);
}

void CHARMMParameters::parse_bonds_parameters_line(String line) {
  Strings split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 4) return;  // bonds line has at least 4 fields

  CHARMMBondParameters p;
  p.force_constant = atof(split_results[2].c_str());
  p.ideal = atof(split_results[3].c_str());
  bond_parameters_
      [internal::CHARMMBondNames(split_results[0], split_results[1])] = p;
}

void CHARMMParameters::parse_angles_parameters_line(String line) {
  Strings split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 5) return;  // angles line has at least 5 fields

  CHARMMBondParameters p;
  p.force_constant = atof(split_results[3].c_str());
  p.ideal = atof(split_results[4].c_str());
  angle_parameters_[internal::CHARMMAngleNames(
      split_results[0], split_results[1], split_results[2])] = p;
}

void CHARMMParameters::parse_dihedrals_parameters_line(
    String line, DihedralParameters &param) {
  Strings split_results;
  boost::split(split_results, line, boost::is_any_of(" \t"),
               boost::token_compress_on);
  if (split_results.size() < 7) return;  // dihedrals line has at least 7 fields

  CHARMMDihedralParameters p;
  p.force_constant = atof(split_results[4].c_str());
  p.multiplicity = atoi(split_results[5].c_str());
  p.ideal = atof(split_results[6].c_str());
  param.push_back(std::make_pair(
      internal::CHARMMDihedralNames(split_results[0], split_results[1],
                                    split_results[2], split_results[3]),
      p));
}

void CHARMMParameters::read_parameter_file(TextInput input_file) {
  IMP_OBJECT_LOG;
  const String BONDS_LINE = "BOND";
  const String ANGLES_LINE = "ANGL";
  const String ANGLES_LINE2 = "THETA";
  const String DIHEDRALS_LINE = "DIHE";
  const String DIHEDRALS_LINE2 = "PHI";
  const String IMPROPER_LINE = "IMPR";
  const String IMPROPER_LINE2 = "IMPHI";
  const String NONBONDED_LINE = "NONB";
  const String NONBONDED_LINE2 = "NBON";
  enum {
    NONE,
    BONDS,
    ANGLES,
    DIHEDRALS,
    IMPROPERS,
    NONBONDED
  } section = NONE;

  std::istream &in = input_file.get_stream();
  String line;
  while (std::getline(in, line)) {
    boost::trim(line);  // remove all spaces
                        // skip comments or empty lines
    if (line[0] == '!' || line[0] == '*' || line.length() == 0) continue;

    if (line.substr(0, NONBONDED_LINE.length()) == NONBONDED_LINE ||
        line.substr(0, NONBONDED_LINE2.length()) == NONBONDED_LINE2) {
      section = NONBONDED;
      std::getline(in, line);  // remove second line of NONBONDED
    } else if (line.substr(0, BONDS_LINE.length()) == BONDS_LINE) {
      section = BONDS;
    } else if (line.substr(0, ANGLES_LINE.length()) == ANGLES_LINE ||
               line.substr(0, ANGLES_LINE2.length()) == ANGLES_LINE2) {
      section = ANGLES;
    } else if (line.substr(0, DIHEDRALS_LINE.length()) == DIHEDRALS_LINE ||
               line.substr(0, DIHEDRALS_LINE2.length()) == DIHEDRALS_LINE2) {
      section = DIHEDRALS;
    } else if (line.substr(0, IMPROPER_LINE.length()) == IMPROPER_LINE ||
               line.substr(0, IMPROPER_LINE2.length()) == IMPROPER_LINE2) {
      section = IMPROPERS;
    } else if (line.substr(0, 5) == "HBOND" || line.substr(0, 5) == "NBFIX") {
      section = NONE;
    } else if (line.substr(0, 3) == "END") {
      break;
    } else {
      switch (section) {
        case BONDS:
          parse_bonds_parameters_line(line);
          break;
        case ANGLES:
          parse_angles_parameters_line(line);
          break;
        case DIHEDRALS:
          parse_dihedrals_parameters_line(line, dihedral_parameters_);
          break;
        case IMPROPERS:
          parse_dihedrals_parameters_line(line, improper_parameters_);
          break;
        case NONBONDED:
          parse_nonbonded_parameters_line(line);
          break;
        default:
          break;
      }
    }
  }
  check_stream_read(in, input_file);
  if (force_field_2_vdW_.size() == 0) {
    IMP_FAILURE("NONBONDED params not found in CHARMM parameter file");
  }
}

String CHARMMParameters::get_force_field_atom_type(Atom atom) const {
  IMP_OBJECT_LOG;
  // Override base class to use CHARMMAtom decorator
  static String empty_atom_type;
  if (CHARMMAtom::get_is_setup(atom)) {
    return CHARMMAtom(atom).get_charmm_type();
  } else {
    IMP_WARN_ONCE(atom.get_atom_type().get_string(),
                  "Atom " << atom << " does not have a known CHARMM type"
                  << std::endl, warn_context_);
    return empty_atom_type;
  }
}

namespace {
  class TopologyInserter {
    CHARMMTopology *topology_;
    const CHARMMParameters *params_;
    WarningContext warn_context_;
  public:
    TopologyInserter(CHARMMTopology *topology, const CHARMMParameters *params,
                     WarningContext warn_context)
               : topology_(topology), params_(params),
                 warn_context_(warn_context) {}
  
    void operator()(Hierarchies residues) {
      IMP_NEW(CHARMMSegmentTopology, segment, ());
      for (Hierarchies::iterator resit = residues.begin();
           resit != residues.end(); ++resit) {
        ResidueType restyp = Residue(*resit).get_residue_type();
        try {
          IMP_NEW(CHARMMResidueTopology, residue,
                  (params_->get_residue_topology(restyp)));
          segment->add_residue(residue);
        }
        catch (const ValueException &) {
          // If residue type is unknown, add empty topology for this residue
          IMP_WARN_ONCE(
              restyp.get_string(),
              "Residue type " << restyp << " was not found in "
              "topology library; using empty topology for this residue"
              << std::endl,
              warn_context_);
          IMP_NEW(CHARMMResidueTopology, residue, (restyp));
          segment->add_residue(residue);
        }
      }
      topology_->add_segment(segment);
    }
  };
}

CHARMMTopology *CHARMMParameters::create_topology(Hierarchy hierarchy) const {
  IMP_OBJECT_LOG;
  IMP_NEW(CHARMMTopology, topology, (this));

  TopologyInserter ins(topology, this, warn_context_);
  internal::visit_connected_chains(hierarchy, ins);
  // keep clang happy
  bool dumped = false;
  IMP_IF_LOG(VERBOSE) {
    dumped = true;
    warn_context_.dump_warnings();
  }
  if (!dumped) {
    warn_context_.clear_warnings();
  }
  // Topology objects are not designed to be added into other containers
  topology->set_was_used(true);
  return topology.release();
}

Vector<std::pair<internal::CHARMMDihedralNames,
                       CHARMMDihedralParameters>>::const_iterator
CHARMMParameters::find_dihedral(DihedralParameters::const_iterator begin,
                                DihedralParameters::const_iterator end,
                                const internal::CHARMMDihedralNames &dihedral,
                                bool allow_wildcards) const {
  IMP_OBJECT_LOG;
  DihedralParameters::const_iterator best = end;
  int best_match = internal::CHARMMDihedralNames::MISMATCH;
  for (DihedralParameters::const_iterator it = begin; it != end; ++it) {
    int match = it->first.match(dihedral, allow_wildcards);
    if (match < best_match) {
      best_match = match;
      best = it;
      if (match == 0) break;
    }
  }
  return best;
}

CHARMMDihedralParametersList CHARMMParameters::find_dihedral_parameters(
    const internal::CHARMMDihedralNames &types) const {
  CHARMMDihedralParametersList param;
  // Look for matches without wildcards
  DihedralParameters::const_iterator match = find_dihedral(
      dihedral_parameters_.begin(), dihedral_parameters_.end(), types, false);
  if (match != dihedral_parameters_.end()) {
    param.push_back(match->second);
    while ((match = find_dihedral(match + 1, dihedral_parameters_.end(),
                                  match->first, false)) !=
           dihedral_parameters_.end()) {
      param.push_back(match->second);
    }
  } else {
    // If no matches, try again with wildcards
    match = find_dihedral(dihedral_parameters_.begin(),
                          dihedral_parameters_.end(), types, true);
    if (match != dihedral_parameters_.end()) {
      param.push_back(match->second);
      while ((match = find_dihedral(match + 1, dihedral_parameters_.end(),
                                    match->first, true)) !=
             dihedral_parameters_.end()) {
        param.push_back(match->second);
      }
    }
  }
  return param;
}

CHARMMDihedralParametersList CHARMMParameters::get_dihedral_parameters(
    std::string type1, std::string type2, std::string type3,
    std::string type4) const {
  std::array<std::string, 4> key = {{type1, type2, type3, type4}};
  std::array<std::string, 4> reverse_key = {{type4, type3, type2, type1}};
  if (reverse_key < key) {
    key = reverse_key;
  }
  auto it = dihedral_parameters_cache_.find(key);
  if (it == dihedral_parameters_cache_.end()) {
    it = dihedral_parameters_cache_
             .insert(std::make_pair(
                 key, find_dihedral_parameters(internal::CHARMMDihedralNames(
                          type1, type2, type3, type4))))
             .first;
  }
  if (it->second.size() == 0) {
    IMP_THROW("No CHARMM parameters found for dihedral "
                  << type1 << "-" << type2 << "-" << type3 << "-" << type4,
              IndexException);
  }
  return it->second;
}

Particles CHARMMParameters::create_angles(Particles bonds) const {
  IMP_OBJECT_LOG;
  Particles ps;
  BondMap particle_bonds;
  make_bond_map(bonds, particle_bonds);

  // Iterate over all bonds
  for (Particles::const_iterator bit1 = bonds.begin();
       bit1 != bonds.end(); ++bit1) {
    IMP::atom::Bond bd = IMP::atom::Bond(*bit1);
    Particle *p2 = bd.get_bonded(0).get_particle();
    Particle *p3 = bd.get_bonded(1).get_particle();

    // Extend along each adjoining p2 bond to get candidate p1-p2-p3 angles
    for (Vector<IMP::atom::Bond>::const_iterator bit2 =
             particle_bonds[p2].begin();
         bit2 != particle_bonds[p2].end(); ++bit2) {
      Particle *p1 = get_other_end_of_bond(p2, *bit2);
      // Avoid making angles where p1 == p3, and avoid double-counting
      if (p3 > p1) {
        add_angle(p1, p2, p3, ps);
      }
    }
    // Do the same for p2-p3-p4 angles
    for (Vector<IMP::atom::Bond>::const_iterator bit2 =
             particle_bonds[p3].begin();
         bit2 != particle_bonds[p3].end(); ++bit2) {
      Particle *p4 = get_other_end_of_bond(p3, *bit2);
      if (p4 < p2) {
        add_angle(p2, p3, p4, ps);
      }
    }
  }
  return ps;
}

void CHARMMParameters::add_angle(Particle *p1, Particle *p2,
                                 Particle *p3,
                                 Particles &ps) const {
  IMP_OBJECT_LOG;
  Angle ad = Angle::setup_particle(new Particle(p1->get_model()),
                                   core::XYZ(p1), core::XYZ(p2), core::XYZ(p3));
  if (CHARMMAtom::get_is_setup(p1) && CHARMMAtom::get_is_setup(p2)
      && CHARMMAtom::get_is_setup(p3)) {
    try {
      const CHARMMBondParameters &p = get_angle_parameters(
          CHARMMAtom(p1).get_charmm_type(), CHARMMAtom(p2).get_charmm_type(),
          CHARMMAtom(p3).get_charmm_type());
      ad.set_ideal(p.ideal / 180.0 * PI);
      ad.set_stiffness(std::sqrt(p.force_constant * 2.0));
    }
    catch (const IndexException &e) {
      // If no parameters, warn only
      IMP_WARN(e.what());
    }
  } else {
    IMP_WARN("Missing CHARMM atom types for angle between "
            << p1->get_name() << ", " << p2->get_name() << " and "
            << p3->get_name() << std::endl);
  }
  ps.push_back(ad);
}

Particles CHARMMParameters::create_dihedrals(Particles bonds) const {
  IMP_OBJECT_LOG;
  Particles ps;
  BondMap particle_bonds;
  make_bond_map(bonds, particle_bonds);

  // Iterate over all bonds
  for (Particles::const_iterator bit1 = bonds.begin();
       bit1 != bonds.end(); ++bit1) {
    IMP::atom::Bond bd = IMP::atom::Bond(*bit1);
    Particle *p2 = bd.get_bonded(0).get_particle();
    Particle *p3 = bd.get_bonded(1).get_particle();

    // Extend along each bond from p2 and p3 to get candidate
    // p1-p2-p3-p4 dihedrals
    for (Vector<IMP::atom::Bond>::const_iterator bit2 =
             particle_bonds[p2].begin();
         bit2 != particle_bonds[p2].end(); ++bit2) {
      Particle *p1 = get_other_end_of_bond(p2, *bit2);

      if (p1 != p3) {
        for (Vector<IMP::atom::Bond>::const_iterator bit3 =
                 particle_bonds[p3].begin();
             bit3 != particle_bonds[p3].end(); ++bit3) {
          Particle *p4 = get_other_end_of_bond(p3, *bit3);

          // Avoid generating dihedrals for three-membered rings
          if (p1 != p4 && p2 != p4) {
            internal::add_dihedral_to_list(this, p1, p2, p3, p4, ps);
          }
        }
      }
    }
  }
  return ps;
}

namespace {
Pointer<CHARMMParameters> heavy_atom_CHARMM_parameters;
Pointer<CHARMMParameters> all_atom_CHARMM_parameters;
}

CHARMMParameters *get_heavy_atom_CHARMM_parameters() {
  if (!heavy_atom_CHARMM_parameters) {
    heavy_atom_CHARMM_parameters = new CHARMMParameters(
        get_data_path("top_heav.lib"), get_data_path("par.lib"));
    heavy_atom_CHARMM_parameters->set_log_level(SILENT);
  }
  return heavy_atom_CHARMM_parameters;
}

CHARMMParameters *get_all_atom_CHARMM_parameters() {
  if (!all_atom_CHARMM_parameters) {
    all_atom_CHARMM_parameters = new CHARMMParameters(get_data_path("top.lib"),
                                                      get_data_path("par.lib"));
    all_atom_CHARMM_parameters->set_log_level(SILENT);
  }
  return all_atom_CHARMM_parameters;
}

IMPATOM_END_NAMESPACE
