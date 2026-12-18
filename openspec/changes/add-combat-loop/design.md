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

8. **Emergency** (iteration 2) is checked first in `pull` and `fight`. It takes the next GCD slot, and its own cooldown is tracked by the brain (`cooldown_s`), not read from the bridge, so it works without `bridge.spells`. It is pressed in the current form: a bear-form spell or a potion works; a caster-only spell would fail and is not supported here.
9. **Loot** happens in `after_fight` once combat has dropped and the dead target is still selected, before the health check. The interact key goes through the GCD gate like every other key; then the brain waits `loot.wait_s`. With auto-loot off, a loot window would stay open; the operator must turn auto-loot on.
10. **Rest** follows the heal: `after_fight` decides heal and rest from health and mana, `caster` shifts once for either, `heal` runs if needed, then `rest` presses food and/or drink and waits. Mana is unknown in bear form on the older clients (`mana_pct` is `None` while the power is rage), so there the drink decision is made only when mana is known; health alone can still trigger eating.
11. **Facing and range by error feedback.** The bridge doesn't give the mob's position, and the bot can't tell which plate is the target. But every failed Maul raises a UI error and bumps the error sequence. So the brain reacts once per new error: "not in front" → hold the turn key for `turn_step_ms` toward the hostile plate nearest the screen centre (none on screen, which is the usual case with the mob behind → `default_turn`); "out of range" → hold forward for `forward_step_ms`. Errors from before the fight are ignored. A movement hold is not GCD-gated, but no other key goes out until it is over plus a short gap. `InputController.perform` holds a movement action for its own duration (with the usual small jitter) instead of a tap.

## Risks

- **Stepping, not steering**: facing and range are corrected in fixed steps after each error, so a mob behind the player takes a few failed Mauls to face. With WoW's turn rate of about 180°/s, the default 250 ms step is about 45°. If the step is too large the brain overshoots and corrects again, so the operator tunes it.
- **Line of sight** errors are not handled; the fight timeout clears such a target.
- **Maul on the GCD**: on the modern client Maul uses the GCD; on older clients it is "next melee swing" and could be pressed faster. One press per GCD works on both.
- **One emergency press per cooldown**: if that is not enough, the druid can still die; the brain then stops sending input until the player is alive again.
