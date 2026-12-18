# Design

## Context

The operator plays a druid on their own server. The bridge reports, per frame: player HP, mana, power, form (record v2), in-combat, dead/ghost, casting, and the target (hostile, dead, tapped, HP). On v1 clients (1.12.1, 2.4.3, 3.3.5a) `form` is `None`. The brain must never act on a frame with no bridge reading.

## Decisions

1. **One state machine, one key at a time.** States: `acquire → bear → pull → fight → after_fight → caster → heal → acquire`, plus `dead` and `offline` (no reading). Every key goes through one gate: at most one key per `control.gcd_ms`, with the same never-early pad as `RotationPolicy`. `Tab` and `Escape` are paced by the same gate; that is slow but simple, and nothing in this loop needs them faster.
2. **Form from the bridge, else assumed.** `9` toggles bear form, so pressing it in the wrong form undoes it. When the bridge reports the form, the brain presses `9` only while the form is not the wanted one, and presses again only after `combat.form_timeout_s` without a change. When the form is `None` (v1 clients), the brain tracks the form it believes it is in and assumes one press works.
3. **Target validity from the bridge.** A target is valid when it is hostile, alive and not tapped by someone else. Any other target is cleared with `combat.keys.clear_target`. `Tab` is pressed only while a hostile plate is visible (`combat.tab_needs_plate`, default true), so the bot doesn't cycle `Tab` with nothing around.
4. **The fight ends** when the target is dead or gone, or after `combat.fight_timeout_s` (then the target is cleared). Maul is pressed once per GCD even without enough rage; the game refuses it harmlessly and the press also starts auto-attack.
5. **Health check out of combat.** After the fight the brain waits for `in_combat` to drop. If it doesn't drop within `combat.after_fight_s`, another mob is on the player, and the brain goes back to `acquire` (staying in bear form). Out of combat, HP below `combat.heal_below_hp` → caster form, Rejuvenation, Regrowth. An unknown HP (damaged vitals block) is waited out for up to `combat.after_fight_s`, then the heal is skipped.
6. **Regrowth's cast** is waited out: at least `combat.regrowth_cast_ms` after the press, and while the bridge reports casting. If the player enters combat during the heal, the brain stops healing and goes back to `acquire` (which goes back to bear form).
7. **Old key cycle kept** for `combat.enabled: false`, so the existing rotation spec and tests still hold. `combat.enabled: true` requires `bridge.enabled: true` (config error otherwise).

## Risks

- **No movement or facing**: the loop relies on Faerie Fire pulling the mob to the player. A mob out of range, or one that ends up behind the player, isn't handled; the fight timeout clears it. Walking and turning are a later iteration.
- **Maul on the GCD**: on the modern client Maul uses the GCD; on older clients it is "next melee swing" and could be pressed faster. One press per GCD works on both.
- **No in-combat emergency**: the heal happens only between fights. A bad pull can kill the druid; the brain then stops sending input until the player is alive again.
