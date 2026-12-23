# Combo-box and spin-box arrow images

Original project-owned SVG chevrons (MIT, same licence as TEscope), referenced
by the generated stylesheet in `../theme.py`. Qt draws no arrow once a
`QComboBox::drop-down` or spin-box button sub-control is styled, so the theme
supplies these. Colours are the theme tokens `text_secondary` (normal) and
`text_disabled` (disabled) of the light and dark themes; keep them in step if
those tokens change (checked by `tests/unit/test_gui_control_arrows.py`).
