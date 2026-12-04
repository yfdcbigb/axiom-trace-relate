#!/usr/bin/env bash
# Regenerate the official axiom oracle (validation/oracle/metamath_trace_back_raw.txt.gz).
# Needs a C compiler (Linux/macOS). Used once by the maintainer; Windows users can rely on the committed .gz.
# metamath-exe commit 580b4bd5ae6f2a0d746398b0033cddccba1b418b, set.mm commit e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33.
set -euo pipefail
WORK=${1:-oracle-work}
MMEXE=580b4bd5ae6f2a0d746398b0033cddccba1b418b
SETMM=e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33
JOBS=${JOBS:-5}
mkdir -p "$WORK" && cd "$WORK"
[ -d metamath-exe ] || git clone https://github.com/metamath/metamath-exe.git
git -C metamath-exe checkout -q "$MMEXE"
(cd metamath-exe && gcc -O2 -o ../metamath src/*.c -lm)
[ -f set.mm ] || curl -fsSL -o set.mm "https://raw.githubusercontent.com/metamath/set.mm/$SETMM/set.mm"
echo "dc5ae229d8c4b6d0b97111d6c527b2a87739222bd5625772b05a5caddf6ed4b0  set.mm" | sha256sum -c -
printf 'read set.mm\nset scroll continuous\nset width 9999\nshow labels * /all\nquit\n' | ./metamath > labels_raw.txt
python3 - "$JOBS" <<'PY'
import re, sys
n = int(sys.argv[1])
t = open('labels_raw.txt', encoding='latin1').read()
t = t.split('The labels that match', 1)[1]
labs = re.findall(r'\d+ (\S+) \$p', t)
open('p_labels.txt', 'w').write('\n'.join(labs) + '\n')
for i in range(n):
    cmds = ['read set.mm', 'set scroll continuous', 'set width 9999']
    cmds += [f'show trace_back {l} /axioms /essential' for l in labs[i::n]] + ['quit']
    open(f'cmds{i}.txt', 'w').write('\n'.join(cmds) + '\n')
print(len(labs), 'labels')
PY
for i in $(seq 0 $((JOBS-1))); do ./metamath < cmds$i.txt > part$i.txt 2>&1 & done; wait
python3 - <<'PY'
import re, glob
blocks = {}
for f in sorted(glob.glob('part*.txt')):
    for m in re.finditer(r'MM> Statement "([^"]+)" assumes the following axioms \(\$a statements\):\n  ([^\n]*)\n', open(f, encoding='latin1').read()):
        blocks[m.group(1)] = m.group(2)
order = open('p_labels.txt').read().split()
assert all(l in blocks for l in order), 'missing labels'
with open('metamath_trace_back_raw.txt', 'w') as o:
    o.write('# metamath-exe commit 580b4bd5ae6f2a0d746398b0033cddccba1b418b (Metamath - Version 0.200.pre 17-Aug-2026), built from source on Linux\n')
    o.write('# set.mm commit e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33 sha256 dc5ae229d8c4b6d0b97111d6c527b2a87739222bd5625772b05a5caddf6ed4b0\n')
    o.write('# command per $p label: show trace_back <label> /axioms /essential  (set width 9999)\n')
    for l in order:
        o.write(f'MM> Statement "{l}" assumes the following axioms ($a statements):\n  {blocks[l]}\n')
print(len(order), 'blocks written')
PY
gzip -kf metamath_trace_back_raw.txt