# Spec Delta

## ADDED Requirements

### Requirement: Resolution-independent rendering cost
The preview SHALL scale the captured frame to display size before drawing boxes, labels and the HUD, so its per-frame cost depends on the display size rather than the capture resolution, and SHALL refresh at most `preview.fps` times per second.

#### Scenario: Native-resolution capture
- **WHEN** the capture is 3440×1440 and the display width is 1600 px
- **THEN** boxes and labels are drawn on the 1600 px image at coordinates scaled from the detections, and the full-resolution frame is never colour-converted or drawn on

#### Scenario: Labels unchanged
- **WHEN** a target is drawn after scaling
- **THEN** its label text and colour are the same as before scaling
