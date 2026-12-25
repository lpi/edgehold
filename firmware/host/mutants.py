"""Breaks the code in one place at a time, in a copy, and checks that a test notices. mutants.py COPY, where COPY holds src/ and firmware/."""
import subprocess, sys
R=sys.argv[1]+"/firmware/"
M=[("core/sclock.c","if (f > nom - nom / 8 && f < nom + nom / 8) s = f;","(void)f; (void)nom;"),
("core/recorder.c","(miss + FR_N / 2) / FR_N) : 1;","(miss + FR_N / 2) / FR_N + 1) : 1;"),
("core/recorder.c","} else r->lost_s++;","}"),
("core/recorder.c","d24(t->last, upto) <= 0","d24(t->last, upto) <= 22"),
("core/recorder.c","    rg_fresh(&r->ring); return 0;","    return 0;"),
("core/recorder.c","(int32_t)((a - b) << 8) >> 8","(int32_t)a - (int32_t)b"),
("core/chip.c","if (s[1] & 0x40 || pattern % 6)","if (pattern % 6)"),
("core/frame.c","if (held(r, s)) { r->dropped++; return 1; }",""),
("import_frames.py","[3, 4, 5, 0, 1, 2]","[0, 1, 2, 3, 4, 5]"),
("import_frames.py","t = near(f[\"tick\"], t0 + (i - i0) * N * p / 64, 32)","t = f[\"tick\"]"),
("import_frames.py","host if kind == 1 else None","host"),
("phone.py","        self.log.flush()\n",""),
]
for f,a,b in M:
    s=open(R+f).read(); assert s.count(a)==1,(f,a,s.count(a)); open(R+f,"w").write(s.replace(a,b))
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", R + "test_firmware.py", "-k", "not power and not threads", "-p", "no:cacheprovider"],
                           capture_output=True, text=True, cwd=sys.argv[1], timeout=90)
        last = ([x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR"))] or [""])[0]
    except subprocess.TimeoutExpired:
        r, last = None, "test never ends"
    print("SURVIVED" if r and r.returncode == 0 else "CAUGHT  ", f, a[:45].strip(), "|", last[:100], flush=True)
    open(R+f,"w").write(s)
