$( Tiny Metamath database for unit tests (adapted from the demo0.mm style). $)
$c ( ) -> wff |- $.
$v ph ps ch $.

$(
###############################################################################
  CLASSICAL LOGIC
###############################################################################
$)

$(
#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#
  Implication
#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#
$)

wph $f wff ph $.
wps $f wff ps $.
wch $f wff ch $.

$( Implication is a wff. $)
wi $a wff ( ph -> ps ) $.

$(
=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
  Axioms
=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
$)

$( Axiom Simp. $)
ax-1 $a |- ( ph -> ( ps -> ph ) ) $.

$( Axiom Frege. $)
ax-2 $a |- ( ( ph -> ( ps -> ch ) ) -> ( ( ph -> ps ) -> ( ph -> ch ) ) ) $.

${
  min $e |- ph $.
  maj $e |- ( ph -> ps ) $.
  $( Modus ponens. $)
  ax-mp $a |- ps $.
$}

$( A definition-like axiom (for classification tests). $)
df-test $a |- ( ph -> ph ) $.

$( Some other provable axiom. $)
foo-ax $a |- ( ps -> ps ) $.

$( A syntax theorem: an implication wff built from two wffs (normal proof). $)
wii $p wff ( ph -> ( ps -> ph ) ) $= wph wps wph wi wi $.

$( Inference from ax-1: normal proof, with $e hypothesis. $)
${
  a1i.1 $e |- ph $.
  a1i $p |- ( ps -> ph ) $=
    wph wps wph wi a1i.1 wph wps ax-1 ax-mp $.
  $( The same inference with a compressed proof that cites the $e hypothesis. $)
  a1ic $p |- ( ps -> ph ) $=
    ( wi ax-1 ax-mp ) ABADCABEF $.
$}

$( Identity, compressed proof with Z backreferences (from set.mm `id`). $)
id $p |- ( ph -> ph ) $=
  ( wi ax-1 ax-2 ax-mp ) AAABZBZFAACAFABBGFBAFCAFADEE $.

$(
-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-
  Derived
-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-.-
$)

$( Uses id and the definition. $)
idd $p |- ( ph -> ph ) $=
  ( id ) AB $.

$(
###############################################################################
  SUPPLEMENTARY MATERIAL (USERS' MATHBOXES)
###############################################################################
$)

$(
#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#
  Mathbox for Test User
#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#*#
$)

$( A mathbox theorem; its label list cites df-test, id, foo-ax and idd. $)
mbthm $p |- ( ph -> ph ) $=
  ( df-test id foo-ax idd ) AB $.
