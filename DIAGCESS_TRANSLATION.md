# Towards a one-to-one translation between PreFigure and chemSpeech/diagcess annotations

**Status: design proposal, not yet implemented.** Companion to `ANNOTATIONS.md`
(phases 1-5 of which are done and this builds on) and `CHEMSPEECH_ATOMSETS.md`.
Both earlier documents deliberately kept PreFigure's molecule/reaction
annotation schema *shallower* than chemSpeech's own native diagcess output
("no `<neighbours>`, no per-bond connecting detail... more than a first
version of this feature needs"). This document asks the next question:
what would it take to make the two losslessly, mechanically translatable --
a real one-to-one mapping, not just "similar in spirit" -- and proposes a
concrete, phased way to get there.

## Architecture: two parallel outputs from chemSpeech

chemSpeech already has one route: molecule/reaction in, SVG + its own native
diagcess annotation XML out (`ChemistryScheduler.svg()` /
`getAnnotationsDoc()`, wired into `chem-api`'s `V2DiagramService`). This
document adds a second, parallel route: the same molecule/reaction in, but
CML + a PreFigure-annotation-schema XML out -- the schema this whole
document designs, with every gap below closed so the translation is
mechanical. PreFigure consumes *that* pair (CML it already knows how to
read, plus this new annotation XML pasted in as the diagram's own authored
`<annotation>` content) and generates SVG + diagcess annotations itself,
through its own existing rendering and `annotate()` pipeline -- the same
pipeline a hand-authored diagram already goes through today.

Why go this way rather than having chemSpeech just hand PreFigure a
finished SVG+diagcess pair directly: it gives a human a point to intervene.
chemSpeech's own output is finished, opaque SVG+annotations -- there's
nothing for a person to edit. The CML+PreFigure-annotation pair is instead
*source*: ordinary authored PreFigure XML a person can read, correct, or
extend by hand, with immediate, accessible output in PreFigure's own
playground, before (or instead of) ever touching chemSpeech again. This
also directly answers the "open question" an earlier draft of this
document left hanging about where a generator would get chemSpeech's real
`position` value from: it doesn't derive it from anything, including the
CML -- chemSpeech emits it directly as part of this new annotation XML,
the same way it emits every other attribute in the schema below.

**chemSpeech's native diagcess XML** (read directly from
`diagram-explorer/samples/data/amiderxn2.xml`, a real chemSpeech-generated
reaction) is a *flat* list of `<annotation speech="...">` elements, each
naming its subject with a typed wrapper:

```xml
<annotation speech="SRE_MSG_3">
  <atom type="Carbon">a2</atom>
  <parents><atomSet>as1</atomSet></parents>
  <position>2</position>
  <component><bond>b1</bond><bond>b2</bond><bond>b3</bond></component>
  <neighbours>
    <neighbour location="internal" speech="SRE_MSG_26">
      <atom type="Unknown">a1</atom>
      <via type="Connecting bond"><bond type="single">b1</bond><position>1</position></via>
    </neighbour>
    ...
  </neighbours>
</annotation>
<annotation speech="SRE_MSG_11">
  <atomSet type="Functional group">as1</atomSet>
  <parents><atomSet>as6</atomSet></parents>
  <position>1</position>
  <children><atom>a1</atom><atom>a2</atom><atom>a4</atom><atom>a3</atom></children>
  <component>
    <atom>a1</atom><atom>a2</atom><atom>a3</atom><atom>a4</atom>
    <bond>b1</bond><bond>b2</bond><bond>b3</bond>
  </component>
  <neighbours/>
</annotation>
<annotation speech="SRE_MSG_15">
  <bond type="single">b1</bond>
  <position>1</position>
  <component><atom>a1</atom><atom>a2</atom></component>
</annotation>
```

with reaction-level structure (`type="Reaction"`/`"Reactants"`/`"Products"`/
`"Molecule"` atomSets) expressed the same way, and a trailing
`<messages><language>en</language><message msg="SRE_MSG_N">text</message>
...</messages>` block resolving every `SRE_MSG_N` token.

**PreFigure's compiled output** (`packages/prefig/core/annotations.py`'s
`annotate()`, confirmed against
`packages/tests/snapshots/examples/extracted_from_docs/network-annotations.xml`)
is *also* a flat list of `<annotation id="..." speech2="...">` siblings:

```xml
<annotation id="mol-a2" speech2="Carbon, bonded to 1 hydrogen" kind="atom">
  <grouped>mol-a2</grouped>  <!-- or <active>/<passive>, depending on shape -->
  <position>2</position>
  <children>...</children>      <!-- only if this node has authored children -->
  <components>...</components>  <!-- same ids as children, wrapped differently -->
  <parents><active>mol-as1</active></parents>  <!-- at most one entry, ever -->
</annotation>
```

`kind=`, and any other non-`text` attribute on an authored `<annotation>`,
already passes straight through to the compiled element untouched
(`annotations.py` line ~79: `else: annotation.set(key, value)`) -- this is
the extensibility point phases 1-5 already lean on for `kind=`.

**What `diagcess.js` actually reads today**, checked directly (searching the
minified bundle at `Progressive/Production/diagram-explorer/diagcess.js` for
literal string tokens): `atom`, `bond`, `atomset`, `speech`, `speech2`,
`message`/`messages`/`msg`, `position`, `active`/`passive`/`grouped`. Not
`neighbours` or `component` by name, in this build. So those two fields are
forward-looking on chemSpeech's own side already -- not something today's
diagcess build actively navigates -- which matches what prompted this
document in the first place (PreFigure "does not yet use the full power of
diagcess"). Designing the wire format now does not require diagcess itself
to catch up first.

## What's already effectively one-to-one

- **The reaction/molecule hierarchy.** chemSpeech's `Reaction`/`Reactants`/
  `Products`/`Molecule`-typed atomSets and PreFigure's own
  `annotation_kind='reaction'` root + `kind="group"` reactants/products row +
  `kind="molecule"` per component (`ANNOTATIONS.md` phase 1, done) already
  describe the same structure. Only the vocabulary differs (Title Case type
  strings vs PreFigure's kebab-case `kind=`), not the shape.
- **Ring/functional-group/chain atomSets.** Already parsed from the same
  CML `<atomSet>` primitive on both sides (`CHEMSPEECH_ATOMSETS.md`); already
  carried through as `kind=` via `_atomset_kind`'s taxonomy.
- **`speech`/`SRE_MSG_N` vs `speech2`.** Not actually a gap: PreFigure's
  `speech2=` plain literal text is simply the already-fully-resolved form of
  what chemSpeech's `<messages>` block also ultimately resolves `SRE_MSG_N`
  down to. chemSpeech's own multi-locale handling already works by
  regenerating one fully-resolved *file per locale* (confirmed:
  `demo/amiderxn2-de.xml`, `-es.xml`, etc. in chemSpeech are separate whole
  documents, not one document with several `<messages>` blocks) -- exactly
  what PreFigure would also do. No translation work needed here at all.

## The real gaps

1. **Typed subject.** chemSpeech's `type=` on `<atom>` is the *chemical
   element* ("Carbon"), a different axis entirely from PreFigure's
   structural `kind=` ("atom"). A bond's `type=` is its order word
   ("single"/"double"). PreFigure has neither today, beyond burying the
   fact in `text=`'s prose.
2. **`<component>`.** No equivalent exists. PreFigure's `<components>` is
   *the authored tree's children*, not "what SVG elements does this
   atom/atomSet visually correspond to" -- a different concept that happens
   to look similar for the one case (an atomSet's children already being
   its own visual footprint) but diverges for atoms (whose membership is
   its *touching bonds*, something PreFigure's tree has no slot for at
   all). An atom or atomSet's membership splits cleanly into two kinds for
   diagcess's purposes -- *active* members (atoms, atomSets: independently
   navigable) and *passive* members (bonds: never independently navigable,
   only ever highlighted as part of something else) -- so this is better
   carried as two comma-separated id-list attributes, `active=`/`passive=`,
   on one element, not a nested list of typed `<atom>`/`<bond>` children.
   Bonds themselves don't need their own `<annotation>` entry at all for
   this -- they only ever show up as `passive=` members of whatever
   atom/atomSet they belong to, or as a `via=` reference on a `<neighbour>`.
3. **`<neighbours>`.** Nothing analogous exists on PreFigure's side.
4. **Shared-membership atoms, duplicated per context.** This is the exact,
   already-documented "Overlapping/multi-membership atomSets" case from
   `ANNOTATIONS.md`'s open questions, but reading a real example
   (`chemSpeech/demo/aspirin.xml`) corrects what chemSpeech actually does
   about it. It does *not* emit one annotation with a multi-entry
   `<parents>` list. It emits **two separate `<annotation>` entries** for
   aspirin's `a8` (shared between the ring and the ester group) -- one
   scoped to each atomSet's context, each with its own `<position>`
   (`2` under the ring, `1` under the ester), its own *locally-scoped*
   `<component>` (the ring copy's is `b6`/`b9`; the ester copy's is just
   `b11`), and its own `<neighbours>` with `location` flipped between the
   two copies (`a13` is `external` from the ring copy, `internal` from the
   ester copy; `a5`/`a7` are `internal` from the ring copy, `external` from
   the ester copy). So the real gap isn't that PreFigure's one-parent tree
   is too restrictive -- chemSpeech's own tree is exactly as restrictive,
   one parent per occurrence. The gap is that PreFigure's existing
   duplicate-under-both-parents workaround produces two *identical,
   unscoped* copies with unrelated ids, where chemSpeech's real copies are
   deliberately *different* (locally-scoped `<component>`/`<neighbours>`)
   and traceably the same underlying atom.
5. **A `<neighbour>` can have more than one bridging atom.** Found while
   building `examples/siramesine_diagcess_translation.xml` and
   `examples/aspirin_synthesis_diagcess_translation.xml` -- a fused- or
   spiro-ring boundary's `<neighbour>` isn't limited to one
   `<via type="Bridge atom">`; chemSpeech emits one per bridging atom, plus
   the shared bond, e.g. (verbatim from `demo/siramesine.xml`'s messages)
   "Fused via bridge atom Carbon 2, bridge atom Carbon 1 and shared double
   bond." (two bridge atoms) or aspirin_synthesis's ring-to-Reactants
   neighbour, which names five. The proposed `via=` attribute (one id) was
   designed around the simpler `via type="Connecting bond"`/`"Shared atom"`
   cases from aspirin and can only keep the first bridging atom -- a real
   information loss, not yet designed around.
6. **`<position>` is not recoverable from the CML PreFigure reads today.**
   An earlier draft of this document claimed position was "already
   effectively one-to-one" because both sides have a `<position>` with the
   same *meaning* (ordinal among a parent's children). Checking real data
   shows the *value* isn't recoverable: chemSpeech's own navigation-order
   numbering (`RichAtomSet.findPosition`, walking a properly-computed
   ring/chain traversal) and the atom-id order chemSpeech's CML writer
   (`AtomSetCmlWriter.toCml`) actually puts in each `<atomSet>`'s text
   content (CDK's raw, arbitrary atom-container order) are two independent,
   never-unified orderings of the same data. Confirmed mismatched on three
   different real atomSets from `demo/aspirin.cml`/`.xml` (e.g. the ring's
   CML order is `a2 a3 a8 a7 a5 a4`; its real position order is `a7(1) a8(2)
   a5(3) a3(4) a2(5) a4(6)`) and even at the atomSet-sibling level (CML
   lists `as1 as3 as2`; real positions are `as1=1 as2=2 as3=3`). The CML is
   the wrong place to fix this in anyway -- it exists primarily to drive
   PreFigure's *drawing*, and reordering or annotating it to also encode
   navigation order would entangle two unrelated concerns.

   The fix instead: `position=` becomes an explicit attribute on
   PreFigure's own *authored* `<annotation>` nodes -- the same kind of
   passthrough attribute as `element=`/`order=`/`title=`/`subject=`
   (Gap 1), supplied directly by chemSpeech's new output (see
   "Architecture" above), not a CML change at all. All three worked examples under
   `examples/` now carry it this way, copied straight from chemSpeech's own
   real `<position>` value for that node. Unlike Gap 1's attributes, though,
   this one isn't free: `annotate()` already builds a compiled `<position>`
   *child element* unconditionally, from an auto-incrementing sibling
   counter (`annotations.py` lines 91-108) -- the generic "every non-`text`
   attribute passes through" rule (used for Gap 1) would only add a same-
   named *attribute* alongside that child, not change the child's value,
   and the child is what diagcess actually reads. So `annotate()` needs one
   small, targeted change: when the authored node already carries
   `position=`, use that value for the compiled `<position>` child instead
   of the counter. Nothing in `molecule.py` needs to change for this at
   all (see "Architecture" above) -- chemSpeech's new parallel output
   supplies `position=` pre-computed, as part of the already-authored
   annotation XML a person pastes into their diagram; PreFigure never
   derives, infers, or second-guesses the number, it just reads the
   attribute. `molecule.py`'s own ring-detection fallback
   (`_ring_atom_sets`, `molecule.py:315-324`) is unaffected either way --
   it only ever runs for a bare CML molecule with no chemSpeech annotation
   XML supplied at all, where there's no real position to match in the
   first place.
7. **`annotate()`'s "grouped" test counts the wrong children.** Found by
   reading `annotations.py`'s `annotate()` in full (`annotations.py:81`):
   `if len(element) > 0:` decides whether an authored node is `"grouped"`
   versus `"active"`/`"passive"` (by `text=`'s presence) -- and it counts
   *every* XML child element, regardless of tag. Once an authored atom
   annotation carries a `<components>` and/or `<neighbours>` child (Gaps
   2/3), a leaf atom with no nested `<annotation>` children at all would
   still have `len(element) > 0`, and would be wrongly classified
   `"grouped"` instead of `"active"`. Whatever change implements Gaps 2/3's
   passthrough has to also narrow this test to count only `annotation`-
   tagged children.
8. **Nested `ref=`/`via=` ids need the same prefixing `annotate()` already
   gives top-level `ref=`.** `annotate()` turns an authored `ref=` into
   `id=` via `diagram.prepend_id_prefix(ref)` (diagram-instance-level
   prefix/suffix) -- but that only runs for the one `ref=` attribute
   `annotate()` itself reads per node. A `<components active= passive=>`'s
   id lists and a `<neighbours><neighbour ref= via=>`'s cross-references
   point at other nodes by the same kind of id, and need the identical
   treatment, or they won't resolve once a diagram has any id prefix/suffix
   active at all. A naive "deep-copy the whole non-`annotation` child
   verbatim" implementation of the Gaps 2/3 passthrough would silently skip
   this -- it has to walk those id-list/id-reference attributes explicitly
   and re-prefix each one, the same way the top-level `ref=` is handled.
9. **A fully-authored top-level annotation can be silently discarded by
   PreFigure's own default-tree mechanism.** Every `<molecule>`/`<reaction>`
   diagram unconditionally builds a default annotation tree and registers
   it under `base_id` via `diagram.push_to_annotation_branch`
   (`molecule.py:540`, inside `_build_rendering_and_annotations`, itself
   always called from `_render_structure`) -- intended, per the comment
   at `molecule.py:472-474`, so that "a bare `<annotation ref=\"{base_id}\"/>`
   ... still gets this full tree spliced in" for someone who doesn't want to
   author anything. But `annotate()`'s branch lookup
   (`diagram.get_annotation_branch(id)`, `annotations.py` around line 60)
   runs unconditionally too, keyed on the *same* prefixed id, and if found
   it substitutes that branch and returns immediately -- without ever
   reading the authored element's own attributes or children. So an
   authored top-level node that happens to share `ref=` with the diagram's
   own `id=` (exactly what all three `examples/*_diagcess_translation.xml`
   files currently do: `ref="mol"` under `<molecule id="mol">`, `ref="rxn"`
   under `<reaction id="rxn">`) has its real content silently thrown away
   and replaced by the chemSpeech-unaware default, with no error. This is
   precisely the collision the new integration invites, since naming the
   top annotation after the molecule itself is the obvious thing to do.
   The fix belongs in `annotate()`: only consult
   `get_annotation_branch` when the authored element is actually bare (no
   attributes beyond `ref=`, no children) -- matching the mechanism's own
   documented intent -- rather than whenever the id happens to match.
10. **No way to author both a simple and an expert-detail narration for one
    node.** Grepping `diagcess.js` directly (not assumption) shows
    `speech`/`speech2` are not duplicate names for the same text, as an
    earlier draft of this document concluded -- they are
    `SIMPLE_SPEECH`/`EXPERT_SPEECH`, a genuine verbosity toggle diagcess's
    own UI exposes, with clean bidirectional fallback
    (`EXPERT_MODE ? (speech2||speech) : (speech||speech2)`, confirmed in two
    separate `getMessage()` implementations in the bundle) -- so supplying
    only one is safe, but PreFigure's authored schema has no way to supply
    *both* for the same node today: `text=` always becomes `speech2=` only
    (`annotations.py`'s `sonify`/`speech2` handling, lines 139-144), never
    `speech=`. chemSpeech's new output would need a second attribute (e.g.
    `text2=`, mirroring `text=`) that `annotate()` passes through as
    `speech=`, so a node can carry a short, simple narration alongside the
    existing detailed one.

## Proposed representation

Keep PreFigure's existing `<annotation id= speech2= kind=...>` shape as the
base -- nothing about non-chemistry diagrams should have to change -- and
close the four gaps as follows.

### Gap 1: typed subject (free today, no compiler change)

chemSpeech's own analysis already has every fact needed (its native output
already carries the chemical element, the bond order, and the CML
`title=` string) -- its new PreFigure-schema output just needs to also set,
on each node:

- `element="Carbon"` on an atom annotation (it already calls
  `_element_name(atom['element'])` to build the default text -- just also
  `set()` it as an attribute);
- `order="single"`/`"double"`/`"triple"`/`"quadruple"` on a bond annotation
  (derived from the same `_BOND_ORDER_WORDS` lookup already used for text);
- `title="Isolated ring"` on an atomSet annotation, preserving chemSpeech's
  *original* CML `title=` string alongside PreFigure's own collapsed
  `kind="ring"` -- useful once a set's chemSpeech-native type matters for
  translation but PreFigure's own simplified taxonomy has already merged
  `"Isolated ring"`/`"Fused ring"`/`"Subring"` down to one `kind`.

Zero changes to `annotations.py`: this is exactly the existing
attribute-passthrough extensibility point already used for `kind=`.

### Gaps 2 & 3: `<components>` and `<neighbours>` (one small, generic compiler change)

chemSpeech's own existing `RichAtomSet`/`PositionVisitor` analysis already
has every fact these need: each atom's touching bonds that stay *internal*
to its own atomSet context (confirmed against real chemSpeech output
below, the same data its native `<component>` already carries), each
atomSet's full atom+bond membership, and -- for `<neighbours>`'s
`location="internal"/"external"` -- whether a neighbor atom shares an
atomSet with this atom (already computed for its native output's own
`location=`). Its new PreFigure-schema writer (see the chemSpeech phased
plan below) just needs to emit this as a literal `<components>` element
and a `<neighbours>` child element on each `<annotation>` node, for a
person to then paste into their PreFigure document as authored content.
`<components>` carries two comma-separated
id-list attributes, `active=`/`passive=`, rather than a nested list of
typed children -- membership splits cleanly into exactly those two kinds
for diagcess's purposes (atoms/atomSets are independently navigable;
bonds never are). Since a bond is always passive, it doesn't need its own
top-level `<annotation>` entry either -- dropped entirely from the worked
example below; a bond only ever shows up as a `passive=` member of
whatever atom/atomSet it belongs to, or as a `via=` reference on a
`<neighbour>`.

Confirmed directly against `chemSpeech/demo/aspirin.xml`'s real
`<component>` lists (one correction to an earlier draft of this document):
an atom's own membership excludes bonds that cross *out* of its atomSet --
e.g. `a7`'s real `<component>` is just `b5`/`b9`, never `b10` (the bond to
`a9`, crossing into the carboxylic acid group), even though `b10` touches
`a7`. The crossing bond shows up only in `<neighbours>`, marked
`location="external"`, never in `<components>`.

The one real obstacle: `annotate()`'s child-walk
(`annotations.py` line 125, `for subelement in element: annotate(subelement,
diagram, parent=annotation)`) currently assumes *every* child of an authored
node is itself meant to be compiled as a nested annotation -- it would try
to read `<components>`'s or `<neighbours>`'s (nonexistent) `ref=`/`text=`
attributes, log "An annotation has an empty attribute ref", and emit a
bogus `id="none"` entry.

The fix is generic, not chemistry-specific: teach `annotate()` to recognize
any child whose tag is not literally `annotation` and copy it straight onto
the compiled element unchanged, skipping the ref/text/recursion logic for
it entirely. This is backward compatible by construction -- today no
authored tree anywhere has a non-`annotation` child, so the new branch never
fires for any existing diagram (networks, repeat, grid-axes, riemann-sum,
...) -- and it is itself a reusable extensibility point for any future
module that wants to attach structured, non-recursive sub-data the same way
`sonify="yes"` already attaches a `<sonification>` block.

Proposed shape, emitted verbatim by chemSpeech's new output, pasted in by
a person as authored content:

```xml
<components passive="b2,b3"/>
<neighbours>
  <neighbour location="internal" ref="a3" via="b2" order="double"/>
  ...
</neighbours>
```

(`ref=`/`via=` here are bare CML atom/bond ids -- confirmed against
`molecule.py`'s own rendering code (`diagram.add_id(label_el,
atom['id'])`, `molecule.py:597`, and the equivalent bond-id call sites)
that individual atom/bond SVG elements are *never* `_scoped_id`-prefixed,
unlike atomSet groups and reaction components, which are -- so an
atomSet's own `ref=`/`via=` values do carry a prefix, e.g.
`active="a2,a3,a4,a5,a7,a8" passive="b2,b3,b4,b5,b6,b9"` for aspirin's ring
itself referencing its atoms/bonds by bare id, but a reaction's `<neighbour
ref="rxn-r1-as1">` pointing at a sibling atomSet does carry one. Gap 8
above is exactly this: whichever of these ids *is* prefixed still needs
`annotate()`'s `diagram.prepend_id_prefix` treatment, the same as a
top-level `ref=` already gets, or it won't resolve once any diagram-level
id prefix/suffix is active.)

**One naming caution worth flagging before this is built**: PreFigure's
compiler already auto-generates its own `<components>` child on a compiled
`<annotation>` -- the authored tree's children, wrapped in
`<active>`/`<passive>`/`<grouped>` elements (see the compiled shape above)
-- whenever that node has its own nested authored children. Reusing the
exact tag name `<components>` for this unrelated, chemistry-specific
membership list means a compiled atomSet annotation (which has both nested
authored atom children *and* its own passive bond membership) would carry
two sibling elements both named `<components>`: one with `active=`/
`passive=` attributes and no children, the other with no attributes and
`<active>`/`<passive>`/`<grouped>` children. Distinguishable, but a real
design smell -- worth resolving (probably by renaming this one, e.g.
`<members>`) before implementation, rather than living with the collision.

### Gap 4: shared-membership atoms (matches chemSpeech's existing duplication; no `annotate()` change needed)

An earlier draft of this document proposed merging multiple parents into
one node via a pre-attached `<parents>` child -- that was wrong, corrected
against the real `chemSpeech/demo/aspirin.xml` output above. The actual fix
is simpler: keep authoring the shared atom twice, once under each atomSet
it belongs to (exactly what PreFigure's tree already forces anyway), but
make each occurrence carry two things it doesn't today:

- `subject="a8"`, a new passthrough attribute (free, via gap 1's mechanism)
  naming the *real* underlying atom -- so a renderer or translator knows
  both occurrences highlight the same SVG element, even though they'll get
  different compiled ids;
- its own `<component>`/`<neighbours>` (gaps 2/3), computed exactly the same
  way as for a non-shared atom, but *relative to that occurrence's own
  atomSet context* -- which is what makes the two copies genuinely
  different rather than identical duplicates.

```xml
<annotation ref="a8" subject="a8" kind="atom" element="Carbon" text="Carbon 2">
  <components passive="b6,b9"/>
  <neighbours>
    <neighbour location="internal" ref="a5" via="b6" order="double" text="..."/>
    <neighbour location="internal" ref="a7" via="b9" order="single" text="..."/>
    <neighbour location="external" ref="a13" via="b11" order="single" text="..."/>
  </neighbours>
</annotation>
...
<annotation ref="a8-as3" subject="a8" kind="atom" element="Carbon" text="Carbon 1">
  <components passive="b11"/>
  <neighbours>
    <neighbour location="external" ref="a5" via="b6" order="double" text="..."/>
    <neighbour location="external" ref="a7" via="b9" order="single" text="..."/>
    <neighbour location="internal" ref="a13" via="b11" order="single" text="..."/>
  </neighbours>
</annotation>
```

No `annotate()` change needed beyond gaps 2/3's passthrough-copy --
`<parents>` stays exactly as `annotate()` already builds it today, one
entry from tree position, since each occurrence genuinely has only the one
authored parent it's nested under. `ref=` just needs to differ between the
two occurrences (`a8` vs `a8-as3` above), since `annotate()` uses `ref=` as
the compiled `id=` directly (`annotations.py` line 52-53) and two identical
`ref=` values on sibling-ish nodes would otherwise collide.

## Worked example, side by side

Three full worked examples, each a complete proposed-schema `<annotations>`
tree with real speech text resolved from the named molecule's own
chemSpeech output, live under `examples/`:
`aspirin_diagcess_translation.xml` (hand-built, the simplest case),
`siramesine_diagcess_translation.xml` (a fused/spiro ring system, built
mechanically by a translator script -- stress-tests Gap 4's duplication and
surfaced Gap 5 above), and `aspirin_synthesis_diagcess_translation.xml`
(a reaction, combining this proposal with the already-implemented
`rxn`/`r1`/`r2`/`p1`/`p2` convention from `ANNOTATIONS.md`). None of the
three is buildable against today's PreFigure -- see Gaps 2 & 3.

chemSpeech-native (aspirin's ring carbon `a2`, real ids, unmodified):

```xml
<annotation speech="Carbon 2">
  <atom type="Carbon">a2</atom>
  <parents><atomSet>as1</atomSet></parents>
  <position>2</position>
  <component><bond>b2</bond><bond>b3</bond></component>
  <neighbours>
    <neighbour location="internal" speech="...">
      <atom type="Carbon">a3</atom>
      <via type="Connecting bond"><bond type="double">b2</bond><position>1</position></via>
    </neighbour>
  </neighbours>
</annotation>
```

chemSpeech's new output, same information, in the proposed schema -- atom
ids stay bare (see Gap 8's note above on why), only the atomSet id carries
a prefix:

```xml
<annotation ref="a2" kind="atom" element="Carbon" position="2" text="Carbon, bonded to 1 hydrogen">
  <components passive="b2,b3"/>
  <neighbours>
    <neighbour location="internal" ref="a3" via="b2" order="double" text="..."/>
  </neighbours>
</annotation>
```

Once PreFigure compiles that authored node (pasted under `<molecule
id="mol">`), the result carries the same information `annotate()` already
produces for any other authored node today, with `ref="a2"` turned into
`id="a2"` and `<parents>` auto-built from tree position (the `<atomSet
ref="as1">` it's nested under, compiled to `mol-as1` by the same existing
mechanism) -- nothing in this last step is new.

Structurally identical content under different (but regular, mechanically
mappable) tag/attribute names -- a translator in either direction is a
field-rename exercise, not a redesign.

## Phased plan A: PreFigure (`annotations.py`/`annotate()`)

Given the architecture above, PreFigure never generates any of Gaps 1-6's
new vocabulary itself -- chemSpeech's new output supplies a fully-authored
tree, the same way a human author would. So none of this plan touches
`molecule.py`'s own default-tree generator (`_component_output` and
friends): that code stays exactly as-is, serving only its existing job,
the no-chemSpeech-annotation fallback for a bare CML molecule. Every step
below is in `annotations.py`.

1. **Gap 9 fix first, before anything else can be tested.** Narrow
   `annotate()`'s branch-splice check (`diagram.get_annotation_branch`,
   around `annotations.py` line 60) to fire only when the authored element
   is genuinely bare -- no attributes beyond `ref=`, no children -- not
   merely because its id happens to match the diagram's own `base_id`.
   Without this fix first, every other step is untestable: pasting in any
   real, fully-authored chemSpeech tree under the natural top-level
   `ref="mol"`/`ref="rxn"` would silently vanish, replaced by the default.
   Verify with a regression test: a bare `<annotation ref="mol"/>` still
   gets the default tree spliced in (existing behavior, must not break);
   a non-bare one with real children does not.
2. **Gap 6: `position=` passthrough to the compiled `<position>` child.**
   When an authored node carries `position=`, use that value instead of
   the auto-incrementing sibling counter (`annotations.py` lines 91-108).
   Small and targeted; backward compatible, since no existing authored
   tree sets `position=` today, so the counter still runs unchanged for
   every diagram that doesn't set it.
3. **Gaps 2/3/7/8: generic non-`annotation`-child passthrough, done
   correctly.** Teach `annotate()` to recognize any child whose tag is not
   literally `annotation` (i.e. `<components>`, `<neighbours>`) and copy it
   onto the compiled element, instead of recursing into it as if it were a
   nested annotation (today's behavior, which would log "An annotation has
   an empty attribute ref" and emit a bogus `id="none"` entry for each
   one). Fold in, in the same change, since they're all part of making
   this copy correct rather than silently wrong:
   - Gap 7: fix the `"grouped"` classification test (`annotations.py`
     line 81, `len(element) > 0`) to count only `annotation`-tagged
     children, not every child -- otherwise a leaf atom with a
     `<components>`/`<neighbours>` child is wrongly classified `"grouped"`.
   - Gap 8: walk `<components>`'s `active=`/`passive=` id lists and
     `<neighbours><neighbour ref= via=>`'s id-reference attributes, and
     apply `diagram.prepend_id_prefix` to each id the same way the
     top-level `ref=` already gets it -- a verbatim deep-copy would miss
     this and break cross-references on any diagram using an id
     prefix/suffix.
   Verify against every existing user of `push_to_annotation_branch`
   (`repeat.py`, `grid_axes.py`, `statistics.py`, `riemann_sum.py`) that
   nothing regresses -- none of them currently attach non-`annotation`
   children, so the new branch should be a no-op for all of them.
4. **Gap 10: a second, simple-detail narration attribute.** Add `text2=`
   (name open to bikeshedding -- mirrors `text=`), passed through as
   `speech=` the same way `text=` already becomes `speech=`/`speech2=`
   today (`annotations.py` lines 139-144), so a node can carry both a
   short narration and a detailed one, matching diagcess's own
   `SIMPLE_SPEECH`/`EXPERT_SPEECH` toggle.
5. **End-to-end verification against a real chemSpeech-generated
   reaction.** Once chemSpeech's new output exists (plan B below), take
   its real output for `aspirin_synthesis` (or reuse
   `examples/aspirin_synthesis_diagcess_translation.xml` once it's
   regenerated straight from that new output rather than this document's
   translator script), paste it under a `<reaction>` in a PreFigure
   document, build it, and hand-check the compiled result against
   chemSpeech's own native `amiderxn2.xml` shape, attribute for attribute --
   same approach `ANNOTATIONS.md` phase 5 used against
   `network-annotations.xml`. No live diagcess instance is available in
   this environment (same limitation `ANNOTATIONS.md` already notes), so
   this stays a structural comparison, not a real-diagcess-consumption
   test.

## Phased plan B: chemSpeech (new parallel output mode)

Today `ChemistryScheduler` exposes exactly two outputs from one enriched
structure: `getAnnotationsDoc()` (native diagcess XML) and `svg()`. This
plan adds a third, built from the *same* underlying `RichMolecule`/
`RichReaction` analysis (`PositionVisitor`, `RichAtomSet.findPosition`,
the existing `<component>`/`<neighbours>` computation already feeding the
native writer) -- no new chemistry analysis, just a new serialization of
facts chemSpeech already computes.

1. Confirm/locate where CML generation currently lives relative to
   `ChemistryScheduler` -- today's CLI path builds CML separately (not
   through `ChemistryScheduler`'s own public API the way
   `getAnnotationsDoc()`/`svg()` are); this plan needs CML reachable from
   the same object the new writer runs against, so it may need a small
   `getCml()`-style addition to `ChemistryScheduler` itself, mirroring the
   two methods that already exist.
2. Write a new annotation writer class -- e.g.
   `PrefigureAnnotationWriter`, parallel to the existing native writer,
   living alongside it under
   `enrich/annotations/` -- that walks the same rich-object tree the
   native writer does and emits the proposed schema instead: `ref=`
   (bare CML id for atoms/bonds, `_scoped_id`-style prefixed id for
   atomSets/components -- matching exactly what PreFigure's own
   `molecule.py` rendering assigns, confirmed by reading it directly, not
   assumed), `kind=`, `element=`/`order=`/`title=` (Gap 1), `position=`
   straight from `PositionVisitor`'s already-computed value (Gap 6),
   `<components active= passive=>` (Gaps 2/3, dropping bonds' own
   top-level entries entirely), `<neighbours>` (Gap 3, `location=`
   straight from the existing internal/external computation, collapsing
   multiple `<via type="Bridge atom">`s down to the first one per Gap 5's
   known limitation), `subject=` for a shared atom's second occurrence
   (Gap 4), and both `text=`/`text2=` (Gap 10, from whichever of
   `speech`/`speech2` the native path already resolves, or both if
   chemSpeech ever computes both itself).
3. Wire this into `ChemistryScheduler` as a new method alongside
   `getAnnotationsDoc()`/`svg()` (e.g. `getPrefigureAnnotationsDoc()`),
   and into the CLI app as a new output flag/mode, parallel to the
   existing one -- so this is reachable and testable standalone before
   `chem-api` depends on it at all.
4. Verify by round-tripping: run it against `aspirin`, `siramesine`, and
   `aspirin_synthesis` (the three molecules this design was validated
   against), and diff the result against the hand/mechanically-built
   `examples/*_diagcess_translation.xml` files -- those files should
   become redundant with, and replaceable by, this writer's real output
   once it exists, rather than a parallel hand-maintained translation.
5. Known, deliberately-not-fixed-here limitation to carry into this new
   writer unchanged, not silently corrected: the spiro/bridge-atom `-1`
   position-numbering bug, documented below under "Known issue to fix
   upstream, not here" -- fixing it is a separate piece of work from
   adding this output mode. (A second limitation in this category, a
   single/double bond speech-text mismatch, was found the same way and
   has since been fixed upstream -- see that same section.)

## Phased plan C: chem-api (new upload controller)

`chem-api`'s existing `UploadController`/`UploadService` (`POST /upload`,
`/v2/upload`) take an `Upload`, run it through a `DiagramService`
(`@Qualifier`-selected, currently only `"v2"` exists, implemented by
`V2DiagramService`), and return a `Diagram` whose `svg`/`annotations`
fields are built from `ChemistryScheduler.svg()`/`getAnnotationsDoc()`.
This plan adds a parallel route built the same way.

1. Add a `cml` field to the `Diagram` model (currently only `svg`/
   `annotations`, both `@Transient` strings) -- or, if `Diagram`'s shape is
   meant to stay a fixed "one finished diagram" record, a distinct
   response type instead; worth deciding deliberately rather than
   overloading `annotations` to sometimes mean "native diagcess XML" and
   sometimes "PreFigure-schema XML" depending on which endpoint produced
   it.
2. Add a new `DiagramService` implementation (e.g. `PrefigureDiagramService`,
   `@Qualifier("prefigure")` or similar, following `V2DiagramService`'s
   exact shape) whose `buildDiagram` calls plan B's new
   `ChemistryScheduler` method and the located/added CML output instead of
   `svg()`/`getAnnotationsDoc()`.
3. Add a new controller endpoint -- either a new `@PostMapping` on the
   existing `UploadController` (e.g. `/upload/prefigure`) injecting the new
   qualified `DiagramService`, or a small sibling controller following the
   same `@RequiredArgsConstructor`/`UploadService.upload(...)` delegation
   pattern -- reusing the existing quota/storage/tracing plumbing in
   `UploadService` unchanged, since none of that is specific to which
   `DiagramService` is selected.
4. Verify end to end: upload the same molecule through both routes, confirm
   the existing `/upload`/`/v2/upload` route is byte-for-byte unaffected,
   and confirm the new route's CML + PreFigure-annotation pair, pasted into
   a PreFigure document by hand, builds and matches plan A's step 5
   verification.

## Known issue to fix upstream, not here

Spiro- and bridge-atom position numbers in `<neighbour>` speech text are
sometimes wrong -- literally `-1` -- in both
`chemSpeech/demo/siramesine.xml` and `chemSpeech/demo/aspirin_synthesis.xml`
(e.g. siramesine's `as1`-to-`as7` neighbour: "Spiro atom Carbon -1 to Ring
with 6 elements."; aspirin_synthesis's ring-to-Reactants neighbour names
several "bridge atom Carbon -1"s). The correctly-numbered sibling of the
same neighbour relation, from the *other* atomSet's point of view, is often
present elsewhere in the same file (siramesine's `as3`-to-`as7` neighbour
says "Spiro atom Carbon 5", about the same real atom `a11`) -- so this
looks like chemSpeech computing the position relative to the wrong one of
the two atomSets it's describing, not a missing/unmappable value. A
chemSpeech-side bug to track down and fix upstream, out of scope here, and
preserved verbatim (not corrected) in
`examples/siramesine_diagcess_translation.xml` and
`examples/aspirin_synthesis_diagcess_translation.xml`.

### Fixed (2026-12-22): single/double bond speech mismatch

Several real `<neighbour>` entries used to carry "doubly bonded"/"double
bond" speech text for a bond whose actual CDK order was `single` --
specifically `b3`, `b4`, and `b9`, the three Kekule-single bonds of
aspirin's aromatic ring (e.g. `a2`'s neighbour over `b3` said "doubly
bonded to Carbon 6"). Root cause, confirmed: `Speech.java`'s bond
narration passed `bond.isAromatic()` as the `describe_bond` template's
"double" flag, so English claimed "double"/"doubly" for *any* aromatic
bond regardless of its real order. Every other locale used the same flag
but said "aromatic" instead of claiming an order (e.g. Dutch "aromatische
binding"); only English's template hardcoded "doubl{e|y}". Fixed in
`Speech.properties`/`Speech_full.properties` to say "aromatic"/
"aromatically" instead, matching the other locales.

Same day, as a follow-up: that aromaticity-aware wording is now hidden
behind a new `EnricherConfig#aromaticity()` flag (CLI: `-ar`/
`--aromaticity`), **off by default**. With the flag off (the default),
every bond -- aromatic or not -- is narrated by its real CDK order alone
(e.g. `b3`/`b4`/`b9` now say "single bonded"/"single bond", not
"aromatic"); the enriched CML's `<bondType dictRef="cdk:aromaticBond" />`
marker is likewise stripped by default, the same way `CmlWriter` already
strips every `<scalar>`. Pass `-ar` to restore the aromaticity-aware
wording and keep the marker. The example files
(`examples/{aspirin,siramesine,aspirin_synthesis}_diagcess_translation.xml`)
have been regenerated from the real writer's default (non-`-ar`) output,
so they show real-order narration throughout, with no aromatic wording
anywhere and no `<bondType>` in their (not-shown-here) CML counterpart.

### Fixed (2026-12-22): a reaction's own atom/bond ids never matched their real SVG element

Found by inspecting a real built diagram's rendered SVG/browser DOM
directly, not just chemSpeech's native XML (which says nothing about
SVG ids): `molecule.py`'s own reaction-rendering code
(`_lay_out_components`/`_translate_component`) renames every atom's and
bond's id with a bare `r1-`/`r2-`/`p1-`/`p2-` prefix -- one flat level,
never chained through the reaction's own `"rxn-"` ancestor prefix --
before drawing it, so reactant 1's bond `b4` is rendered as SVG id
`...-r1-b4`, never `...-b4`. `annotate()` never added that scope to its
own compiled output at all -- every `<component>`/`<neighbours>`'s
`<via>`/atom-wrapper text stayed bare `...-b4` -- so **every reactant/
product atom and bond was unreachable for highlighting or zooming in a
reaction diagram**, regardless of diagram size: `Molecule.combine_()`'s
`svg.getElementById()` lookup simply never found a match. This was the
real, practical form of the "reaction annotation... incorrect ids" issue
that prompted the `<children>` fix above, and strictly more serious than
it (a molecule-level diagram was never affected -- its atoms/bonds are
never scoped at all).

Fixed in `annotations.py` by building one id -> scope lookup
(`id_scope`, via `_build_bond_index`/`_scoped`) from the authored tree
up front, then consulting it for every individual atom/bond id at the
point it becomes output text -- not a single scope inherited top-down
through the tree walk, since one node (the reaction root, or its
reactants/products group) lists atoms/bonds from *several* different
reactant/product molecules at once in its own single `<components
active= passive=>`, each needing its own distinct answer no single
inherited value could give. AtomSet ids needed no fix: an atomSet's own
authored `ref=` already spells out its full ancestor chain directly
(`rxn-r1-as1`, not bare `as1`), and real rendering already honors that
chain via `_scoped_id`, confirmed by diffing a real `prefig build` of
`aspirin_synthesis_diagcess_translation.xml`'s actual output SVG against
its own compiled annotations, not just this repo's own Python-only
compile-and-compare harness.

## Open question this doesn't resolve

Whether a future diagcess actually *wants* `<component>`/`<neighbours>` in
this exact shape, or some other one, is genuinely open -- this document
proposes the shape that makes translation from chemSpeech's already-shipping
format mechanical, on the theory that mechanical translatability is itself
the design goal, not a guess at diagcess's future UI needs. If diagcess's
own roadmap for consuming these fields turns out to want something
different, this shape is cheap to adjust *because* it's additive and
newly-introduced -- unlike `kind=`/`speech2=`/`position`, nothing here is
load-bearing for any diagram that isn't a molecule or reaction yet.

(The previous version of this paragraph flagged *how* a generator would
ever get chemSpeech's real `position` value as unresolved. Settled now --
see "Architecture" above: chemSpeech emits it directly as part of the new
parallel annotation-XML output, nothing derives or looks it up.)
