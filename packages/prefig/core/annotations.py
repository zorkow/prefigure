import lxml.etree as ET
import logging
import copy

log = logging.getLogger('prefigure')
language = 'en'

# DIAGCESS_TRANSLATION.md's compact authored chemistry schema
# (<components active= passive=>, <neighbours><neighbour relation= ref=
# via= order=>) is NOT itself diagcess.js's native format -- it exists
# purely for a human (or a mechanical translator) to author by hand.
# annotate() has to EXPAND it into the shape chemSpeech's own native
# diagcess output already uses, and that diagcess.js's own CML/ChemObj/
# Atom/Bond/AtomSet/Neighbour/Via classes (packages/prefig/resources/
# diagcess/diagcess.js) actually read -- confirmed directly against both
# that bundle and chemSpeech's real demo/{aspirin,siramesine,
# aspirin_synthesis}.xml:
#   - <annotation>'s FIRST child is a typed subject wrapper, <atom type=
#     element>id</atom> or <atomSet type=kind-title>id</atomSet> --
#     CML.initMap_ switches on this child's own tag name (also accepting
#     the generic active/passive/grouped this file already uses for non-
#     chemistry content) to decide whether to instantiate an Atom, Bond or
#     AtomSet, and reads its text content (not an attribute) as the id.
#   - its own full atom/bond membership is a SINGULAR <component> (not
#     the plural, attribute-based <components> this file builds for non-
#     chemistry content) of bare <atom>/<bond> children -- queried via
#     "component > atom,active" / "component bond,passive".
#   - <neighbours><neighbour location?= speech2=><TARGET type=>id</TARGET
#     ><via type=><atom-or-bond type=>id</><position></></neighbour>
#     </neighbours> -- queried via "neighbours neighbour"; Neighbour reads
#     its first child as the target (text content again, not ref=) and
#     every remaining child as a <via>; Via reads its own first child as
#     the same way and a second as an integer position.
# diagcess.js finds the SVG element to highlight/zoom to purely by this
# text content used as a plain id= lookup (e.g. an <bond>b2</bond> looks
# for id="b2" in the page). molecule.py's own SVG elements get their
# id= through diagram.add_id(), which itself always calls diagram.
# prepend_id_prefix() -- so every atom/bond/atomSet id text here must be
# run through that same prepend_id_prefix(), with no exception, or it
# won't match the id= actually rendered once any diagram-level prefix is
# configured.

# kind= values this translation doesn't give their own title= (ring/
# subring/chain/functional-group all do); native type= falls back to
# this. Reactants vs Products aren't distinguishable from kind="group"
# alone -- the authored schema doesn't carry a title= for either -- so
# both fall back to the same generic "Group", a known simplification.
CHEM_KIND_TYPE_FALLBACK = {
    'molecule': 'Molecule',
    'reaction': 'Reaction',
    'group': 'Group',
}

def _chem_wrapper_tag_type(element):
    """The native (tag, type) diagcess.js's CML.initMap_ needs to see as
    this authored element's own compiled <annotation>'s first child."""
    if element.get('kind') == 'atom':
        return 'atom', element.get('element')
    kind = element.get('kind')
    return 'atomSet', element.get('title') or CHEM_KIND_TYPE_FALLBACK.get(kind, kind)

def _component_scope_token(bare_ref):
    """The extra scope molecule.py's own reaction layout (_lay_out_
    components/_translate_component in molecule.py) stamps onto every
    atom/bond/atomSet it renders inside one reactant/product molecule --
    confirmed directly against a real rendered reaction's SVG (bond b4 of
    reactant 1 comes out as id="...-r1-b4", never "...-b4"): always
    exactly that molecule's own last '-'-separated ref segment (e.g.
    "rxn-r1" -> "r1"), one flat level, never chained through the
    reaction's own "rxn-" ancestor prefix the way an atomSet's full ref
    already is (an atomSet's own id is unaffected by this -- it already
    carries this same component segment as part of its ordinary ref,
    e.g. "rxn-r1-as1")."""
    return bare_ref.rsplit('-', 1)[-1]

def _apply_component_scope(component_scope, bare_id):
    """A bare atom/bond id, rewritten to match the real SVG id molecule.
    py gives it inside a reaction's reactant/product component -- see
    _component_scope_token. A no-op (component_scope='') for a plain,
    non-reaction molecule, where atom/bond ids are never scoped at all."""
    return f'{component_scope}-{bare_id}' if component_scope else bare_id

def _scoped(id_scope, bare_id):
    """bare_id, rewritten with whatever component scope id_scope (built
    once up front by _build_bond_index, keyed by every atom's and bond's
    own bare id) says it actually has -- a direct per-id lookup, not a
    single scope inherited from wherever in the tree this reference
    happens to sit. Needed because one node's own <component> can list
    atoms/bonds from several different reactant/product molecules at
    once (e.g. a reaction's reactants group lists both r1's and r2's
    bonds together) -- a single inherited scope couldn't give each its
    own right answer, only a per-id lookup can."""
    return _apply_component_scope(id_scope.get(bare_id, ''), bare_id)

def _build_chem_index(element, index):
    """Depth-first walk of the pristine AUTHORED tree, before annotate()
    mutates anything, collecting every kind=-bearing node's own
    (unprefixed) ref= -> its native (tag, type). A <neighbour ref=>/<via>
    processed independently, elsewhere in the tree, looks its target up
    here instead of guessing it."""
    if element.tag is ET.Comment:
        return
    if element.get('kind') is not None and element.get('ref') is not None:
        index[element.get('ref')] = _chem_wrapper_tag_type(element)
    for child in element:
        if child.tag == 'annotation':
            _build_chem_index(child, index)

def _build_bond_index(element, bond_ids, bond_atoms, bond_order, id_scope,
                       component_scope='', toplevel=True):
    """Depth-first walk of the pristine AUTHORED tree, before annotate()
    mutates anything, recovering what the authored compact schema never
    gives a bond directly: its own two connected (unprefixed) atom ids
    and its order=. The schema drops a bond's own top-level annotation
    entirely (chemistry's "a bond is always passive, never independently
    navigated" design) -- but diagcess.js's own Molecule.combine_()
    (packages/prefig/resources/diagcess/diagcess.js) only ever links an
    SVG element to objects that exist in CML.initMap_'s map, which is
    built purely from <annotations > annotation> -- so a bond still
    needs its own <annotation> to ever be found/highlighted at all, even
    though it has no <parents>/<neighbours> of its own in real native
    output (see _synthesize_bond_annotation). Recovered from every atom-
    level <neighbour location= ref= via= order=> (present reciprocally
    from both connected atoms) and every <components passive=> (the
    authoritative list of every bond id that exists at all, including
    the rare one with no neighbour of its own).

    component_scope/toplevel track the same per-reactant/product scoping
    annotate() needs for every other atom/bond reference inside a
    reaction (see _component_scope_token); id_scope -- shared with
    annotate() itself -- collects it per atom/bond id, both because a
    bond nested inside a reaction needs it too (_synthesize_bond_
    annotation builds its <annotation> straight from this index, outside
    annotate()'s own recursive walk) and because this is the one walk
    that ever visits every atom, so it is also where every atom's own
    scope gets recorded for annotate() to look up later (see _scoped)."""
    if element.tag is ET.Comment:
        return
    if element.get('kind') == 'molecule' and not toplevel:
        component_scope = _component_scope_token(element.get('ref'))
    if element.get('kind') == 'atom':
        # subject= resolved the same way annotate()'s own wrapper text
        # is: a shared atom's non-primary, duplicate-ref occurrence (e.g.
        # ref="a15-as8" subject="a15") must still record its real atom
        # id's scope, and reciprocally track neighbours under that real
        # id too, or a bond connecting to it here would wrongly carry
        # the duplicate's own ref instead of a real atom id at all.
        self_id = element.get('subject', element.get('ref'))
        if self_id is not None:
            id_scope[self_id] = component_scope
        components = element.find('components')
        if components is not None and components.get('passive'):
            for id_ in components.get('passive').split(','):
                if id_:
                    bond_ids.add(id_)
                    id_scope[id_] = component_scope
        neighbours = element.find('neighbours')
        if neighbours is not None:
            for nb in neighbours:
                if nb.tag != 'neighbour':
                    continue
                via = nb.get('via')
                if nb.get('location') is None or via is None:
                    continue
                bond_ids.add(via)
                id_scope[via] = component_scope
                atoms = bond_atoms.setdefault(via, [])
                for atom_id in (self_id, nb.get('ref')):
                    if atom_id is not None and atom_id not in atoms:
                        atoms.append(atom_id)
                order = nb.get('order')
                if order is not None:
                    bond_order[via] = order
    for child in element:
        if child.tag == 'annotation':
            _build_bond_index(child, bond_ids, bond_atoms, bond_order,
                               id_scope, component_scope, toplevel=False)

def _synthesize_bond_annotation(bond_id, atoms, order, diagram, id_scope):
    """A bond's own top-level <annotation>, matching chemSpeech's real
    native shape exactly: typed <bond type=order> subject wrapper, a
    <position> placeholder (the authored schema never carries one for a
    bond -- same documented simplification as a <via>'s own position,
    see _chem_via), and a <component> of its two connected atoms. No
    <parents>/<neighbours>/speech=: a bond is never independently
    tree-navigable or narrated on its own in real native output either.
    id_scope (from _build_bond_index's own walk) applies the same
    reactant/product scoping annotate() gives every other atom/bond
    reference inside a reaction -- see _component_scope_token/_scoped.
    Only the wrapper's own text carries it (what diagcess.js's CML.
    initMap_ actually reads for its id= lookup, per the note above
    annotate()); the outer <annotation id=> stays the bare bond_id,
    unscoped, the same as every other annotation's -- purely this
    compiler's own internal bookkeeping key, never itself looked up
    against the SVG (confirmed by chemSpeech's own native output: a
    duplicate-ref atom's outer id already diverges from its wrapper's
    real atom id the same way, see the subject= note above)."""
    annotation = ET.Element('annotation')
    bare_prefixed_id = diagram.prepend_id_prefix(bond_id)
    annotation.set('id', bare_prefixed_id)
    scoped_prefixed_id = diagram.prepend_id_prefix(_scoped(id_scope, bond_id))
    wrapper = ET.Element('bond')
    if order:
        wrapper.set('type', order)
    wrapper.text = scoped_prefixed_id
    annotation.append(wrapper)
    position = ET.Element('position')
    position.text = '0'
    annotation.append(position)
    component = ET.Element('component')
    for atom_id in atoms:
        atom = ET.Element('atom')
        atom.text = diagram.prepend_id_prefix(_scoped(id_scope, atom_id))
        component.append(atom)
    annotation.append(component)
    return annotation

def _chem_target_wrapper(chem_index, target_id, text, default_tag):
    tag, type_ = chem_index.get(target_id, (default_tag, None))
    wrapper = ET.Element(tag)
    if type_:
        wrapper.set('type', type_)
    wrapper.text = text
    return wrapper

def _chem_via(chem_index, via_id, relation, order, diagram, id_scope):
    # An atom-level neighbour (no relation=, only location=) always
    # connects via a bond, the same as an atomset-level relation="bond"
    # one -- only an atomset-level relation="shared-atom" connects via an
    # atom instead. Either way the via itself -- a bond or a bridging/
    # spiro atom -- gets its scope the same way every other atom/bond
    # reference does, via id_scope's own per-id lookup (see _scoped).
    if relation != 'shared-atom':
        via_type, child_tag, child_type = 'Connecting bond', 'bond', order
    else:
        # relation == 'shared-atom': the authored schema keeps only the
        # first bridging/spiro atom and drops whether the real fusion
        # shares a single atom (spiro) or an edge (bridge) -- Gap 5 of
        # DIAGCESS_TRANSLATION.md. "Bridge atom" is the safe, generic
        # choice here; recovering "Spiro atom" needs that dropped
        # information back.
        _, element_type = chem_index.get(via_id, (None, None))
        via_type, child_tag, child_type = 'Bridge atom', 'atom', element_type
    via = ET.Element('via')
    via.set('type', via_type)
    child = ET.Element(child_tag)
    if child_type:
        child.set('type', child_type)
    child.text = diagram.prepend_id_prefix(_scoped(id_scope, via_id))
    via.append(child)
    # diagcess.js's Via reads a second child as an integer position, used
    # only for sequential chain-direction sensing -- the authored schema
    # doesn't carry it (Gap 5 again), so 0 is a safe placeholder.
    position = ET.Element('position')
    position.text = '0'
    via.append(position)
    return via

def _expand_neighbour(authored, chem_index, diagram, id_scope):
    location = authored.get('location')
    relation = authored.get('relation')
    target_id = authored.get('ref')
    # An atom-level neighbour's target is always another atom, so it
    # takes id_scope's own per-id lookup too. An atomset-level one's
    # target is always an atomSet, whose own full ref already carries
    # the right scope (see _component_scope_token) -- left untouched.
    default_tag = 'atom' if location is not None else 'atomSet'
    scoped_target_id = _scoped(id_scope, target_id) if default_tag == 'atom' else target_id
    target_text = diagram.prepend_id_prefix(scoped_target_id)
    neighbour = ET.Element('neighbour')
    if location is not None:
        neighbour.set('location', location)
    text = authored.get('text')
    if text is not None:
        # Mirrors a lone top-level text= (no text2=) mapping to speech2
        # elsewhere in this file: diagcess.js's Neighbour.getMessage()
        # falls back to whichever of speech/speech2 is set when the other
        # is absent, so either channel alone reaches both modes -- speech2
        # is used here only for that same consistency.
        neighbour.set('speech2', text)
    neighbour.append(_chem_target_wrapper(chem_index, target_id, target_text, default_tag))
    neighbour.append(_chem_via(chem_index, authored.get('via'), relation, authored.get('order'),
                               diagram, id_scope))
    return neighbour

def _expand_neighbours(authored_neighbours, chem_index, diagram, id_scope):
    neighbours = ET.Element('neighbours')
    for child in authored_neighbours:
        if child.tag == 'neighbour':
            neighbours.append(_expand_neighbour(child, chem_index, diagram, id_scope))
    return neighbours

def _expand_components(authored_components, diagram, id_scope):
    component = ET.Element('component')
    for id_ in (authored_components.get('active') or '').split(','):
        if id_:
            atom = ET.Element('atom')
            atom.text = diagram.prepend_id_prefix(_scoped(id_scope, id_))
            component.append(atom)
    for id_ in (authored_components.get('passive') or '').split(','):
        if id_:
            bond = ET.Element('bond')
            bond.text = diagram.prepend_id_prefix(_scoped(id_scope, id_))
            component.append(bond)
    return component

def annotations(element, diagram, parent, outline_group):
    # tactile diagrams have no annotations
    if (diagram.output_format() == 'tactile'
            and diagram.environment != 'pyodide'):
        return

    if element.get('language', None) is not None:
        global language
        language = element.get('language')
    # 4/11/26:  use the top-level annotations element as the top-level
    #           annotation while preserving backward compatability
    if element.get('text', None) is not None:
        element.tag = "annotation"
        element.set('ref', 'figure')
        root = ET.Element("annotations")
        root.append(element)
        annotations(root, diagram, parent, outline_group)
        return
    # traverse the annotation tree and create the XML annotation output
    # We first add default annotations, such as grid-axes
    diagram.initialize_annotations()
    diagram.annotations_root.set('language', language)

    default_annotations = diagram.get_default_annotations()
    default_annotations_added = False
    # Built once, from the pristine authored tree, before any subelement
    # is mutated below -- see _build_chem_index's and _build_bond_index's
    # own docstrings. id_scope maps every atom's and bond's own bare id
    # (across the whole tree, chemistry's flat CML id space) to its
    # reactant/product component scope, if any -- a single shared,
    # invariant lookup table, not something recomputed as annotate()
    # descends, since one node's own <component> can span several
    # different components at once (e.g. a reaction's own reactants
    # group lists both r1's and r2's bonds together) -- see _scoped.
    chem_index = {}
    bond_ids, bond_atoms, bond_order, id_scope = set(), {}, {}, {}
    for subelement in element:
        _build_chem_index(subelement, chem_index)
        _build_bond_index(subelement, bond_ids, bond_atoms, bond_order, id_scope)
    for subelement in element:
        if not default_annotations_added:
            for index, annotation in enumerate(default_annotations):
                subelement.insert(index, annotation)
            default_annotations_added = True
        annotate(subelement, diagram, chem_index=chem_index, id_scope=id_scope)
    # Chemistry only: give every bond the standalone <annotation> the
    # authored schema itself never provides (see _build_bond_index).
    for bond_id in bond_ids:
        diagram.add_annotation(_synthesize_bond_annotation(
            bond_id, bond_atoms.get(bond_id, []), bond_order.get(bond_id), diagram,
            id_scope))

def annotate(element, diagram, parent = None, chem_index = None, id_scope = None):
    if chem_index is None:
        chem_index = {}
    if id_scope is None:
        id_scope = {}
    if log.getEffectiveLevel() == logging.DEBUG:
        tag = element.tag
        log.debug(f"Processing annotation with ref={element.get('ref')}")

    if element.tag is ET.Comment:
        return
    if parent is None:
        parent = diagram.get_annotations_root()
    toplevel = (parent.tag == 'annotations')

    bare_ref = element.get('ref', None)
    if bare_ref is not None:
        ref = diagram.prepend_id_prefix(bare_ref)
        element.set('id', ref)
        element.attrib.pop('ref')
    else:
        log.info(f"An annotation has an empty attribute ref")
    element.attrib.pop('annotate', None)

    # let's check to see if this is a reference to an annotation branch --
    # but only when the authored element is genuinely bare (nothing left
    # but the id= we just set, no children of its own). Otherwise a fully-
    # authored tree that happens to share its ref= with a pushed branch's
    # id (e.g. a chemistry annotation tree's root named after its own
    # <molecule id="mol">) would be silently discarded in favor of the
    # branch instead of being compiled itself.
    if len(element.attrib) <= 1 and len(element) == 0:
        id = element.get('id')
        id = diagram.prepend_id_prefix(id)
        annotation = diagram.get_annotation_branch(id)
        if annotation is not None:
            annotate(annotation, diagram, parent, chem_index, id_scope)
            return

    # initialize this annotation
    annotation = ET.Element('annotation')
    diagram.add_annotation(annotation)
    annotation.set('id', element.get('id', 'none'))
    
    active = False
    is_chemistry = element.get('kind') is not None

    for key, value in element.attrib.items():
        if (key == 'text'):
            active = True
            annotation.set('speech2', value)
        elif (key == 'text2'):
            # A second, simpler narration alongside text='s detailed one --
            # mirrors diagcess's own SIMPLE_SPEECH ("speech") vs.
            # EXPERT_SPEECH ("speech2") toggle, which text= alone can only
            # ever reach the expert side of. See DIAGCESS_TRANSLATION.md's
            # Gap 10.
            active = True
            annotation.set('speech', value)
        elif key in ('kind', 'title', 'subject', 'element'):
            # Consumed directly into the chemistry subject wrapper below
            # (its tag, its type=, its text), not copied through as a
            # loose, diagcess.js-unread attribute.
            pass
        else:
            annotation.set(key, value)

    # Only a nested <annotation> child makes this node "grouped" -- a
    # passthrough child like <components>/<neighbours> doesn't add a real
    # sub-annotation, so a leaf atom carrying one must still come out
    # "active"/"passive" by its own text=, not "grouped".
    nested_annotations = [child for child in element if child.tag == 'annotation']
    if is_chemistry:
        tag, type_ = _chem_wrapper_tag_type(element)
        el = ET.Element(tag)
        if type_:
            el.set('type', type_)
        if tag == 'atom':
            # molecule.py's own atom label gets its SVG id= through
            # diagram.add_id(label_el, atom['id']), which itself always
            # calls diagram.prepend_id_prefix() -- so diagcess.js's own
            # plain id= lookup for this wrapper's text needs that same
            # prefix, or it won't find the rendered element. subject=
            # overrides which real atom id this wrapper carries: a shared
            # atom duplicated across atomSets keeps one real atom id
            # throughout chemSpeech's own native output, never the ref=
            # this duplicate <annotation> needed only to stay unique in
            # the authored XML tree (DIAGCESS_TRANSLATION.md's subject=
            # design). id_scope's own per-id lookup (_scoped) applies the
            # same reactant/product scoping molecule.py's own rendering
            # gives this atom's real SVG id inside a reaction (see
            # _component_scope_token) -- a no-op outside one.
            el.text = diagram.prepend_id_prefix(
                _scoped(id_scope, element.get('subject', bare_ref)))
        else:
            el.text = element.get('id')
    elif len(nested_annotations) > 0:
        el = ET.Element('grouped')
        el.text = element.get('id')
    else:
        if active:
            el = ET.Element('active')
        else:
            el = ET.Element('passive')
        el.text = element.get('id')
    annotation.append(el)

    # determine annotation's position -- an authored position= attribute
    # (e.g. chemSpeech's own real navigation-order number, DIAGCESS_
    # TRANSLATION.md's Gap 6) overrides the sibling counter below, which
    # still has to run regardless so later siblings without one of their
    # own keep counting correctly.
    authored_position = element.get('position')
    pos = ET.Element('position')
    if active:
        if toplevel:
            position = len(parent)
        else:
            children = parent.find('children')
            if children is None:
                children = ET.Element('children')
                parent.append(children)
            position = len(children) + 1
            # Reuse this annotation's own subject wrapper tag (atom/bond/
            # atomSet for chemistry, active/passive/grouped generically --
            # the two are the equivalent tag sets diagcess.js's CML.
            # initMap_ accepts interchangeably) instead of hardcoding
            # 'active', so an atomSet child is listed as grouped/atomSet,
            # not misreported as active/atom.
            #
            # child.text comes from annotation[0].text (the subject
            # wrapper's own already-resolved text), not annotation.get('id')
            # -- for a chemistry atom with subject= (a shared atom's
            # secondary, duplicate-ref occurrence, e.g. ref="a15-as8"
            # subject="a15"), annotation['id'] is still that duplicate's own
            # unique ref (needed so its own top-level <annotation id=> stays
            # addressable), but annotation[0].text is already the real,
            # subject-resolved atom id (bare "a15") -- matching what every
            # other reference to this atom (<components active=>,
            # <neighbours>'s <via>) already uses, and what chemSpeech's own
            # real native <children> carries (never the ref=-only duplicate
            # id). Identical to annotation.get('id') for every other kind
            # (atomSet/bond/non-subject atom), where there's no such split.
            child = ET.Element(annotation[0].tag)
            child.text = annotation[0].text
            children.append(child)
    else:
        position = 0
    pos.text = authored_position if authored_position is not None else str(position)
    annotation.append(pos)

    # if annotation has a parent, register it with parent -- except for
    # chemistry, where the parent's own authored <components active=
    # passive=> (expanded into its own <component> below, when it is
    # itself compiled) already carries its complete, real atom/bond
    # membership; aggregating children into it here as well would just
    # duplicate that with a second, plural <components> diagcess.js never
    # reads (see the <component> vs <components> note above annotate()).
    if not toplevel and not is_chemistry:
        components = parent.find('components')
        if components is None:
            components = ET.Element('components')
            parent.append(components)
        if active:
            component = ET.Element('active')
        else:
            component = ET.Element('passive')
        component.text = annotation.get('id')
        components.append(component)

    # descend the tree: recurse into nested <annotation> children as
    # before; chemistry's <components>/<neighbours> are expanded into
    # diagcess.js's own native shape instead of being copied through
    # as-authored (see the note above annotate()); anything else
    # non-annotation is copied onto the compiled element unchanged.
    for subelement in element:
        if subelement.tag is ET.Comment:
            continue
        if subelement.tag == 'annotation':
            annotate(subelement, diagram, parent=annotation, chem_index=chem_index,
                     id_scope=id_scope)
        elif subelement.tag == 'components':
            annotation.append(_expand_components(subelement, diagram, id_scope))
        elif subelement.tag == 'neighbours':
            annotation.append(_expand_neighbours(subelement, chem_index, diagram, id_scope))
        else:
            annotation.append(copy.deepcopy(subelement))

    # add parent element to this annotation
    if not toplevel:
        parents = ET.Element('parents')
        # Reuse the parent's own subject wrapper tag, the same way
        # <children> above does -- an atomSet (or the overall molecule)
        # parent must be referenced as grouped/atomSet, never active/atom,
        # and a plain active/grouped check here can't tell an atom-tagged
        # or bond-tagged chemistry parent apart at all.
        comp = ET.Element(parent[0].tag)
        comp.text = parent.get('id')
        parents.append(comp)
        annotation.append(parents)

    if element.get('sonify', 'no') == 'yes':
        sonification = ET.Element('sonification')
        annotation.append(sonification)
        ACTIVE = ET.Element('ACTIVE')
        ACTIVE.text = element.get('id')
        sonification.append(ACTIVE)

pronounciations = {
    'de-solve': 'D E solve',
    'define-shapes': 'define shapes',
    'angle-marker': 'angle marker',
    'area-between-curves': 'area between curves',
    'area-under-curve': 'area under curve',
    'grid-axes': 'grid axes',
    'implicit-curve': 'implicit curve',
    'parametric-curve': 'parametric curve',
    'plot-de-solution': 'plot D E solution',
    'riemann-sum': 'Riemann sum',
    'slope-field': 'slope field',
    'tick-mark': 'tick mark',
    'tangent-line': 'tangent line',
    'vector-field': 'vector field'
}

labeled_elements = {
    'label',
    'point',
    'xlabel',
    'ylabel',
    'angle-marker',
    'tick-mark',
    'item',
    'node',
    'edge'
}

label_subelements = {
    'm': 'math',
    'b': 'bold',
    'it': 'italics',
    'plain': 'plain',
    'newline': 'new line'
}

def diagram_to_speech(diagram, source_to_svg):
    element_num = 0
    for element in diagram.getiterator():
        # Comments and processing instructions have no tag/attributes to
        # speak of (literally: lxml raises if you try to .set() on one), and
        # they carry nothing worth narrating, so skip them like elsewhere.
        if isinstance(element, (ET._Comment, ET._ProcessingInstruction)):
            continue
        if element.tag == 'annotation':  # skip over annotations we have added
            continue
        if element.tag in label_subelements.keys():
            element.getparent().remove(element)
            continue
        attribs = copy.deepcopy(element.attrib)
        for attrib_name in list(element.attrib.keys()):
            element.attrib.pop(attrib_name)

        if element.tag == "diagram":
            element.set('ref', 'figure')
            intro = "This prefigure source file begins with a diagram having these attributes: "
        elif element.tag == "definition":
            element.set('ref', 'element-'+str(element_num))
            tag_speech = 'definition'
            intro = "A definition element defining " + element.text.strip()
        elif element.tag in labeled_elements:
            element.set('ref', 'element-'+str(element_num))
            tag_speech = pronounciations.get(element.tag, element.tag)
            label_text = label_to_speech(element)
            if len(label_text) > 0:
                if len(attribs) == 0:
                    intro = f"A {tag_speech} element with label {label_text}.  The element has no attributes."
                else:
                    intro = f"A {tag_speech} element with label {label_text}.  There are these attributes: "
            else:
                if len(attribs) == 0:
                    intro = f"A {tag_speech} element with no attributes."
                else:
                    intro = f"A {tag_speech} element with these attributes: "
            element.text = None
        else:
            element.set('ref', 'element-'+str(element_num))
            tag_speech = pronounciations.get(element.tag, element.tag)
            if len(attribs) == 0:
                intro = f"A {tag_speech} element with no attributes"
            else:
                intro = f"A {tag_speech} element with these attributes: "
        element.set("text", intro + attributes_to_speech(attribs))
        element_num += 1
        element.tag = "annotation"

        svg = source_to_svg.get(element, None)
        if svg is not None:
            svg_id = svg.get('id', None)
            if svg_id is not None:
                child = ET.SubElement(element, 'annotation')
                child.set('ref', svg_id)

#    log.error(ET.tostring(diagram, pretty_print=True))
    return diagram

def attributes_to_speech(attribs):
    strings = []
    for key, value in attribs.items():
        strings.append(f"{key} has value {value}")
    return ', '.join(strings)

def label_to_speech(element):
    strings = []
    if (element.text is not None and
        len(element.text.strip()) > 0):
        strings.append(element.text.strip())
    for child in element:
        child_speech = label_subelements.get(child.tag, child.tag)
        strings.append('begin ' + child_speech)
        strings.append(child.text.strip())
        strings.append('end ' + child_speech)
        if (child.tail is not None and
            child.tail.strip() is not None):
            strings.append(child.tail.strip())
    return ' '.join(strings)
