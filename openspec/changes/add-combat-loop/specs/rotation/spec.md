# Spec Delta

## MODIFIED Requirements

### Requirement: Hostile-only engagement
While `combat.enabled` is false, the brain SHALL produce actions only while at least one target is classified `hostile`; friendly, neutral, and unknown targets leave it idle with no input. With `combat.enabled` true, the combat loop's own rules apply instead.

#### Scenario: Friend on screen
- **WHEN** only friendly or neutral targets are visible
- **THEN** no action is produced and the brain state is `idle`

#### Scenario: Hostile on screen, cooldown ready
- **WHEN** a hostile target is visible and the GCD window has passed
- **THEN** an action is produced

### Requirement: Cooldown visibility
While `combat.enabled` is false, the brain SHALL report `cast` while it has just emitted an action, `gcd_wait` while a hostile target is present but the GCD gate holds it back, and `idle` otherwise — the state the preview HUD displays. With `combat.enabled` true, it SHALL report the combat loop's state.

#### Scenario: Held back by the gate
- **WHEN** a hostile target is visible inside the GCD window
- **THEN** the reported state is `gcd_wait` and no key is sent
