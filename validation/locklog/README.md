# Lock log

One file per locked set (CRITERIA.md section 3): `gs.md`, `beuken.md`, `phone.md`, `hrasko.md`. The stream that owns the lock writes and commits it BEFORE the one run. The runner reads the first three kinds of line.

```
commit: 0123abc            code that is scored; src/ and criteria.json may not change after it
fitted: roughness 1.3 mm on runs 4-5 (or: nothing)
file: PATH SHA256          any number of parameter files
who: b1-...
result: (added after the run, whatever it is)
```

The commits and file hashes in the four logs belong to the private history before publication, and to files as they were before the project was renamed. They cannot be looked up in the public repository.
Each set was scored once and counts as development data now.
