"""Independent scripted expectations checked after each stimulus (including no-ops)."""
from matrix_lease_mock import Owner


def check(name, steps, lease, offline):
    owner = Owner()
    for index, (stimulus, expected) in enumerate(steps):
        operation, *args = stimulus
        before = len(owner.effects)
        getattr(owner, operation)(*args)
        actual = owner.effects[before:]
        if actual != expected:
            raise AssertionError((name, index, stimulus, expected, actual))
        print(name, index, stimulus, actual)
    if (owner.lease, owner.offline) != (lease, offline):
        raise AssertionError((name, owner.lease, owner.offline))


def step(method, *args, effects=()):
    return ((method, *args), list(effects))


g = 42
start = step("start", g, effects=[("start", g)])
reap = step("reap")
check("normal", [
    start, step("retire", g, "write"), reap,
    step("irq_enter", 1, g), step("irq_exit", 1), reap,
    step("retire", g, "read"), reap,
    step("irq_enter", 2, g-1), step("irq_exit", 2), reap,
    step("irq_enter", 3, g), reap, step("start", g+1),
    step("irq_enter", 4, g), step("irq_exit", 3), reap,
    step("irq_exit", 4), step("reap", effects=[("publish", g), ("release", g)]),
    reap, step("irq_enter", 5, g), step("irq_exit", 5), reap,
    step("start", g+1, effects=[("start", g+1)]),
    step("retire", g+1, "read"), step("retire", g+1, "write"),
    step("irq_enter", 6, g), step("irq_exit", 6), reap,
], g+1, False)

for missing, other in [("read", "write"), ("write", "read")]:
    check("timeout_missing_" + missing, [
        start, step("retire", g, other), step("irq_enter", 1, g),
        step("timeout", g, effects=[("quarantine", g)]),
        step("irq_exit", 1), reap, step("start", g+1),
        step("irq_enter", 2, g-1), step("irq_exit", 2), reap,
        step("retire", g, missing), step("irq_enter", 3, g), step("irq_exit", 3),
        reap, step("irq_enter", 4, g), step("irq_exit", 4), reap,
        step("timeout", g), step("start", g+1),
    ], g, True)
print("HOST mock: 3 directed traces matched")
