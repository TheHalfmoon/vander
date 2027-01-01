"""Authenticated offline inventory for the BYOC planning and release rehearsal."""
from dataclasses import asdict
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from byoc.operator import Inventory, Policy, plan, require


def inventory_message(policy: Policy, host: Inventory) -> bytes:
    payload = dict(policy=asdict(policy), inventory=asdict(host))
    return b"vander-host-inventory-v1\n" + json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class SignedInventory:
    """The operator pins one customer host verification key independently."""
    def __init__(self, policy: Policy, public_key: bytes, host: Inventory, signature: bytes):
        policy.validate()
        self.policy = policy
        self.key = Ed25519PublicKey.from_public_bytes(public_key)
        self.host = host
        self.signature = signature

    def inspect(self, account, cell):
        require((account, cell) == (self.policy.account, self.policy.cell), "wrong policy")
        self.key.verify(self.signature, inventory_message(self.policy, self.host))
        return self.host

    def rehearse(self, operator, identity, workers, release, package, signatures):
        """Verify host capacity before recording a dual-approved, inert release."""
        require(operator.policy == self.policy, "provider scope")
        manifest = plan(self.policy, self, workers, operator.clock)
        action = operator.apply(identity, release, package, signatures)
        return dict(plan=manifest, action=action, sequence=release.sequence, sha256=release.sha256,
                    observed_at=self.host.observed_at)
