## Render a chemical structure described in CML (Chemical Markup Language).
#
# This ports the rendering algorithm based on the CDK (Chemistry Development
# Kit) base renderer. It uses PreFigure's own drawing primitives: a <molecule>
# element is rewritten into a <coordinates> element containing <line>,
# <polygon>, <path> and <label> elements, the same way <network> and <poset>
# build themselves out of ordinary graphical elements.
#
# Since we don't have a layout engine 2D coordinates are taken directly from
# CML's atom/@x2 and atom/@y2.

import lxml.etree as ET
import math
import logging
from pathlib import Path
try:
    import networkx as nx
except:
    from .compat import ErrorOnAccess
    nx = ErrorOnAccess("networkx")
from . import coordinates
from . import user_namespace as un

log = logging.getLogger('prefigure')

# Atom colors for the traditional Jmol/CPK-style coloring
ATOM_COLORS = {
    'H': '#bfbfbf', 'He': '#d9ffff', 'Li': '#cc80ff', 'Be': '#c2ff00',
    'B': '#ffb5b5', 'C': '#909090', 'N': '#3050f8', 'O': '#ff0d0d',
    'F': '#90e050', 'Ne': '#b3e3f5', 'Na': '#ab5cf2', 'Mg': '#8aff00',
    'Al': '#bfa6a6', 'Si': '#f0c8a0', 'P': '#ff8000', 'S': '#ffff30',
    'Cl': '#1ff01f', 'Ar': '#80d1e3', 'K': '#8f40d4', 'Ca': '#3dff00',
    'Sc': '#e6e6e6', 'Ti': '#bfc2c7', 'V': '#a6a6ab', 'Cr': '#8a99c7',
    'Mn': '#9c7ac7', 'Fe': '#e06633', 'Co': '#f090a0', 'Ni': '#50d050',
    'Cu': '#c88033', 'Zn': '#7d80b0', 'Ga': '#c28f8f', 'Ge': '#668f8f',
    'As': '#bd80e3', 'Se': '#ffa100', 'Br': '#a62929', 'Kr': '#5cb8d1',
    'Rb': '#702eb0', 'Sr': '#00ff00', 'Y': '#94ffff', 'Zr': '#94e0e0',
    'Nb': '#73c2c9', 'Mo': '#54b5b5', 'Tc': '#3b9e9e', 'Ru': '#248f8f',
    'Rh': '#0a7d8c', 'Pd': '#006985', 'Ag': '#c0c0c0', 'Cd': '#ffd98f',
    'In': '#a67573', 'Sn': '#668080', 'Sb': '#9e63b5', 'Te': '#d47a00',
    'I': '#940094', 'Xe': '#429eb0', 'Cs': '#57178f', 'Ba': '#00c900',
    'La': '#70d4ff', 'Ce': '#ffffc7', 'Pr': '#d9ffc7', 'Nd': '#c7ffc7',
    'Pm': '#a3ffc7', 'Sm': '#8fffc7', 'Eu': '#61ffc7', 'Gd': '#45ffc7',
    'Tb': '#30ffc7', 'Dy': '#1fffc7', 'Ho': '#00ff9c', 'Er': '#00e675',
    'Tm': '#00d452', 'Yb': '#00bf38', 'Lu': '#00ab24', 'Hf': '#4dc2ff',
    'Ta': '#4da6ff', 'W': '#2194d6', 'Re': '#267dab', 'Os': '#266696',
    'Ir': '#175487', 'Pt': '#d0d0e0', 'Au': '#ffd123', 'Hg': '#b8b8d0',
    'Tl': '#a6544d', 'Pb': '#575961', 'Bi': '#9e4fb5', 'Po': '#ab5c00',
    'At': '#754f45', 'Rn': '#428296', 'Fr': '#420066', 'Ra': '#007d00',
    'Ac': '#70abfa', 'Th': '#00baff', 'Pa': '#00a1ff', 'U': '#008fff',
    'Np': '#0080ff', 'Pu': '#006bff', 'Am': '#545cf2', 'Cm': '#785ce3',
    'Bk': '#8a4fe3', 'Cf': '#a136d4', 'Es': '#b31fd4', 'Fm': '#b31fba',
    'Md': '#b30da6', 'No': '#bd0d87', 'Lr': '#c70066', 'Rf': '#cc0059',
    'Db': '#d1004f', 'Sg': '#d90045', 'Bh': '#e00038', 'Hs': '#e6002e',
    'Mt': '#eb0026',
}
DEFAULT_ATOM_COLOR = '#000000'

def atom_color(symbol):
    return ATOM_COLORS.get(symbol, DEFAULT_ATOM_COLOR)

# Hydrogen counts are shown as a subscript using plain Unicode digits
# rather than markup -- currently simpler.
_SUBSCRIPT_DIGITS = str.maketrans('0123456789', '₀₁₂₃₄₅₆₇₈₉')

def _subscript(n):
    return str(n).translate(_SUBSCRIPT_DIGITS)

CML_ORDERS = {'S': 1, '1': 1, 'D': 2, '2': 2, 'T': 3, '3': 3,
              'Q': 4, '4': 4, 'A': 1}

# ------------------------------------------------------------------
# Namespace-agnostic helpers for reading CML.  CML content is always
# written in the "http://www.xml-cml.org/schema" namespace, but a user
# pasting a fragment into their own PreFigure source may or may not have
# bothered to declare it, so elements are matched by local name only.
# ------------------------------------------------------------------

def _local(tag):
    if not isinstance(tag, str):
        return None
    return tag.rsplit('}', 1)[-1]

def _children(element, name):
    return [child for child in element if _local(child.tag) == name]

def _child(element, name):
    found = _children(element, name)
    return found[0] if found else None

def _find_first(element, name):
    if _local(element.tag) == name:
        return element
    for child in element:
        found = _find_first(child, name)
        if found is not None:
            return found
    return None

def _find_all(element, name, acc=None):
    if acc is None:
        acc = []
    if _local(element.tag) == name:
        acc.append(element)
    for child in element:
        _find_all(child, name, acc)
    return acc

# Find the element that directly holds <atomArray>/<bondArray>, whether
# that's `element` itself, or a (possibly CML-namespaced) <molecule> --
# or <moleculeList>/<list> wrapping several -- nested somewhere inside it.
def _molecule_container(element):
    atom_arrays = _find_all(element, 'atomArray')
    if len(atom_arrays) == 0:
        return None
    if len(atom_arrays) > 1:
        log.warning('This CML content describes more than one molecule; '
                     'only the first will be rendered')
    return atom_arrays[0].getparent()

def _parse_xml_file(filename, diagram):
    path = Path(filename)
    external_root = diagram.get_external()
    if diagram.get_environment() == 'pretext':
        path = Path('data') / path
    elif external_root is not None:
        path = Path(external_root) / path
    try:
        tree = ET.parse(str(path))
    except OSError as error:
        log.error(f'Unable to read CML file "{filename}": {error}')
        return None
    except ET.XMLSyntaxError as error:
        log.error(f'CML file "{filename}" is not well-formed XML: {error}')
        return None
    return tree.getroot()

def _read_external_cml(filename, diagram):
    root = _parse_xml_file(filename, diagram)
    if root is None:
        return None
    return _molecule_container(root)

def _parse_molecule(container):
    atom_array = _child(container, 'atomArray')
    if atom_array is None:
        log.error('This CML content is missing an <atomArray>')
        return None, None

    atoms = {}
    for atom_el in _children(atom_array, 'atom'):
        aid = atom_el.get('id')
        if aid is None:
            log.error('A CML <atom> is missing its @id attribute')
            return None, None
        x, y = atom_el.get('x2'), atom_el.get('y2')
        if x is None or y is None:
            log.error(f'CML <atom id="{aid}"> needs @x2 and @y2 coordinates')
            return None, None
        try:
            x, y = float(x), float(y)
        except ValueError:
            log.error(f'CML <atom id="{aid}"> has non-numeric @x2/@y2')
            return None, None
        try:
            charge = int(float(atom_el.get('formalCharge', '0')))
        except ValueError:
            charge = 0
        try:
            hcount = int(float(atom_el.get('hydrogenCount', '0')))
        except ValueError:
            hcount = 0
        atoms[aid] = {
            'id': aid, 'x': x, 'y': y,
            'element': atom_el.get('elementType', 'C'),
            'charge': charge, 'hcount': hcount,
        }

    bonds = []
    bond_array = _child(container, 'bondArray')
    if bond_array is not None:
        for num, bond_el in enumerate(_children(bond_array, 'bond')):
            refs = (bond_el.get('atomRefs2') or '').split()
            if len(refs) != 2:
                log.error('A CML <bond> needs an @atomRefs2 attribute '
                          'naming two atoms')
                continue
            a1, a2 = refs
            if a1 not in atoms or a2 not in atoms:
                log.error('A CML <bond> has an @atomRefs2 referring to '
                          f'an unknown atom: "{bond_el.get("atomRefs2")}"')
                continue
            order = CML_ORDERS.get((bond_el.get('order') or 'S').strip().upper(), 1)
            stereo = None
            stereo_el = _child(bond_el, 'bondStereo')
            if stereo_el is not None and stereo_el.text is not None:
                stereo_text = stereo_el.text.strip().upper()
                if stereo_text == 'W':
                    stereo = 'wedge'
                elif stereo_text == 'H':
                    stereo = 'hash'
                elif stereo_text != '':
                    stereo = 'wavy'
            bonds.append({
                'id': bond_el.get('id', f'bond-{num}'),
                'a1': a1, 'a2': a2, 'order': order, 'stereo': stereo,
            })
    return atoms, bonds

# ------------------------------------------------------------------
# Ring perception.  CDK selects, for each ring bond, the "heaviest"
# SSSR ring through it (the one with the most double bonds) to decide
# where to draw a double bond's shorter inner line; see
# RingSetManipulator#getHeaviestRing and BasicBondGenerator#generate.
# Networkx's minimum_cycle_basis is used here as a practical stand-in for
# CDK's SSSR: both are minimum-weight cycle bases of the bond graph, so
# they agree on simple, fused and bridged ring systems alike.
# ------------------------------------------------------------------

def _find_rings(atoms, bonds):
    graph = nx.Graph()
    graph.add_nodes_from(atoms.keys())
    for bond in bonds:
        graph.add_edge(bond['a1'], bond['a2'])
    try:
        cycles = nx.minimum_cycle_basis(graph)
    except Exception as error:
        log.warning(f'Unable to determine this molecule\'s rings: {error}')
        cycles = []

    bond_order = {}
    for bond in bonds:
        bond_order[frozenset((bond['a1'], bond['a2']))] = bond['order']

    rings = []
    for cycle_nodes in cycles:
        node_set = set(cycle_nodes)
        ring_bonds = {frozenset((bond['a1'], bond['a2'])) for bond in bonds
                      if bond['a1'] in node_set and bond['a2'] in node_set}
        if len(ring_bonds) < 3:
            continue
        rings.append({
            'bonds': ring_bonds,
            'atom_count': len(node_set),
            'center': (sum(atoms[a]['x'] for a in node_set) / len(node_set),
                       sum(atoms[a]['y'] for a in node_set) / len(node_set)),
            'order_sum': sum(bond_order[key] for key in ring_bonds),
        })
    return rings

def _heaviest_rings(bonds, rings):
    heaviest = {}
    for bond in bonds:
        key = frozenset((bond['a1'], bond['a2']))
        best = None
        for ring in rings:
            if key in ring['bonds'] and (best is None or
                                          ring['order_sum'] > best['order_sum']):
                best = ring
        heaviest[key] = best
    return heaviest

# ------------------------------------------------------------------
# Chemistry annotations: a <molecule>/<reaction> gets a default annotation
# tree for free (see ANNOTATIONS.md), built from two sources --
#
# - CML's own <atomSet> element (a named, typed group of atom ids, e.g.
#   <atomSet id="as1" title="Functional group" condensed="..." ...>a1 a2
#   ...</atomSet>), the same real CML construct chemSpeech's analysis can
#   write (see CHEMSPEECH_ATOMSETS.md) -- rings, functional groups,
#   aliphatic chains, and (for a <reaction>'s merged container) whole
#   reactant/product components;
# - when no CML atomSet of kind "ring" is present at all, PreFigure's own
#   ring detection (_find_rings, above) as a no-chemSpeech fallback.
#
# A <reaction>'s own reactant/product/reaction-level structure is *not*
# read from atomSet at all (atomSet is flat -- it can't express "this set
# contains that set") -- it falls out for free from the component layout
# reaction() already has to compute (see _lay_out_components below).
# ------------------------------------------------------------------

_ATOMSET_KINDS = {
    'molecule': 'molecule',
    'reaction group': 'molecule',
    'functional group': 'functional-group',
    'isolated ring': 'ring',
    'fused ring': 'ring',
    'subring': 'ring',
    'aliphatic chain': 'chain',
}

def _atomset_kind(title):
    return _ATOMSET_KINDS.get((title or '').strip().lower(), 'group')

def _parse_atom_sets(container, atom_ids):
    sets = []
    for set_el in _children(container, 'atomSet'):
        sid = set_el.get('id')
        if sid is None or not set_el.text:
            continue
        members = [a for a in set_el.text.split() if a in atom_ids]
        if len(members) == 0:
            continue
        sets.append({
            'id': sid,
            'kind': _atomset_kind(set_el.get('title')),
            'atoms': members,
            'size': len(members),
            'condensed': set_el.get('condensed'),
            'formula': set_el.get('formula'),
            'name': set_el.get('name'),
        })
    return sets

def _ring_atom_sets(atoms, bonds):
    sets = []
    for i, ring in enumerate(_find_rings(atoms, bonds)):
        ring_atoms = sorted({a for pair in ring['bonds'] for a in pair})
        sets.append({
            'id': f'ring{i + 1}', 'kind': 'ring', 'atoms': ring_atoms,
            'size': ring['atom_count'],
            'condensed': None, 'formula': None, 'name': None,
        })
    return sets

# One component's (a lone <molecule>'s, or one <reaction> reactant/product's)
# atom sets: whatever CML <atomSet>s it carries, plus PreFigure's own ring
# detection as a fallback -- but only when chemSpeech hasn't already supplied
# ring atomSets of its own, so rings never show up twice.
def _component_atom_sets(container, atoms, bonds):
    atom_ids = set(atoms.keys())
    sets = _parse_atom_sets(container, atom_ids)
    if not any(s['kind'] == 'ring' for s in sets):
        sets.extend(_ring_atom_sets(atoms, bonds))
    return sets

_ELEMENT_NAMES = {
    'H': 'Hydrogen', 'He': 'Helium', 'Li': 'Lithium', 'Be': 'Beryllium',
    'B': 'Boron', 'C': 'Carbon', 'N': 'Nitrogen', 'O': 'Oxygen',
    'F': 'Fluorine', 'Ne': 'Neon', 'Na': 'Sodium', 'Mg': 'Magnesium',
    'Al': 'Aluminum', 'Si': 'Silicon', 'P': 'Phosphorus', 'S': 'Sulfur',
    'Cl': 'Chlorine', 'Ar': 'Argon', 'K': 'Potassium', 'Ca': 'Calcium',
    'Fe': 'Iron', 'Cu': 'Copper', 'Zn': 'Zinc', 'Br': 'Bromine',
    'I': 'Iodine', 'Se': 'Selenium', 'As': 'Arsenic',
}

def _element_name(symbol):
    return _ELEMENT_NAMES.get(symbol, symbol)

def _atom_default_text(atom):
    name = _element_name(atom['element'])
    if atom['hcount'] > 0:
        plural = '' if atom['hcount'] == 1 else 's'
        return f"{name}, bonded to {atom['hcount']} hydrogen{plural}"
    return name

_BOND_ORDER_WORDS = {
    1: 'a single bond', 2: 'a double bond', 3: 'a triple bond',
    4: 'a quadruple bond',
}

def _bond_default_text(bond):
    text = _BOND_ORDER_WORDS.get(bond['order'], 'a bond')
    if bond['stereo'] == 'wedge':
        text += ', drawn as a wedge'
    elif bond['stereo'] == 'hash':
        text += ', drawn hashed'
    return text

def _default_text_for_set(aset):
    base = aset.get('name') or aset.get('condensed') or aset.get('formula')
    kind = aset['kind']
    if kind == 'ring':
        label = f"a {aset.get('size', len(aset['atoms']))}-membered ring"
        return f'{label}: {base}' if base else label
    if kind == 'functional-group':
        return base or 'a functional group'
    if kind == 'chain':
        return base or 'an aliphatic chain'
    if kind == 'molecule':
        return base or 'a molecule'
    return base or 'a group of atoms'

def _overall_default_text(annotation_kind, row_groups):
    if annotation_kind != 'reaction':
        return 'A molecule'
    counts = {row_id: len(comp_ids) for row_id, comp_ids in (row_groups or [])}
    return (f"A chemical reaction of {counts.get('reactants', 0)} reactant "
            f"molecule(s) giving {counts.get('products', 0)} product molecule(s)")

def _scoped_id(base_id, suffix):
    return f'{base_id}-{suffix}' if base_id else suffix

# Builds, for one component, both halves that share the same atom-set walk:
# the <group id="..."> skeleton (nesting an atom set's bonds inside a group,
# itself inside a per-component group when this component has an id) and
# the matching default <annotation> subtree. Returns (bond_target: bond id
# -> the Element its drawing should be appended to; comp_group_el: this
# component's own wrapping group, or None for an unnamed lone component;
# annotation_children: the <annotation> elements belonging directly under
# this component's own annotation node; loose_groups: atom-set groups that
# have no comp_group_el to nest under, to be surfaced at the top level).
def _component_output(diagram, base_id, comp):
    comp_id = comp['id']
    comp_group_el = None
    if comp_id is not None:
        comp_group_el = ET.Element('group')
        diagram.add_id(comp_group_el, _scoped_id(base_id, comp_id))

    bond_target = {}
    placed_atoms = set()
    set_annotations = []
    loose_groups = []
    for aset in comp['atom_sets']:
        member = set(aset['atoms'])
        set_bonds = [b for b in comp['bonds']
                     if b['a1'] in member and b['a2'] in member]
        if not set_bonds:
            continue
        set_group = ET.Element('group')
        full_set_id = _scoped_id(base_id, aset['id'])
        diagram.add_id(set_group, full_set_id)
        if comp_group_el is not None:
            comp_group_el.append(set_group)
        else:
            loose_groups.append(set_group)
        for b in set_bonds:
            bond_target[b['id']] = set_group

        set_annotation = ET.Element('annotation')
        set_annotation.set('ref', full_set_id)
        set_annotation.set('kind', aset['kind'])
        set_annotation.set('text', _default_text_for_set(aset))
        for aid in aset['atoms']:
            atom = comp['atoms'].get(aid)
            if atom is None:
                continue
            a_el = ET.SubElement(set_annotation, 'annotation')
            a_el.set('ref', aid)
            a_el.set('kind', 'atom')
            a_el.set('text', _atom_default_text(atom))
            placed_atoms.add(aid)
        set_annotations.append(set_annotation)

    for b in comp['bonds']:
        if b['id'] not in bond_target:
            bond_target[b['id']] = comp_group_el

    annotation_children = list(set_annotations)
    for aid, atom in comp['atoms'].items():
        if aid in placed_atoms:
            continue
        a_el = ET.Element('annotation')
        a_el.set('ref', aid)
        a_el.set('kind', 'atom')
        a_el.set('text', _atom_default_text(atom))
        annotation_children.append(a_el)
    for bond in comp['bonds']:
        b_el = ET.Element('annotation')
        b_el.set('ref', bond['id'])
        b_el.set('kind', 'bond')
        b_el.set('text', _bond_default_text(bond))
        annotation_children.append(b_el)

    return bond_target, comp_group_el, annotation_children, loose_groups

# Combines every component's output (one component for a lone <molecule>;
# one per reactant/product for a <reaction>), wraps same-side reaction
# components in a row-level group (row_groups, e.g.
# [('reactants', ['r1','r2']), ('products', ['p1'])]) when given, and
# registers the whole default annotation tree under base_id via
# push_to_annotation_branch -- so a bare `<annotation ref="{base_id}"/>`,
# with no further authoring at all, still gets this full tree spliced in
# (see annotations.py's get_annotation_branch and ANNOTATIONS.md).
def _build_rendering_and_annotations(diagram, base_id, annotation_kind,
                                     components, row_groups):
    bond_target = {}
    comp_group_by_id = {}
    comp_children_by_id = {}
    loose_top_groups = []
    for comp in components:
        bt, comp_group_el, children, loose = _component_output(diagram, base_id, comp)
        bond_target.update(bt)
        loose_top_groups.extend(loose)
        comp_children_by_id[comp['id']] = children
        if comp['id'] is not None:
            comp_group_by_id[comp['id']] = comp_group_el

    top_level_svg = []
    root_annotation = None
    if base_id is not None:
        root_annotation = ET.Element('annotation')
        root_annotation.set('id', base_id)
        root_annotation.set('ref', base_id)
        root_annotation.set('kind', annotation_kind)
        root_annotation.set('text', _overall_default_text(annotation_kind, row_groups))

    if row_groups:
        wrapped = set()
        for row_id, comp_ids in row_groups:
            members = [comp_group_by_id[cid] for cid in comp_ids
                       if cid in comp_group_by_id]
            if not members:
                continue
            row_group_el = ET.Element('group')
            diagram.add_id(row_group_el, _scoped_id(base_id, row_id))
            for m in members:
                row_group_el.append(m)
                wrapped.add(id(m))
            top_level_svg.append(row_group_el)

            if root_annotation is not None:
                count = len(members)
                noun = 'molecule' if count == 1 else 'molecules'
                row_annotation = ET.SubElement(root_annotation, 'annotation')
                row_annotation.set('ref', _scoped_id(base_id, row_id))
                row_annotation.set('kind', 'group')
                row_annotation.set(
                    'text', f'{row_id.capitalize()}: {count} {noun}')
                role = 'Reactant' if row_id == 'reactants' else 'Product'
                for cid in comp_ids:
                    if cid not in comp_group_by_id:
                        continue
                    comp_annotation = ET.SubElement(row_annotation, 'annotation')
                    comp_annotation.set('ref', _scoped_id(base_id, cid))
                    comp_annotation.set('kind', 'molecule')
                    comp_annotation.set('text', f'{role} {cid[1:]}')
                    for child in comp_children_by_id.get(cid, []):
                        comp_annotation.append(child)
        for cid, el in comp_group_by_id.items():
            if id(el) not in wrapped:
                top_level_svg.append(el)
    else:
        if root_annotation is not None:
            for child in comp_children_by_id.get(None, []):
                root_annotation.append(child)
        top_level_svg.extend(loose_top_groups)

    if root_annotation is not None:
        diagram.push_to_annotation_branch(root_annotation)

    return top_level_svg, bond_target

# ------------------------------------------------------------------
# Atom labelling, ported from BasicAtomGenerator#showCarbon and
# GeometryUtil#getBestAlignmentForLabel(XY).
# ------------------------------------------------------------------

def _best_alignment_for_label(atom_id, neighbor_ids, atoms):
    diff_x = sum(atoms[n]['x'] - atoms[atom_id]['x'] for n in neighbor_ids)
    return 1 if diff_x <= 0 else -1

def _best_alignment_for_label_xy(atom_id, neighbor_ids, atoms):
    diff_x = sum(atoms[n]['x'] - atoms[atom_id]['x'] for n in neighbor_ids)
    diff_y = sum(atoms[n]['y'] - atoms[atom_id]['y'] for n in neighbor_ids)
    if abs(diff_y) > abs(diff_x):
        return 2 if diff_y < 0 else -2
    return 1 if diff_x <= 0 else -1

def _show_carbon(atom, bond_count, show_end_carbons):
    if atom['charge'] != 0:
        return True
    if bond_count < 1:
        return True
    if show_end_carbons and bond_count == 1:
        return True
    return False

def _emit_atom_label(atom, neighbor_ids, bond_count, atoms, parent, diagram,
                     show_hydrogens, show_end_carbons, use_colors, font):
    symbol = atom['element']
    if symbol == 'C' and not _show_carbon(atom, bond_count, show_end_carbons):
        return  # an unlabeled skeletal vertex; the bonds alone mark its position

    if symbol == 'C':
        alignment = _best_alignment_for_label(atom['id'], neighbor_ids, atoms)
    else:
        alignment = _best_alignment_for_label_xy(atom['id'], neighbor_ids, atoms)

    text = symbol
    hcount = atom['hcount'] if show_hydrogens else 0
    if hcount > 0:
        h_text = 'H' + (_subscript(hcount) if hcount > 1 else '')
        # The element symbol sits on the side its bond(s) actually come
        # from, with hydrogens trailing off the other way -- e.g. ethane's
        # two carbons read "H3C" / "CH3", not "H3C" / "H3C".
        text = text + h_text if alignment in (1, 2) else h_text + text

    label_el = ET.SubElement(parent, 'label')
    label_el.set('p', f"({atom['x']},{atom['y']})")
    label_el.set('alignment', 'center')
    label_el.set('clear-background', 'yes')
    label_el.set('font', font)
    if use_colors:
        label_el.set('color', atom_color(symbol))
    label_el.set('id', atom['id'])
    diagram.add_id(label_el, atom['id'])
    label_el.text = text

# ------------------------------------------------------------------
# Bond rendering for wedge/hash/wavy stereo elements, double/triple/quadruple
# bond lines, and a ring double bond's with shorter inner line.
# ------------------------------------------------------------------

def _new_group(parent, diagram, bond_id):
    g = ET.SubElement(parent, 'group')
    if bond_id is not None:
        g.set('id', bond_id)
        diagram.add_id(g, bond_id)
    return g

def _add_line(parent, diagram, p1, p2, thickness, bond_id=None):
    line_el = ET.SubElement(parent, 'line')
    line_el.set('endpoints', f'({p1[0]},{p1[1]}),({p2[0]},{p2[1]})')
    line_el.set('stroke', 'black')
    line_el.set('thickness', thickness)
    if bond_id is not None:
        line_el.set('id', bond_id)
        diagram.add_id(line_el, bond_id)
    return line_el

def _emit_parallel_pair(parent, diagram, p1, p2, dist, thickness):
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return
    nx_, ny_ = -dy / length * dist, dx / length * dist
    _add_line(parent, diagram, (p1[0] + nx_, p1[1] + ny_),
              (p2[0] + nx_, p2[1] + ny_), thickness)
    _add_line(parent, diagram, (p1[0] - nx_, p1[1] - ny_),
              (p2[0] - nx_, p2[1] - ny_), thickness)

def _emit_ring_inner_line(p1, p2, ring, parent, diagram, consts):
    cx, cy = ring['center']
    proportion = consts['ring_center_proportion'] * consts['ideal_ring_size'] / ring['atom_count']
    minimum = consts['ring_center_proportion'] / consts['min_ringsize_factor']
    if proportion < minimum:
        proportion = minimum
    w = (p1[0] + (cx - p1[0]) * proportion, p1[1] + (cy - p1[1]) * proportion)
    u = (p2[0] + (cx - p2[0]) * proportion, p2[1] + (cy - p2[1]) * proportion)
    _add_line(parent, diagram, u, w, consts['thickness'])

def _emit_solid_wedge(parent, diagram, tip, end, ux, uy, bond_id, consts):
    hw = consts['wedge_half_width']
    left = (end[0] + hw * uy, end[1] - hw * ux)
    right = (end[0] - hw * uy, end[1] + hw * ux)
    poly = ET.SubElement(parent, 'polygon')
    poly.set('points', f'[({tip[0]},{tip[1]}),({left[0]},{left[1]}),'
                        f'({right[0]},{right[1]})]')
    poly.set('closed', 'yes')
    poly.set('fill', 'black')
    poly.set('stroke', 'black')
    poly.set('thickness', consts['thickness'])
    if bond_id is not None:
        poly.set('id', bond_id)
        diagram.add_id(poly, bond_id)

def _emit_hashed_wedge(parent, diagram, tip, end, ux, uy, consts):
    hw = consts['wedge_half_width']
    dist = math.hypot(end[0] - tip[0], end[1] - tip[1])
    interval = consts['dash_interval']
    n = max(consts['min_segments'],
            math.floor(dist / interval)) if interval > 0 else consts['min_segments']
    for i in range(n + 1):
        t = i / n
        cx = tip[0] + (end[0] - tip[0]) * t
        cy = tip[1] + (end[1] - tip[1]) * t
        w = hw * t
        _add_line(parent, diagram,
                  (cx + w * uy, cy - w * ux),
                  (cx - w * uy, cy + w * ux),
                  consts['thickness'])

def _emit_wavy_bond(parent, diagram, tip, end, dist, bond_id, consts):
    if dist == 0:
        return
    interval = consts['dash_interval']
    segments = max(consts['min_segments'],
                    math.floor(dist / interval)) if interval > 0 else consts['min_segments']
    periods = max(2, round(segments / 2))
    # shrink very slightly so the wave's extent stays inside [0, 1] of the
    # segment despite floating-point rounding (see path.py's wave decoration)
    wavelength = dist / (2 * periods) * (1 - 1e-9)
    amplitude = consts['wave_amplitude']
    path_el = ET.SubElement(parent, 'path')
    path_el.set('start', f'({tip[0]},{tip[1]})')
    path_el.set('stroke', 'black')
    path_el.set('thickness', consts['thickness'])
    if bond_id is not None:
        path_el.set('id', bond_id)
        diagram.add_id(path_el, bond_id)
    lineto = ET.SubElement(path_el, 'lineto')
    lineto.set('point', f'({end[0]},{end[1]})')
    lineto.set('decoration',
               f'wave;dimensions=({wavelength},{amplitude});'
               f'center=0.5;number={periods}')

def _emit_stereo_bond(bond, a1, a2, parent, diagram, consts):
    tip = (a1['x'], a1['y'])
    end = (a2['x'], a2['y'])
    dx, dy = end[0] - tip[0], end[1] - tip[1]
    dist = math.hypot(dx, dy)
    if dist == 0:
        return
    ux, uy = dx / dist, dy / dist
    bond_id = bond.get('id')

    if bond['stereo'] == 'wavy':
        _emit_wavy_bond(parent, diagram, tip, end, dist, bond_id, consts)
        return

    # A wedge or hash whose wide end lands on a non-carbon atom (typically
    # an explicit hydrogen) is shortened to 75% of the full bond length --
    # ported from SVGRenderer.Wedge#scaleDistance.
    scale = 1.0 if a2['element'] == 'C' else 0.75
    scaled_end = (tip[0] + dist * scale * ux, tip[1] + dist * scale * uy)
    if bond['stereo'] == 'wedge':
        _emit_solid_wedge(parent, diagram, tip, scaled_end, ux, uy, bond_id, consts)
    else:  # hash
        g = _new_group(parent, diagram, bond_id)
        _emit_hashed_wedge(g, diagram, tip, scaled_end, ux, uy, consts)

def _emit_bond(bond, ring, atoms, parent, diagram, consts):
    a1, a2 = atoms[bond['a1']], atoms[bond['a2']]
    p1, p2 = (a1['x'], a1['y']), (a2['x'], a2['y'])
    bond_id = bond.get('id')
    thickness = consts['thickness']

    if bond['stereo'] is not None:
        _emit_stereo_bond(bond, a1, a2, parent, diagram, consts)
        return

    order = bond['order']
    if ring is not None and order == 2:
        # a double bond inside a ring: a full outer line plus a shorter
        # inner line offset towards the ring's center, instead of two
        # parallel full-length lines
        g = _new_group(parent, diagram, bond_id)
        _add_line(g, diagram, p1, p2, thickness)
        _emit_ring_inner_line(p1, p2, ring, g, diagram, consts)
        return

    if order <= 1:
        _add_line(parent, diagram, p1, p2, thickness, bond_id)
    elif order == 2:
        g = _new_group(parent, diagram, bond_id)
        _emit_parallel_pair(g, diagram, p1, p2, consts['bond_gap'], thickness)
    elif order == 3:
        g = _new_group(parent, diagram, bond_id)
        _emit_parallel_pair(g, diagram, p1, p2, 2 * consts['bond_gap'], thickness)
        _add_line(g, diagram, p1, p2, thickness)
    else:  # quadruple
        g = _new_group(parent, diagram, bond_id)
        _emit_parallel_pair(g, diagram, p1, p2, consts['bond_gap'], thickness)
        _emit_parallel_pair(g, diagram, p1, p2, 4 * consts['bond_gap'], thickness)

# ------------------------------------------------------------------

def _common_attrs(element, diagram):
    show_hydrogens = element.get('show-hydrogens', 'yes') == 'yes'
    show_end_carbons = element.get('show-end-carbons', 'yes') == 'yes'
    use_colors = (element.get('atom-colors', 'yes') == 'yes'
                  and diagram.output_format() != 'tactile')
    # an integer default: a fractional stroke-width trips an int() cast in
    # diagram.add_outline's tactile-outline sizing, same as every other
    # module's thickness default ('1'/'2'/'3') avoids that by being one
    thickness = element.get('bond-thickness', '1')
    font = element.get('font', 'serif')
    margin_attr = element.get('margin', None)
    return show_hydrogens, show_end_carbons, use_colors, thickness, font, margin_attr

# Renders a fully parsed, positioned atom/bond structure -- the shared tail
# of both <molecule> (one component) and <reaction> (several, already
# merged into one combined structure by _lay_out_components). `markers`,
# when given, is called as markers(bond_group, diagram, consts) after the
# ordinary bonds are drawn, to add the reaction arrow/"+" signs.
def _render_structure(atoms, bonds, element, diagram, parent, outline_group,
                      show_hydrogens, show_end_carbons, use_colors, thickness,
                      font, margin_attr, markers=None, components=None,
                      row_groups=None, annotation_kind='molecule'):
    # grabbed now: element.clear() below wipes every attribute, including
    # the 'id' the generic @at handling already copied on, which is the
    # only thing that makes this molecule/reaction annotatable at all.
    # Prefixed immediately (matching repeat.py/riemann_sum.py's own
    # push_to_annotation_branch usage) since push_to_annotation_branch's
    # top-level dict key is never prefixed on diagram's side -- annotate()
    # prefixes a user's ref= before looking a branch up, so the branch
    # must already be registered under that same prefixed id, not the raw
    # @at value. diagram.add_id() re-prefixing this value again below is
    # harmless: prepend_id_prefix is a no-op on an already-prefixed id.
    base_id = element.get('id')
    if base_id is not None:
        base_id = diagram.prepend_id_prefix(base_id)
    neighbors = {aid: [] for aid in atoms}
    bond_count = {aid: 0 for aid in atoms}
    for bond in bonds:
        neighbors[bond['a1']].append(bond['a2'])
        neighbors[bond['a2']].append(bond['a1'])
        bond_count[bond['a1']] += 1
        bond_count[bond['a2']] += 1

    if len(bonds) > 0:
        avg_length = sum(
            math.hypot(atoms[b['a1']]['x'] - atoms[b['a2']]['x'],
                      atoms[b['a1']]['y'] - atoms[b['a2']]['y'])
            for b in bonds
        ) / len(bonds)
    else:
        avg_length = 0
    if avg_length == 0:
        avg_length = 1.0

    # Here we are trying to calibrate against the overal size of the canvas
    # (given as attributes of the diagram). If that is too small things can look
    # squashed.
    consts = {
        'thickness': thickness,
        'bond_gap': (2.0 / 26.1) * avg_length,
        'wedge_half_width': (5.0 / 26.1) * avg_length,
        'dash_interval': (4.5 / 26.1) * avg_length,
        'wave_amplitude': (5.0 / 26.1) * avg_length,
        'min_segments': 4,
        'ring_center_proportion': 0.15,
        'ideal_ring_size': 6,
        'min_ringsize_factor': 2.5,
        'arrowhead_length': 0.4 * avg_length,
        'arrowhead_half_width': 0.2 * avg_length,
        'plus_half_size': 0.2 * avg_length,
    }

    rings = _find_rings(atoms, bonds)
    bond_rings = _heaviest_rings(bonds, rings)

    element.clear()
    element.tag = 'coordinates'

    xs = [atom['x'] for atom in atoms.values()]
    ys = [atom['y'] for atom in atoms.values()]
    margin = un.valid_eval(margin_attr) if margin_attr is not None else 0.65 * avg_length
    bbox = (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
    element.set('bbox', f'({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})')

    group_el = ET.SubElement(element, 'group')
    if base_id is not None:
        diagram.add_id(group_el, base_id)
    bond_group = ET.SubElement(group_el, 'group')
    atom_group = ET.SubElement(group_el, 'group')

    if components is None:
        components = [{'id': None, 'atoms': atoms, 'bonds': bonds, 'atom_sets': []}]
    top_level_svg, bond_target = _build_rendering_and_annotations(
        diagram, base_id, annotation_kind, components, row_groups)
    for g in top_level_svg:
        bond_group.append(g)

    for bond in bonds:
        key = frozenset((bond['a1'], bond['a2']))
        target = bond_target.get(bond['id'])
        if target is None:
            target = bond_group
        _emit_bond(bond, bond_rings.get(key), atoms, target, diagram, consts)

    if markers is not None:
        markers(bond_group, diagram, consts)

    for aid, atom in atoms.items():
        _emit_atom_label(atom, neighbors[aid], bond_count[aid], atoms,
                         atom_group, diagram, show_hydrogens,
                         show_end_carbons, use_colors, font)

    coordinates.coordinates(element, diagram, parent, outline_group)

def molecule(element, diagram, parent, outline_group):
    src = element.get('src', None)
    if src is not None:
        container = _read_external_cml(src, diagram)
        if container is None:
            return
    else:
        container = _molecule_container(element)
        if container is None:
            log.error('A <molecule> element needs either a @src attribute '
                       'naming a CML file, or CML content '
                       '(an <atomArray> and <bondArray>, or a nested '
                       '<molecule>) as its own content')
            return

    atoms, bonds = _parse_molecule(container)
    if atoms is None:
        return
    if len(atoms) == 0:
        log.error('This <molecule> has no atoms to render')
        return

    atom_sets = _component_atom_sets(container, atoms, bonds)
    components = [{'id': None, 'atoms': atoms, 'bonds': bonds, 'atom_sets': atom_sets}]

    attrs = _common_attrs(element, diagram)
    _render_structure(atoms, bonds, element, diagram, parent, outline_group, *attrs,
                      components=components, annotation_kind='molecule')

# ------------------------------------------------------------------
# Reaction rendering, effectively uses the regular rendering plus an arrow and
# "+" signs: each <reactant>/<product> molecule carries its own independent 2D
# layout, so they're repositioned left-to-right with a gap between same-side
# neighbours and a larger gap -- for the arrow -- between the reactant and
# product sides, all at the merged structure's actual vertical centre. Unlike in
# a normal chemical layout renderer we do not add explicit hydrogens after the
# fact, which makes our life easier.
# ------------------------------------------------------------------

def _reaction_roles(reaction_el, role):
    direct = _children(reaction_el, role)
    if direct:
        return direct
    list_el = _find_first(reaction_el, role + 'List')
    if list_el is not None:
        return _children(list_el, role)
    return []

# A <reactant>/<product> either holds its own CML molecule content
# directly, or -- the real CML convention, used when several reactions
# share a <moleculeList> -- a bare <molecule ref="m0"/> pointing at one
# defined there.
def _resolve_component(role_el, registry):
    container = _molecule_container(role_el)
    if container is not None:
        return container
    ref_el = _find_first(role_el, 'molecule')
    if ref_el is not None:
        ref = ref_el.get('ref')
        if ref is not None:
            resolved = registry.get(ref)
            if resolved is not None:
                return resolved
            log.error('A <reactant>/<product> refers to an unknown molecule '
                      f'id "{ref}"')
            return None
    log.error('A <reactant>/<product> needs either its own CML molecule '
              'content, or a <molecule ref="..."/> naming one defined in '
              'a <moleculeList>')
    return None

def _component_bbox(atoms):
    xs = [atom['x'] for atom in atoms.values()]
    ys = [atom['y'] for atom in atoms.values()]
    return min(xs), min(ys), max(xs), max(ys)

def _translate_component(atoms, bonds, atom_sets, prefix, dx, dy):
    id_map = {}
    new_atoms = {}
    for aid, atom in atoms.items():
        new_id = f'{prefix}-{aid}'
        id_map[aid] = new_id
        new_atom = dict(atom)
        new_atom['id'] = new_id
        new_atom['x'] = atom['x'] + dx
        new_atom['y'] = atom['y'] + dy
        new_atoms[new_id] = new_atom
    new_bonds = []
    for bond in bonds:
        new_bond = dict(bond)
        new_bond['id'] = f"{prefix}-{bond['id']}"
        new_bond['a1'] = id_map[bond['a1']]
        new_bond['a2'] = id_map[bond['a2']]
        new_bonds.append(new_bond)
    new_atom_sets = []
    for aset in atom_sets:
        mapped = [id_map[a] for a in aset['atoms'] if a in id_map]
        if len(mapped) == 0:
            continue
        new_set = dict(aset)
        new_set['id'] = f"{prefix}-{aset['id']}"
        new_set['atoms'] = mapped
        new_atom_sets.append(new_set)
    return new_atoms, new_bonds, new_atom_sets

# Places a left-to-right row of same-side components (all reactants, or
# all products), each kept at its own native y -- only x is shifted, so
# no component's own internal layout is distorted. Returns the translated
# components, the x of each "+" sign between consecutive ones, and the x
# just past the row's last component (its right edge, including one
# trailing gap, so the caller can chain the next row/the arrow directly
# onto it).
def _lay_out_components(components, prefix, start_x, gap):
    placed = []
    plus_positions = []
    cursor = start_x
    for i, (atoms, bonds, atom_sets) in enumerate(components):
        x0, y0, x1, y1 = _component_bbox(atoms)
        dx = cursor - x0
        if i > 0:
            plus_positions.append(cursor - gap / 2)
        ta, tb, tsets = _translate_component(
            atoms, bonds, atom_sets, f'{prefix}{i + 1}', dx, 0)
        placed.append((ta, tb, tsets))
        cursor = x1 + dx + gap
    end_x = cursor - gap if components else start_x
    return placed, plus_positions, end_x

def _emit_reaction_arrow(parent, diagram, start, end, consts):
    thickness = consts['thickness']
    _add_line(parent, diagram, start, end, thickness)
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    head_len = consts['arrowhead_length']
    half_w = consts['arrowhead_half_width']
    back = (end[0] - ux * head_len, end[1] - uy * head_len)
    _add_line(parent, diagram, end,
              (back[0] + px * half_w, back[1] + py * half_w), thickness)
    _add_line(parent, diagram, end,
              (back[0] - px * half_w, back[1] - py * half_w), thickness)

def _emit_plus(parent, diagram, center, consts):
    s = consts['plus_half_size']
    cx, cy = center
    _add_line(parent, diagram, (cx - s, cy), (cx + s, cy), consts['thickness'])
    _add_line(parent, diagram, (cx, cy - s), (cx, cy + s), consts['thickness'])

def reaction(element, diagram, parent, outline_group):
    src = element.get('src', None)
    if src is not None:
        root = _parse_xml_file(src, diagram)
        if root is None:
            return
    else:
        root = element

    reaction_el = _find_first(root, 'reaction')
    if reaction_el is None:
        log.error('A <reaction> element needs either a @src attribute '
                  'naming a CML file, or CML reaction content (a '
                  '<reactantList>/<productList> of <reactant>/<product> '
                  'elements, each holding or referring to a molecule) as '
                  'its own content')
        return

    # Any <molecule id="..."> with real content, anywhere in the document,
    # can be referred to by a <reactant>/<product>'s <molecule ref="..."/>
    # -- the real CML convention for a <moleculeList> shared by several
    # reactions.
    registry = {}
    for molecule_el in _find_all(root, 'molecule'):
        mid = molecule_el.get('id')
        if mid is not None and _child(molecule_el, 'atomArray') is not None:
            registry[mid] = molecule_el

    reactant_els = _reaction_roles(reaction_el, 'reactant')
    product_els = _reaction_roles(reaction_el, 'product')
    if len(reactant_els) == 0 and len(product_els) == 0:
        log.error('This <reaction> has no <reactant>/<product> components '
                  'to render')
        return

    def parse_components(role_els, label):
        components = []
        for role_el in role_els:
            container = _resolve_component(role_el, registry)
            if container is None:
                return None
            comp_atoms, comp_bonds = _parse_molecule(container)
            if comp_atoms is None:
                return None
            if len(comp_atoms) == 0:
                log.error(f'A <reaction> {label} has no atoms to render')
                return None
            comp_atom_sets = _component_atom_sets(container, comp_atoms, comp_bonds)
            components.append((comp_atoms, comp_bonds, comp_atom_sets))
        return components

    reactant_components = parse_components(reactant_els, 'reactant')
    if reactant_components is None:
        return
    product_components = parse_components(product_els, 'product')
    if product_components is None:
        return

    all_components = reactant_components + product_components
    all_bonds = [bond for _, bonds, _ in all_components for bond in bonds]
    all_atoms = {}
    for comp_atoms, _, _ in all_components:
        all_atoms.update(comp_atoms)
    if len(all_bonds) > 0:
        avg_length = sum(
            math.hypot(all_atoms[b['a1']]['x'] - all_atoms[b['a2']]['x'],
                      all_atoms[b['a1']]['y'] - all_atoms[b['a2']]['y'])
            for b in all_bonds
        ) / len(all_bonds)
    else:
        avg_length = 0
    if avg_length == 0:
        avg_length = 1.0

    component_gap = element.get('component-gap', None)
    component_gap = (un.valid_eval(component_gap) if component_gap is not None
                     else 1.5 * avg_length)
    arrow_gap = element.get('arrow-gap', None)
    arrow_gap = (un.valid_eval(arrow_gap) if arrow_gap is not None
                else 3.0 * avg_length)

    placed_reactants, plus_r, cursor = _lay_out_components(
        reactant_components, 'r', 0.0, component_gap)
    arrow_start_x = cursor
    arrow_end_x = cursor + arrow_gap
    placed_products, plus_p, _ = _lay_out_components(
        product_components, 'p', arrow_end_x, component_gap)

    atoms = {}
    bonds = []
    render_components = []
    reactant_ids = []
    for i, (ta, tb, tsets) in enumerate(placed_reactants):
        cid = f'r{i + 1}'
        atoms.update(ta)
        bonds.extend(tb)
        render_components.append({'id': cid, 'atoms': ta, 'bonds': tb, 'atom_sets': tsets})
        reactant_ids.append(cid)
    product_ids = []
    for i, (ta, tb, tsets) in enumerate(placed_products):
        cid = f'p{i + 1}'
        atoms.update(ta)
        bonds.extend(tb)
        render_components.append({'id': cid, 'atoms': ta, 'bonds': tb, 'atom_sets': tsets})
        product_ids.append(cid)
    row_groups = []
    if reactant_ids:
        row_groups.append(('reactants', reactant_ids))
    if product_ids:
        row_groups.append(('products', product_ids))
    if len(atoms) == 0:
        log.error('This <reaction> has no atoms to render')
        return

    ys = [atom['y'] for atom in atoms.values()]
    center_y = (min(ys) + max(ys)) / 2
    has_arrow = len(reactant_components) > 0 and len(product_components) > 0
    plus_positions = [(x, center_y) for x in plus_r + plus_p]

    def markers(bond_group, diagram, consts):
        if has_arrow:
            inset = 0.1 * arrow_gap
            _emit_reaction_arrow(bond_group, diagram,
                                 (arrow_start_x + inset, center_y),
                                 (arrow_end_x - inset, center_y), consts)
        for center in plus_positions:
            _emit_plus(bond_group, diagram, center, consts)

    attrs = _common_attrs(element, diagram)
    _render_structure(atoms, bonds, element, diagram, parent, outline_group,
                      *attrs, markers=markers, components=render_components,
                      row_groups=row_groups, annotation_kind='reaction')
