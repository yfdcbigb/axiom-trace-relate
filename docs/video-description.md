# Video description (YouTube / Devpost)

For the demo video V2: https://youtu.be/0VURagKWWUA (1:52, uploaded 2026-12-11; script
`docs/video-script-v2.md`, plan `video/segments-v2.json`).

## Title

Axiom Trace: which axioms does a Metamath theorem really need? (Relate graph demo, 1:52)

## Description

Metamath machine-checks every proof in set.mm, but which axioms does a theorem really rest
on? Axiom Trace loads all 48,591 theorems, 126 axioms and 922,775 proof edges ("the proof
of A uses B") of set.mm into one Relate graph store that ships with the repository, and
answers that question with graph queries.

Chapters (terminal shots are live output; the two image cards are screenshots of the
project's own graph explorer):
0:00 The question, and the relate CLI opening the store directly (no Python needed)
0:16 Plain-English search finds Zorn's lemma; look-alikes differ: zorng needs no choice, zorn does
0:27 axiomtrace why zorn ax-ac2: where Zorn's lemma gets the axiom of choice, a 4-hop proof chain; the graph explorer's zorn vs zorng view
0:39 axiomtrace axioms zorn: the axiom set recomputed live in the graph (22 axioms, same as stored); axiomtrace impact ax-ac2: 339 theorems depend on ax-ac2, also drawn by the graph explorer
0:59 Claude Code calling the axiomtrace MCP tools live
1:18 "Without choice" questions: search alone returns 29/100 choice-dependent hits, with the graph filter 0/100; axiomtrace audit-claims: set.mm's comments make 1,886 axiom claims, 24 of the 1,740 audited disagree with the graph (AI-classified, not human-reviewed)
1:38 Fresh-clone check with axiomtrace verify --store against Metamath's own program (metamath-exe): all 48,591 theorems match; honest limits: vector search recall@10 57%, hybrid 47% (30 questions, trend only)

No API key needed. Code, store and setup: https://github.com/yfdcbigb/axiom-trace-relate
Graph explorer (no install): https://yfdcbigb.github.io/axiom-trace-relate/explorer/

Data: Metamath set.mm (public domain, CC0). Built for the Relate hackathon.

The subtitles were written with AI help. Every frame of the demo video is real output of
the project running; the recording and editing were directed by the author (Jun Yin), with
Claude Code writing the capture and edit scripts. Subtitles only, no voiceover or music.

## Notes for the uploader

- The chapter times above are the real segment starts of the assembled V2 cut of
  2026-12-11, from `axiom-trace-demo-v2.report.json` (`segments[].start`, rounded down to
  the second; total 1:52.13). Shots are grouped so every chapter is at least 10 s long
  (YouTube's minimum): `why` + zorn-vs-zorng card at 0:27 (card at 0:35), `axioms` +
  `impact` + impact card at 0:39 (0:47, 0:55), `constraint-demo` + `audit-claims` at 1:18
  (audit at 1:27), `verify --store` + end card at 1:38 (end card at 1:47). Re-check them if
  the video is re-assembled.
- Upload `axiom-trace-demo-v2.srt` as an English caption track as well (the subtitles are
  also burned in).
- Visibility: public or unlisted, no login or payment needed to view (rules, section 4).
- All material is the project's own: terminal footage, cards drawn by `video/assemble.py`,
  the two image cards are committed screenshots of the project's graph explorer
  (`docs/img/explorer-zorn-vs-zorng.png`, `docs/img/explorer-impact-ax-ac2.png`, from
  `axiomtrace explore`); no third-party images, footage or music.

History: the earlier V1 cut (https://youtu.be/KrArdp0DT78, 1:55, script `docs/video-script.md`)
was replaced by V2 as the project's demo video on 2026-12-11.
