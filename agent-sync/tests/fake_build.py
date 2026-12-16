import sys

mode = sys.argv[1] if len(sys.argv) > 1 else "ok"

if mode == "ok":
    print("compiling... done")
    print("test result: ok. 0 passed; 0 failed")
elif mode == "fail":
    print("error[E0502]: cannot borrow as mutable")
    print("  --> src/a.rs:12:15")
    print("error: could not compile due to 1 previous error")
    sys.exit(1)
elif mode == "deploy":
    print("deployed: exe swapped, process restarted")
else:
    print("unknown mode", mode)
    sys.exit(2)
