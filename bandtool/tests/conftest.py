"""One thread for numpy's linear algebra, set before numpy is loaded: sixteen threads on small matrices made one test take minutes on a busy computer."""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
