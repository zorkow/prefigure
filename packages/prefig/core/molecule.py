## Render a chemical structure described in CML (Chemical Markup Language).
#
# This ports the rendering algorithm of the progressiveaccess/cdk-renderer
# project (its LinkedAtomGenerator, LinkedBondGenerator and SVGRenderer,
# which extend the CDK's own BasicAtomGenerator/BasicBondGenerator) onto
# PreFigure's own drawing primitives: a <molecule> element is rewritten
# into a <coordinates> element containing <line>, <polygon>, <path> and
# <label> elements, the same way <network> and <poset> build themselves
# out of ordinary graphical elements.
#
# Unlike the CDK, PreFigure has no 2D structure-diagram layout engine, so
# a <molecule> always takes its atoms' 2D coordinates directly from CML's
# atom/@x2 and atom/@y2 -- exactly as the original CLI did when reading an
# already-laid-out .cml file.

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

# Atom colors, ported from AtomColors.java (itself the traditional
# Jmol/CPK-style coloring also used by Avogadro, PyMOL, etc).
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
# rather than markup -- simpler, and it survives being read out loud or
# copied as plain text, which matters for an accessibility-focused tool.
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

def _read_external_cml(filename, diagram):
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
    return _molecule_container(tree.getroot())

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
# Bond rendering, ported from BasicBondGenerator and SVGRenderer (the
# wedge/hash/wavy stereo elements, double/triple/quadruple bond lines,
# and a ring double bond's shorter inner line).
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

    show_hydrogens = element.get('show-hydrogens', 'yes') == 'yes'
    show_end_carbons = element.get('show-end-carbons', 'yes') == 'yes'
    use_colors = (element.get('atom-colors', 'yes') == 'yes'
                  and diagram.output_format() != 'tactile')
    # an integer default: a fractional stroke-width trips an int() cast in
    # diagram.add_outline's tactile-outline sizing, same as every other
    # module's thickness default ('1'/'2'/'3') avoids that by being one
    thickness = element.get('bond-thickness', '1')
    font = element.get('font', 'serif')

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

    # These are ported as fractions of the average bond length from the
    # literal on-screen pixel constants in SVGRenderer.java and
    # BasicBondGenerator.java, which were themselves calibrated against
    # BasicSceneGenerator's default target bond length of 26.1px. Doing
    # it this way keeps the whole structure's proportions correct no
    # matter how the <molecule> is ultimately scaled in the diagram.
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
    }

    rings = _find_rings(atoms, bonds)
    bond_rings = _heaviest_rings(bonds, rings)

    element.clear()
    element.tag = 'coordinates'

    xs = [atom['x'] for atom in atoms.values()]
    ys = [atom['y'] for atom in atoms.values()]
    margin = element.get('margin', None)
    margin = un.valid_eval(margin) if margin is not None else 0.65 * avg_length
    bbox = (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
    element.set('bbox', f'({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})')

    group_el = ET.SubElement(element, 'group')
    bond_group = ET.SubElement(group_el, 'group')
    atom_group = ET.SubElement(group_el, 'group')

    for bond in bonds:
        key = frozenset((bond['a1'], bond['a2']))
        _emit_bond(bond, bond_rings.get(key), atoms, bond_group, diagram, consts)

    for aid, atom in atoms.items():
        _emit_atom_label(atom, neighbors[aid], bond_count[aid], atoms,
                         atom_group, diagram, show_hydrogens,
                         show_end_carbons, use_colors, font)

    coordinates.coordinates(element, diagram, parent, outline_group)
