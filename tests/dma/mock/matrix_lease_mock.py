"""Verification-only single-slot owner with one read and one write per job."""


class Owner:
    def __init__(self):
        self.lease = None
        self.last_generation = 0
        self.offline = False
        self.pending = set()
        self.handlers = {}
        self.done_ack = False
        self.effects = []

    def start(self, generation):
        if self.offline or self.lease is not None or self.handlers:
            return
        if generation <= self.last_generation:
            return
        self.last_generation = self.lease = generation
        self.pending = {"read", "write"}
        self.done_ack = False
        self.effects.append(("start", generation))

    def retire(self, generation, direction):
        if generation == self.lease:
            self.pending.discard(direction)

    def irq_enter(self, token, generation):
        # Tokens distinguish handler invocations; hardware completion has a generation.
        if token in self.handlers:
            raise ValueError("handler token already active")
        self.handlers[token] = generation
        if generation == self.lease and not self.pending and not self.offline:
            self.done_ack = True

    def irq_exit(self, token):
        del self.handlers[token]

    def timeout(self, generation):
        if generation == self.lease and not self.offline:
            self.offline = True
            self.effects.append(("quarantine", generation))

    def reap(self):
        if self.lease is None or self.offline or self.pending or self.handlers or not self.done_ack:
            return
        self.effects.extend([("publish", self.lease), ("release", self.lease)])
        self.lease = None
