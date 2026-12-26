# Go-back-and-fix for Jason's normal Eddie chats

Design only. Nothing live was changed.

## Why pre_verify misses script edits

In `~/.hermes/hermes-agent/agent/turn_stop_gates.py`, `_pre_verify_nudge` continues only when `_turn_file_mutation_paths` is non-empty:

```
_edited = sorted(getattr(agent, "_turn_file_mutation_paths", set()) or [])
if _edited and has_hook("pre_verify") and attempt < max_verify_nudges():
```

Those paths are recorded from landed file mutations. `FILE_MUTATING_TOOL_NAMES` in `agent/tool_result_classification.py` is `{"write_file", "patch"}`. A KiCad edit made only by `terminal` or `execute_code` does not enter that set, so the hook does not fire.

The bench plugin `experiments/exp2/plugin/ho95-pre-verify/__init__.py` says the same thing.

The host checkout reports git date 2026-11-05. The copied sources in `experiments/src/` are dated 2026-12-23 and have the same gate. The running container source was not opened, because the bench and live Hermes were left alone.

## Smallest change

1. When a turn ends, if the working directory or a known KiCad project under it contains `.kicad_sch` or `.kicad_pcb` files that changed since the turn started, treat that as an edit even if `_turn_file_mutation_paths` is empty. Compare mtime or a hash saved at turn start.
2. Then call the existing pre_verify hook with those changed paths.
3. The hook should run the same hard checks used by the wrapper: ERC, DRC, unconnected and parity. If any is non-zero, return continue with those findings.
4. Keep `max_verify_nudges` (default 3).
5. Also keep a copy of the project whenever those four counts are all 0, and if the turn ends with a hard error, restore the last clean copy. That is the wrapper behaviour. A nudge alone does not undo a half-finished edit.

This is a design. It was not implemented and not tested in Hermes.
