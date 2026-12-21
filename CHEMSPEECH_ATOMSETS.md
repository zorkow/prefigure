# chemSpeech: writing `<atomSet>` into CML output

**Status: done in `Progressive/Production/chemSpeech`, uncommitted there.**
Companion to `ANNOTATIONS.md` in this repo -- this is phase 4 of that
document's phased plan, written up for whoever wires chemSpeech into its
other consumers (chem-api, progressive-frontend) next.

## What changed, and where

All changes are in `Progressive/Production/chemSpeech`, not this repo:

- **New**: `lib/src/main/java/com/progressiveaccess/rich/chemistry/enrich/
  annotations/AtomSetCmlWriter.java`. A small utility,
  `AtomSetCmlWriter.appendAtomSets(Document cmlDoc, RichMolecule structure,
  EnricherConfig config, ULocale locale)`, that walks
  `structure.getAllAtomSets()` (every ring, aliphatic chain, functional
  group and reaction component chemSpeech's existing analysis already
  found -- the same collection `AnnotationEnricher.atomSets()` already
  walks to build the diagcess-XML output) and appends one real CML
  `<atomSet>` element per set to `cmlDoc`'s root, as a sibling of
  `<molecule>`.
- **Modified**: `app/src/main/java/com/progressiveaccess/chemapp/App.java`.
  `generate()` now also builds a CML document from the exact
  `IAtomContainer` the scheduler analysed
  (`chemistryScheduler.getRichStructure().getStructure()`, not the original
  pre-processing `container` variable -- see "A subtlety" below), enriches
  it via `AtomSetCmlWriter`, and writes it out alongside the existing SVG
  and annotation-XML outputs.
- **Modified**: `app/src/main/java/com/progressiveaccess/chemapp/
  FileHandler.java`. `buildXom()` (CDK `IAtomContainer` -> CML XOM
  `Document`) existed already but was dead code -- nothing called it
  before this. Exercising it for the first time surfaced a real, pre-existing
  bug: `builder.build(cmlcode, "")` (an empty base URI) throws `Double
  slash (//) in path` while parsing CDK's own freshly-written CML string
  back into XOM, because XOM tries to resolve `""` against the JVM's
  working directory. Fixed by parsing from a `Reader`
  (`builder.build(new StringReader(cmlcode))`) instead, which has no base
  URI to resolve at all. Also switched from cmlxom's `CMLBuilder` to a
  plain `nu.xom.Builder` -- no DTD validation is needed for this internal
  round-trip, and `CMLBuilder`'s DTD-aware entity resolution was a second,
  separate way the same empty-base-URI value could misbehave. This same
  dead code, with the same bug, still exists verbatim in
  `legacy/cmlspeech/base/CmlEnricher.buildXom()` -- not touched, since
  nothing calls it there either, but worth knowing if that path is ever
  revived too.

## Why this, not a new output format

This reuses CML's own `atomSet` element
(https://www.xml-cml.org/schema/schema3/schema.xsd), the same mechanism
`legacy/cmlspeech`'s `CmlEnricher.appendAtomSets()`/`RichAtomSet.getCml()`
already used (against `org.xmlcml.cml.element.CMLAtomSet`, confirmed by
reading `cmlxom`'s actual sources). `AtomSetCmlWriter` produces the
equivalent output directly as a plain `nu.xom.Element`, rather than going
through cmlxom's `CMLAtomSet`/`CMLAtom` object model -- the real serialized
shape (confirmed from `cmlxom`'s own `AbstractAtomSet.addAtomId()`) is just
an `id`/`title`/`size` plus the member atom ids as whitespace-separated
text content, which is simpler to emit directly than to round-trip through
cmlxom's atom-lookup API (which wants real `CMLAtom` XOM elements, not CDK
`IAtom`s). See `ANNOTATIONS.md` for the full reasoning. No new schema, no
new id scheme -- chemSpeech only needs to reference its own CML `atom/@id`
values, which is exactly what both the legacy and current code already do.

## Real output

Attribute per `<atomSet>`:

| attribute   | source                                             | always present? |
|-------------|-----------------------------------------------------|------------------|
| `id`        | `RichAtomSet.getId()` (`asN`, minted by chemSpeech)  | yes |
| `title`     | `RichAtomSet.getType().getName()`                    | yes |
| `size`      | member count                                          | yes |
| *(content)* | member atom ids, whitespace-separated                 | yes |
| `condensed` | `atomSet.accept(new StructuralFormulaVisitor(false))` | yes (local, no network) |
| `formula`   | `atomSet.getMolecularFormula()`                       | yes (local, no network) |
| `name`      | `atomSet.accept(new NameVisitor(locale, addExpert))`  | only if resolved -- see below |

`title` is one of chemSpeech's existing `RichAtomSet.RichSetType` values:
`Aliphatic chain`, `Fused ring`, `Isolated ring`, `Subring`, `Molecule`,
`Functional group`, `Reaction group` (the last is new since the
`legacy/cmlspeech` taxonomy -- it covers a merged reaction's own
reactant/product components, see below).

`name` depends on `EnricherConfig.addExpert()` (the flag `App.java` already
derives from the CLI's `-rn`/`remote_names` option) and on the set's type:

- a **functional group**'s name comes from a local SMARTS-name lookup
  (`NameVisitor.visit(RichFunctionalGroup)`), present with or without
  `addExpert` -- confirmed in the sample output below (`"Ester"`,
  `"Carboxylic acid"`, `"Hydroxyl"`, `"Methyl"`, no network call, no
  `-rn` flag used).
- a **ring/chain/molecule-component**'s name needs a real remote lookup
  (`Spider.getName(...)`, NIH Cactus-equivalent) and `addExpert=true`;
  without it, `name` is simply absent for those (confirmed: none of the
  sample's `Isolated ring` sets below carry a `name`).
- a **reaction component** (`Reaction group`)'s `name` is whatever
  `ReactionReader` already resolved while merging (a real name, or its own
  structural-formula fallback) -- present regardless of `addExpert`, since
  it's reusing an existing value, not making a fresh call. Without `-rn`
  this fallback text can look like a jumbled atom-symbol listing (see the
  sample below) rather than a real compound name -- that's chemSpeech's
  existing naming behaviour, not something this change affects.

## How to run it

```
cd Progressive/Production/chemSpeech
./gradlew :chemapp:run -PmolDir=/resources/input/reactions -Pmol=aspirin_synthesis.rxn
```

(`molDir` is resolved as `<repo-root>$molDir`, so it needs the leading
slash and a path relative to the chemSpeech repo root -- an actual
absolute filesystem path does not work, since `new File(rootDir,
"/tmp/...")` on Unix concatenates rather than overriding.) Output lands in
`../demo` (the `run` task's default `--directory`): now a `.svg`, a
`.xml` (diagcess annotations), and -- new -- a `.cml`
(`demo/aspirin_synthesis.cml`) with every `<atomSet>` appended to the root.

## Resolved: `.rxn` now gets real, `<reaction>`-rooted CML output

(Originally logged here as an unresolved subtlety -- the history below is
kept for context; the gap it describes is now closed.)

`ReactionReader.read()` (used for a `.rxn` file) merges every
reactant/product into **one flat `IAtomContainer`**, tagging each atom's
reactant/product role and ordinal as a custom
`com.progressiveaccess.reaction.tag` scalar property -- this is how
chemSpeech's own ring/functional-group detection already wants to work
(across the whole reaction at once), and that part is unchanged. What
*was* missing: `AtomSetCmlWriter` alone only ever serialized that merged
container as a single flat `<molecule>`, with a `ReactionTag` scalar per
atom instead of real CML reaction structure.

chemSpeech's `lib` module now has `ReactionCmlWriter`
(`lib/src/main/java/com/progressiveaccess/rich/chemistry/enrich/
annotations/ReactionCmlWriter.java`), which splits the merged container
back out by `ReactionTag` (the internal analysis still runs on the merged
container throughout; this only affects serialization) and writes:

```
<reaction xmlns="http://www.xml-cml.org/schema">
  <reactantList>
    <reactant><molecule>...</molecule></reactant>
    ...
  </reactantList>
  <productList>
    <product><molecule>...</molecule></product>
    ...
  </productList>
</reaction>
```

Two things worth noting about this shape, since they weren't obvious going
in:

- **`<reaction>` as the document root, with no `<cml>`/`<reactionList>`
  wrapper.** CML permits several of its own elements -- `<molecule>`,
  `<reaction>`, `<cml>` -- as the document element; a bare `<reaction>` is
  exactly parallel to the bare `<molecule>` a plain (non-reaction) run
  already produces. `<cml><moleculeList>/<reactionList>` (the shape
  `resources/input/reactions/aspirin_synthesis.cml`, hand-authored, uses)
  is only needed when several reactions in one document need to *share* a
  molecule via `<molecule ref="...">`; chemSpeech only ever writes one
  reaction per file, so each `<reactant>`/`<product>` just holds its own
  `<molecule>` content directly -- no ids, no refs. (Confirmed this is a
  real CML convention, not a shortcut: PreFigure's own `_resolve_component`
  in `packages/prefig/core/molecule.py` explicitly supports both forms,
  and documents the ref form specifically as "the real CML convention,
  used when several reactions share a `<moleculeList>`".)
- **Per-component atomSet placement**: each `<atomSet>` chemSpeech finds
  (ring, chain, functional group) is attached under whichever single
  `<reactant>`/`<product>`'s atoms strictly and wholly contain it. A set
  spanning more than one component, or exactly equal to one whole
  component -- chemSpeech's own "Reaction group" sets for a whole side or
  the whole reaction -- has nowhere single to attach and is skipped:
  PreFigure's own `<reaction>` parsing already computes that
  reactant/product/reaction-level grouping itself (see `ANNOTATIONS.md`),
  so chemSpeech only needs to supply the finer-grained chemistry.

Verified end to end (both the chemSpeech build/CLI run and a PreFigure
build via `poetry run prefig build`): the output SVG groups each atomSet
correctly under PreFigure's own `r1`/`r2`/`p1`/`p2` reactant/product
numbering (e.g. `rxn-r1-as1`, `rxn-p2-as6`), matching a hand-spliced
reference build atom-for-atom.

This also works when the CML is pasted *inline* inside a PTX `<reaction>`
tag (needed for the playground, which has no filesystem for `src=` to
resolve against -- see the playground note below) -- including the
slightly odd case where the inline CML's own root is also named
`<reaction>`, same as the wrapping PTX tag; `_find_first`'s fallback to a
recursive `reactantList`/`productList` search (in
`_reaction_roles`) resolves the ambiguity correctly regardless.

**The chemSpeech/playground loop is not yet closed**: the playground's
Pyodide compiler (`packages/playground/src/worker/compiler.ts`) loads a
vendored wheel, `prefig-0.7.12-py3-none-any.whl`, not the live
`packages/prefig` source tree -- so testing this in the playground still
needs that wheel rebuilt first.

## Sample output

`examples/salicylic_acid_enriched.cml` (plain molecule, direct chemSpeech
output, no splicing): every functional group correctly named with no
network access --

```xml
<atomSet id="as1" title="Isolated ring" size="6" condensed="C C C C C C" formula="C6">a4 a6 a5 a7 a9 a8</atomSet>
<atomSet id="as3" title="Functional group" size="1" condensed="O" formula="O" name="Hydroxyl">a10</atomSet>
<atomSet id="as2" title="Functional group" size="3" condensed="O C O" formula="CO2" name="Carboxylic acid">a1 a2 a3</atomSet>
```

`examples/aspirin_synthesis_enriched.cml` (the full reaction, after the
splicing workaround above -- real reactant/product `<molecule>` elements,
each with its own rings/functional groups attached):

```xml
<molecule id="m0">
  ...
  <atomSet id="as1" title="Isolated ring" size="6" .../>
  <atomSet id="as3" title="Functional group" size="1" name="Hydroxyl">a10</atomSet>
  <atomSet id="as2" title="Functional group" size="3" name="Carboxylic acid">a1 a2 a3</atomSet>
</molecule>
```

`examples/aspirin_synthesis.cml` is kept alongside, unmodified, for diffing.

And, for completeness -- `.rxn`-direct output (`demo/aspirin_synthesis.cml`
in the chemSpeech repo, gitignored there, not copied into this repo since
it's the shape described as a known gap above, not something to build on
yet): the flattened, `ReactionTag`-tagged single `<molecule>`, where the
reactant/product components themselves show up as `Reaction group`
atomSets:

```xml
<atomSet id="as11" title="Reaction group" size="10" formula="C7O3"
         name="O H C O C C H C H C H C H C O H">a2 a3 a10 a4 a6 a5 a7 a9 a1 a8</atomSet>
```

(That jumbled `name` is `ReactionReader`'s own pre-existing no-remote-lookup
fallback, not a new bug -- see the `name` row above.)

## Open follow-ups for the next integration step

- **Resolved**: all CML-generation logic now lives in `lib`, not just
  `AtomSetCmlWriter`. A new entry point,
  `lib/src/main/java/com/progressiveaccess/rich/chemistry/enrich/
  annotations/CmlWriter.java`, exposes `build(RichMolecule, EnricherConfig,
  ULocale)` -- the plain-molecule-vs-reaction dispatch that used to live in
  `App.generate()` -- plus `buildXom(IAtomContainer)` (moved verbatim from
  `app`'s `FileHandler`). `ReactionCmlWriter` moved into the same `lib`
  package alongside it (see above). `chemapp`'s `App.java` now just calls
  `CmlWriter.build(...)`; chem-api can call the exact same method once
  chemSpeech's `chemspeech` Maven artifact is republished -- it already
  depends on `cdk-bundle` and gets `nu.xom` transitively, so no new
  dependency is needed on its side. Not yet done: actually wiring
  `CmlWriter` into chem-api's `V2DiagramService`/`Diagram` model (no `cml`
  field exists there yet).
- Nothing here was run with `-rn`/`remote_names` (no network access
  assumed for this round) -- rings/chains/molecule-level `name`s from a
  real remote lookup haven't been exercised, only the local,
  SMARTS-catalogue functional-group names have.
