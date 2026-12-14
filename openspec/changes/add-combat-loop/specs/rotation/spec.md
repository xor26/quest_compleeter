# Spec Delta

## ADDED Requirements

### Requirement: Priority rotation
When `control.rotation` is a list of priority entries, the policy SHALL, once the GCD is ready, emit the key of the first entry whose spell the bridge reports usable and off cooldown and whose conditions hold, and SHALL emit nothing if no entry qualifies.

#### Scenario: Execute phase
- **WHEN** an entry with condition "target HP below 20 %" is listed first and the target is at 15 %
- **THEN** that entry's key is emitted

#### Scenario: Everything on cooldown
- **WHEN** no entry is usable
- **THEN** no action is emitted and the key index does not change
