# Video description (YouTube / Devpost)

## Title

Axiom Trace: which axioms does a Metamath theorem really need? (Relate graph demo, 1:54)

## Description

Metamath machine-checks every proof in set.mm, but which axioms does a theorem really rest
on? Axiom Trace loads all 48,591 theorems, 126 axioms and 922,775 proof edges ("the proof
of A uses B") of set.mm into one Relate graph store that ships with the repository, and
answers that question with graph queries.

Chapters (all footage is live terminal output):
0:00 The question, and the relate CLI opening the store directly (no Python needed)
0:19 Plain-English search over the theorems, with a "uses choice" column
0:30 axiomtrace why zorn ax-ac2: where Zorn's lemma gets the axiom of choice, a 4-hop proof chain, every hop re-checked
0:45 axiomtrace axioms zorn: the axiom set recomputed live in the graph (22 axioms, equal to the stored set); axiomtrace impact ax-ac2: 339 theorems depend on ax-ac2
1:03 Claude Code calling the axiomtrace MCP tools live
1:25 "Without choice" questions: search alone returns 29/100 choice-dependent hits, with the graph filter 0/100
1:36 Ground truth from Metamath's own program (metamath-exe): the axiom sets of all 48,591 theorems match; honest limits: vector search recall@10 57%, hybrid 47% (30 questions, trend only)

No API key needed. Code, store and setup: https://github.com/yfdcbigb/axiom-trace-relate

Data: Metamath set.mm (public domain, CC0). Built for the Relate hackathon.

The subtitles were written with AI help. Every frame of the demo video is real output of
the project running; the recording and editing were directed by the author (Jun Yin), with
Claude Code writing the capture and edit scripts. Subtitles only, no voiceover or music.

## Notes for the uploader

- The chapter times above are the real segment starts of the assembled cut of 2026-12-06
  19:14 (Beijing time, UTC+8), from `axiom-trace-demo.report.json` (`segments[].start`,
  rounded down to the second; total 1:54.47). Re-check them if the video is re-assembled.
- Upload `axiom-trace-demo.srt` as an English caption track as well (the subtitles are
  also burned in).
- Visibility: public or unlisted, no login or payment needed to view (rules, section 4).
- All material is the project's own: terminal footage, cards drawn by `video/assemble.py`,
  the chain image rendered by `scripts/render_chain_png.py`; no third-party images, footage
  or music.
